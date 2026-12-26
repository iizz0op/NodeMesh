"""SSH transport and dstack CLI integration."""

import os
import shlex
import subprocess
from pathlib import Path

from .config import ROOT


def ssh_args(cluster, node):
    return [
        "ssh", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
        "-oIdentitiesOnly=yes", "-oConnectTimeout=15",
        "-i", str(Path(node.identity_file).expanduser()),
        "-p", str(node.port), f"{cluster.ssh_user}@{node.host}",
    ]


def remote(cluster, node, command, data=None, timeout=45, allowed=(0,)):
    result = subprocess.run(ssh_args(cluster, node) + [command], input=data,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if result.returncode not in allowed:
        error = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"{node.name}: SSH command failed ({result.returncode}): {error}")
    return result.stdout.decode(errors="replace").strip()


def worker(cluster, node, action, *args, timeout=45):
    # Run via stdin; the management host's Python file is never installed on a node.
    command = shlex.join(["python3", "-", cluster.workspace_path, node.workspace_uuid,
                          node.workspace_fsroot, action, *map(str, args)])
    return remote(cluster, node, command, (ROOT / "nodemesh" / "remote_worker.py").read_bytes(),
                  timeout=timeout)


def dstack_env(cluster):
    env = os.environ.copy()
    env.update(DSTACK_PROJECT=cluster.project, DSTACK_NO_ANALYTICS="1", NO_COLOR="1", COLUMNS="180")
    return env


def dstack_call(cluster, args, cwd=None, capture=False, timeout=None):
    return subprocess.run([cluster.dstack, *args], env=dstack_env(cluster), cwd=cwd,
                          text=True, capture_output=capture, timeout=timeout)


def fleet_ready(output, fleet, expected_nodes):
    """Conservatively check dstack 0.19's SSH fleet table for idle/busy rows."""
    active_fleet = None
    statuses = []
    for line in output.splitlines():
        fields = line.split()
        for index in (0, 1):
            if len(fields) > index + 2 and fields[index].isdigit() and fields[index + 1:index + 3] == ["ssh", "(remote)"]:
                if index == 1:
                    active_fleet = fields[0]
                if active_fleet == fleet:
                    statuses.append(any(status in ("idle", "busy") for status in fields[index + 3:]))
                break
        else:
            # A different fleet, including cloud fleets, terminates the SSH group.
            if len(fields) >= 2 and fields[1].isdigit() and not fields[0].isdigit():
                active_fleet = fields[0]
    return len(statuses) == expected_nodes and all(statuses)
