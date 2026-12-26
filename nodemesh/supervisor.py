"""Supervise only the local processes started by this invocation (Linux/WSL)."""

import fcntl
import hashlib
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from .config import ROOT, integer
from .transport import dstack_env, ssh_args


def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def verify_offline(directory):
    expected = {}
    for line in (ROOT / "control" / "binaries.sha256").read_text().splitlines():
        digest, filename = line.split()
        expected[filename] = digest
    if {file.name for file in directory.iterdir()} != set(expected):
        raise ValueError("Offline file directory must contain only the runner and shim")
    for filename, digest in expected.items():
        path = directory / filename
        if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Offline binary checksum mismatch: {filename}")


def command_plan(cluster, args):
    port = integer(args.port, "controller port", 1024, 65535)
    offline_port = integer(args.offline_port, "offline port", 1024, 65535)
    env = dstack_env(cluster)
    commands = {"server": [cluster.dstack, "server", "--host", "127.0.0.1", "--port", str(port), "-y"]}
    ports = {"server": port}
    if args.offline_dir:
        if port == offline_port:
            raise ValueError("Controller and offline file ports must differ")
        directory = Path(args.offline_dir).expanduser().resolve(strict=True)
        verify_offline(directory)
        env["DSTACK_SHIM_DOWNLOAD_URL"] = f"http://127.0.0.1:{offline_port}/shim"
        env["DSTACK_RUNNER_DOWNLOAD_URL"] = f"http://127.0.0.1:{offline_port}/runner"
        commands["files"] = [sys.executable, "-m", "http.server", str(offline_port),
                             "--bind", "127.0.0.1", "--directory", str(directory)]
        ports["files"] = offline_port
        for node in cluster.nodes:
            ssh = ssh_args(cluster, node)
            commands[f"tunnel-{node.name}"] = ssh[:-1] + [
                "-NT", "-oExitOnForwardFailure=yes", "-oServerAliveInterval=15",
                "-oServerAliveCountMax=3",
                "-R", f"127.0.0.1:{offline_port}:127.0.0.1:{offline_port}", ssh[-1],
            ]
    return commands, env, ports


def supervise(commands, env, ports, state):
    processes = {}
    retry = {}
    running = True

    def stop(_signum, _frame):
        nonlocal running
        running = False

    previous_term = signal.signal(signal.SIGTERM, stop)
    previous_int = signal.signal(signal.SIGINT, stop)
    try:
        while running:
            current = time.monotonic()
            for name, command in commands.items():
                process = processes.get(name)
                if process is not None and process.poll() is None:
                    continue
                if process is not None:
                    print(f"{name} exited ({process.returncode}), retrying", flush=True)
                    processes.pop(name)
                    retry[name] = current + 10
                if current < retry.get(name, 0):
                    continue
                if name.startswith("tunnel-") and not port_open(ports["files"]):
                    continue
                if name in ports and port_open(ports[name]):
                    print(f"{name}: port already in use, waiting", flush=True)
                    retry[name] = current + 10
                    continue
                log_path = state / f"{name}.log"
                if log_path.is_symlink():
                    raise RuntimeError(f"Refusing symlink log: {log_path}")
                if log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
                    log_path.replace(log_path.with_suffix(".log.1"))
                try:
                    with log_path.open("ab") as log:
                        processes[name] = subprocess.Popen(command, env=env, cwd=Path.home(),
                                                           stdin=subprocess.DEVNULL, stdout=log,
                                                           stderr=subprocess.STDOUT, start_new_session=True)
                    print(f"Started {name} (PID {processes[name].pid})", flush=True)
                except OSError as error:
                    print(f"{name}: {error}", file=sys.stderr, flush=True)
                    retry[name] = current + 10
            time.sleep(2)
    finally:
        for process in processes.values():
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for process in processes.values():
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)
    return 0


def serve(cluster, args):
    os.umask(0o077)
    state = Path(args.state_dir or Path.home() / ".local/state/nodemesh" / cluster.fleet).expanduser()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if state.is_symlink() or state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise RuntimeError("Supervisor state directory must be owned by the operator with mode 0700")
    commands, env, ports = command_plan(cluster, args)
    fd = os.open(str(state / "supervisor.lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("A NodeMesh supervisor is already running for this state directory")
        for port in ports.values():
            if port_open(port):
                raise RuntimeError(f"Port {port} is already listening; reuse the existing service or choose a free port")
        print(f"Private supervisor logs: {state}", flush=True)
        return supervise(commands, env, ports, state)
