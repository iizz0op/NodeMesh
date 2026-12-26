"""Load a local cluster inventory and generate scheduler/service configuration."""

import ipaddress
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "cluster" / "machines.json"
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}")


def name(value, field):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError(f"Invalid {field}: expected a simple name")
    return value


def absolute_path(value, field, allow_root=False):
    if not isinstance(value, str) or not re.fullmatch(r"/[A-Za-z0-9_./-]*", value):
        raise ValueError(f"{field} must be an absolute Linux path without whitespace")
    path = PurePosixPath(value)
    if value.startswith("//") or str(path) != value or ".." in path.parts or (not allow_root and value == "/"):
        raise ValueError(f"Invalid {field}: {value}")
    return value


def integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field} must be an integer from {minimum} to {maximum}")
    return value


def identity_path(value):
    if not isinstance(value, str) or not value or any(char in value for char in "\r\n\0"):
        raise ValueError("identity_file must be a local SSH private-key path")
    if not value.startswith("~/") and not Path(value).is_absolute():
        raise ValueError("identity_file must start with ~/ or be an absolute path")
    return value


@dataclass(frozen=True)
class Node:
    name: str
    host: str
    port: int
    identity_file: str
    internal_ip: str
    workspace_uuid: str
    workspace_fsroot: str
    gpu_count: int
    gpu_uuids: tuple


@dataclass(frozen=True)
class Cluster:
    fleet: str
    project: str
    ssh_user: str
    workspace_path: str
    dstack: str
    nodes: tuple
    artifact_source: str
    artifact_port: int
    artifact_secrets_file: str

    def node(self, node_name):
        for node in self.nodes:
            if node.name == node_name:
                return node
        raise ValueError(f"Unknown node: {node_name}")

    @property
    def source(self):
        return self.node(self.artifact_source)

    def destinations(self, names=None):
        candidates = [node for node in self.nodes if node.name != self.artifact_source]
        if names is None:
            return candidates
        if not names or len(set(names)) != len(names):
            raise ValueError("Supply distinct destination node names")
        selected = [self.node(value) for value in names]
        if self.source in selected:
            raise ValueError("The artifact source cannot also be a destination")
        return selected


def load_config(path=None):
    path = Path(path or os.environ.get("NODEMESH_CONFIG") or DEFAULT_CONFIG).expanduser()
    if not path.is_file():
        raise ValueError(f"Cluster config not found: {path}. Copy cluster/machines.example.json first.")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list) or not raw["nodes"]:
        raise ValueError("Cluster config needs a non-empty nodes list")
    nodes = []
    for item in raw["nodes"]:
        if not isinstance(item, dict):
            raise ValueError("Each node must be an object")
        uuids = item.get("gpu_uuids", [])
        if not isinstance(uuids, list) or any(
            not isinstance(value, str) or not value.startswith("GPU-") or not NAME.fullmatch(value)
            for value in uuids
        ):
            raise ValueError("gpu_uuids must be a list of GPU UUID strings (or empty)")
        count = integer(item["gpu_count"], "gpu_count", 1, 128)
        if uuids and (len(uuids) != count or len(set(uuids)) != count):
            raise ValueError("gpu_uuids must list each configured GPU exactly once")
        nodes.append(Node(
            name(item["name"], "node name"),
            name(item["host"], "SSH hostname"),
            integer(item.get("port", 22), "SSH port", 1, 65535),
            identity_path(item["identity_file"]),
            str(ipaddress.IPv4Address(item["internal_ip"])),
            name(item["workspace_uuid"], "workspace UUID"),
            absolute_path(item["workspace_fsroot"], "workspace_fsroot", allow_root=True),
            count,
            tuple(uuids),
        ))
    for field in ("name", "internal_ip"):
        if len({getattr(node, field) for node in nodes}) != len(nodes):
            raise ValueError(f"Duplicate node {field}")
    if len({(node.host, node.port) for node in nodes}) != len(nodes):
        raise ValueError("Duplicate node SSH endpoint")
    all_uuids = [uuid for node in nodes for uuid in node.gpu_uuids]
    if len(set(all_uuids)) != len(all_uuids):
        raise ValueError("Duplicate GPU UUID across nodes")
    artifacts = raw.get("artifacts", {})
    if not isinstance(artifacts, dict):
        raise ValueError("artifacts must be an object")
    user = name(raw.get("ssh_user", "nodemesh"), "ssh_user")
    cli = raw.get("dstack", "dstack")
    if not isinstance(cli, str) or not cli or "\0" in cli or "\n" in cli:
        raise ValueError("dstack must be an executable path or command name")
    cluster = Cluster(
        name(raw.get("fleet", "nodemesh"), "fleet name"),
        name(raw.get("project", "main"), "project name"),
        user,
        absolute_path(raw.get("workspace_path", "/mnt/nodemesh_work"), "workspace_path"),
        cli,
        tuple(nodes),
        name(artifacts.get("source", nodes[0].name), "artifact source"),
        integer(artifacts.get("port", 18731), "artifact port", 1024, 65535),
        absolute_path(artifacts.get("secrets_file", f"/home/{user}/.config/nodemesh-artifacts/server.secrets"),
                      "artifact secrets file"),
    )
    cluster.node(cluster.artifact_source)
    return cluster


def fleet_config(cluster):
    """Return YAML using JSON-quoted scalar values to avoid YAML ambiguity."""
    lines = [
        "type: fleet",
        f"name: {json.dumps(cluster.fleet)}",
        "placement: cluster",
        "ssh_config:",
        f"  user: {json.dumps(cluster.ssh_user)}",
        "  hosts:",
    ]
    for node in cluster.nodes:
        lines.extend([
            f"    - hostname: {json.dumps(node.host)}",
            f"      port: {node.port}",
            f"      identity_file: {json.dumps(node.identity_file)}",
            f"      internal_ip: {json.dumps(node.internal_ip)}",
        ])
    return "\n".join(lines) + "\n"


def artifact_config(cluster):
    """Generate a read-only rsync daemon configuration for the source node."""
    hosts = " ".join(node.internal_ip for node in cluster.destinations())
    if not hosts:
        raise ValueError("An artifact service needs at least one destination node")
    state = PurePosixPath(cluster.artifact_secrets_file).parent
    return f"""# Install on {cluster.source.name}; create the secret file separately.
address = {cluster.source.internal_ip}
port = {cluster.artifact_port}
pid file = {state}/rsyncd.pid
lock file = {state}/rsyncd.lock
use chroot = no
read only = yes
list = no
strict modes = yes
auth users = nodemesh
secrets file = {cluster.artifact_secrets_file}
hosts allow = {hosts}
hosts deny = *
max connections = 4
timeout = 300
munge symlinks = yes

[models]
path = {cluster.workspace_path}/models

[datasets]
path = {cluster.workspace_path}/datasets
"""
