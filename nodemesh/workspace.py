"""Controller-side workspace, artifact and Conda operations."""

import concurrent.futures
import json
import re
import shlex

from .config import ROOT
from .transport import remote, worker


def parallel(nodes, fn):
    if not nodes:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(nodes))) as pool:
        return list(pool.map(fn, nodes))


def operation(cluster, node, action, *args, timeout=45):
    return json.loads(worker(cluster, node, action, *args, timeout=timeout))


def report(node, result):
    print(json.dumps({"node": node.name, **result}), flush=True)


def workspace_action(cluster, action):
    for node, result in zip(cluster.nodes, parallel(cluster.nodes, lambda node: operation(cluster, node, action))):
        report(node, result)


def validate_artifact(value):
    if not re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*", value or ""):
        raise ValueError("Use a relative versioned artifact directory")
    if any(part in (".", "..", ".rsync-partial") for part in value.split("/")):
        raise ValueError("Artifact path contains a reserved directory")


def manifest(cluster, node, kind, artifact):
    return operation(cluster, node, "manifest", kind, artifact, timeout=None)


def verify(cluster, kind, artifact, targets, expected=None):
    validate_artifact(artifact)
    if not targets:
        raise ValueError("No artifact destinations configured")
    source = expected if expected is not None else manifest(cluster, cluster.source, kind, artifact)
    results = parallel(targets, lambda node: manifest(cluster, node, kind, artifact))
    for node, actual in zip(targets, results):
        if actual != source:
            raise RuntimeError(f"{node.name}: SHA256 manifest mismatch")
        report(node, {"verified": True, **actual})


def sync(cluster, kind, artifact, targets):
    validate_artifact(artifact)
    if not targets:
        raise ValueError("No artifact destinations configured")
    expected = manifest(cluster, cluster.source, kind, artifact)
    report(cluster.source, {"source": True, **expected})
    encoded = json.dumps(expected, separators=(",", ":"))
    url = f"rsync://nodemesh@{cluster.source.internal_ip}:{cluster.artifact_port}"
    staged = parallel(targets, lambda node: operation(cluster, node, "transfer", kind, artifact, encoded, url,
                                                       timeout=None))
    for node, result in zip(targets, staged):
        report(node, result)
    if manifest(cluster, cluster.source, kind, artifact) != expected:
        raise RuntimeError("Source changed during transfer; retry when that version is stable")
    published = parallel(targets, lambda node: operation(cluster, node, "publish", kind, artifact, encoded,
                                                          timeout=None))
    for node, result in zip(targets, published):
        report(node, result)
    verify(cluster, kind, artifact, targets, expected)


def conda_setup(cluster):
    script = (ROOT / "workspace" / "install-conda.sh").read_bytes()

    def install(node):
        command = shlex.join(["bash", "-s", "--", cluster.workspace_path,
                              node.workspace_uuid, node.workspace_fsroot])
        remote(cluster, node, command, script, timeout=None)

    parallel(cluster.nodes, install)
    conda_info(cluster)


def conda_info(cluster):
    results = parallel(cluster.nodes, lambda node: operation(cluster, node, "conda-info", timeout=120))
    for node, result in zip(cluster.nodes, results):
        report(node, result)
    for key in ("conda", "python", "package_sha256"):
        if len({result[key] for result in results}) != 1:
            raise RuntimeError(f"Conda baseline differs across nodes: {key}")
    if not results[0]["python"].startswith("Python 3.12."):
        raise RuntimeError("Expected a Python 3.12 baseline")
