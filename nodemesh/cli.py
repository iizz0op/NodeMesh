"""Command-line entry point for local operators and business projects."""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, workspace
from .config import ROOT, artifact_config, fleet_config, load_config, name
from .transport import dstack_call, fleet_ready, remote


def health_node(cluster, node):
    result = {"node": node.name}
    try:
        result.update(workspace.operation(cluster, node, "inspect"))
        payload = (ROOT / "diagnostics" / "check-nvml.py").read_bytes()
        output = remote(cluster, node, "python3 -", payload, allowed=(0, 2))
        rows = [line.split() for line in output.splitlines()]
        if (len(rows) != node.gpu_count or
                any(len(row) != 4 or row[2] != "compute_active" or row[3] not in ("True", "False")
                    or not row[1].startswith("GPU-") for row in rows) or
                len({row[1] for row in rows}) != len(rows)):
            raise RuntimeError("Unexpected NVML GPU inventory")
        if node.gpu_uuids and {row[1] for row in rows} != set(node.gpu_uuids):
            raise RuntimeError("GPU UUID mismatch")
        result.update(gpu_count=len(rows), gpu_uuids=[row[1] for row in rows],
                      gpu_compute_active=sum(row[3] == "True" for row in rows), healthy=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        result.update(healthy=False, error=str(error))
    return result


def health(cluster):
    nodes = workspace.parallel(cluster.nodes, lambda node: health_node(cluster, node))
    for result in nodes:
        print(json.dumps(result), flush=True)
    try:
        scheduler = dstack_call(cluster, ["fleet", "list"], capture=True, timeout=30)
        print(scheduler.stdout, end="")
        if scheduler.stderr:
            print(scheduler.stderr, file=sys.stderr, end="")
        ready = scheduler.returncode == 0 and fleet_ready(scheduler.stdout, cluster.fleet, len(cluster.nodes))
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Scheduler query failed: {error}", file=sys.stderr)
        ready = False
    print(json.dumps({"scheduler_ready": ready}))
    return 0 if ready and all(result["healthy"] for result in nodes) else 1


def status(cluster):
    result = dstack_call(cluster, ["fleet", "list"], timeout=45)
    if result.returncode:
        return result.returncode
    return dstack_call(cluster, ["ps", "-a"], timeout=45).returncode


def submit_args(args):
    task = Path(args.task).expanduser().resolve(strict=True)
    if not task.is_file():
        raise ValueError("Task configuration must be a file")
    project = Path(args.project_dir).expanduser().resolve(strict=True) if args.project_dir else task.parent
    if not project.is_dir():
        raise ValueError("Project directory must be a directory")
    command = ["apply", "-f", str(task), "-R"]
    if args.no_repo:
        command.append("--no-repo")
    if args.yes:
        command.append("-y")
    if not args.attach:
        command.append("-d")
    return command, project


def write_config(content, output):
    if output:
        destination = Path(output).expanduser()
        with destination.open("x", encoding="utf-8", newline="\n") as file:
            file.write(content)
        print(f"Created {destination}")
    else:
        print(content, end="")


def build_parser():
    parser = argparse.ArgumentParser(description="NodeMesh GPU cluster management")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", help="Private cluster JSON (default: cluster/machines.json)")
    actions = parser.add_subparsers(dest="action", required=True)
    for action, help_text in {
        "validate": "Validate the inventory locally",
        "machines": "Print the resolved inventory",
        "health": "Query workspace, actual GPU occupancy and scheduler readiness",
        "status": "List dstack fleets and task history",
        "storage": "Report capacity on verified workspace mounts",
        "workspace-init": "Create standard directories on verified workspace mounts",
        "workspace-status": "Verify the standard workspace layout",
        "conda-setup": "Install the pinned offline Python baseline from a pre-staged installer",
        "conda-info": "Check Conda and Python package fingerprints across nodes",
    }.items():
        actions.add_parser(action, help=help_text)
    for action, help_text in {
        "fleet-config": "Generate a dstack SSH fleet YAML",
        "artifact-config": "Generate a read-only rsync daemon configuration",
    }.items():
        item = actions.add_parser(action, help=help_text)
        item.add_argument("--output", help="Create a new file instead of printing")
    check = actions.add_parser("check", help="Read-only diagnostic of one configured SSH node")
    check.add_argument("--node", required=True)
    submit = actions.add_parser("submit", help="Submit a task using existing dstack fleet instances")
    submit.add_argument("--task", required=True, help="Path to task .dstack.yml")
    submit.add_argument("--project-dir", help="Business project directory")
    submit.add_argument("--no-repo", action="store_true", help="Code is already on the node or in the image")
    submit.add_argument("--attach", action="store_true")
    submit.add_argument("--yes", action="store_true", help="Accept the dstack plan without a prompt")
    submit.add_argument("--dry-run", action="store_true", help="Print the command without connecting")
    logs = actions.add_parser("run-logs", help="Read a dstack task's log")
    logs.add_argument("--run", required=True)
    logs.add_argument("--job", type=int, default=0)
    for action in ("sync", "sync-verify"):
        item = actions.add_parser(action, help="Publish or verify a versioned artifact")
        item.add_argument("--kind", choices=("models", "datasets"), required=True)
        item.add_argument("--artifact", required=True)
        item.add_argument("--nodes", nargs="+", help="Defaults to all nodes except the source")
    serve = actions.add_parser("serve", help="Supervise the local dstack server and optional offline tunnels")
    serve.add_argument("--port", type=int, default=3000)
    serve.add_argument("--offline-dir", help="Directory containing the verified offline runner and shim")
    serve.add_argument("--offline-port", type=int, default=23981)
    serve.add_argument("--state-dir", help="Directory for the supervisor lock and private logs")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        cluster = load_config(args.config)
        action = args.action
        if action == "validate":
            print(f"Valid inventory: {cluster.fleet}, {len(cluster.nodes)} nodes, "
                  f"{sum(node.gpu_count for node in cluster.nodes)} GPUs")
        elif action == "machines":
            print(json.dumps(asdict(cluster), indent=2))
        elif action == "fleet-config":
            write_config(fleet_config(cluster), args.output)
        elif action == "artifact-config":
            write_config(artifact_config(cluster), args.output)
        elif action == "health":
            return health(cluster)
        elif action == "status":
            return status(cluster)
        elif action == "check":
            node = cluster.node(args.node)
            print(remote(cluster, node, "sh -s", (ROOT / "diagnostics" / "check-node.sh").read_bytes()))
        elif action == "submit":
            command, project = submit_args(args)
            if args.dry_run:
                print(json.dumps({"project": cluster.project, "cwd": str(project),
                                  "argv": [cluster.dstack, *command]}, indent=2))
            else:
                return dstack_call(cluster, command, cwd=project).returncode
        elif action == "run-logs":
            name(args.run, "run name")
            if args.job < 0:
                raise ValueError("--job must be nonnegative")
            return dstack_call(cluster, ["logs", args.run, "--job", str(args.job)]).returncode
        elif action in ("storage", "workspace-init", "workspace-status"):
            operation = {"storage": "inspect", "workspace-init": "setup", "workspace-status": "status"}[action]
            workspace.workspace_action(cluster, operation)
        elif action == "conda-setup":
            workspace.conda_setup(cluster)
        elif action == "conda-info":
            workspace.conda_info(cluster)
        elif action in ("sync", "sync-verify"):
            targets = cluster.destinations(args.nodes)
            function = workspace.sync if action == "sync" else workspace.verify
            function(cluster, args.kind, args.artifact, targets)
        elif action == "serve":
            if os.name != "posix":
                raise ValueError("The supervisor requires Linux or WSL")
            from .supervisor import serve
            return serve(cluster, args)
        return 0
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"NodeMesh: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
