"""Remote workspace worker. Compatible with Linux system Python 3.6+."""

import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = None
CONFIG = Path.home() / ".config/nodemesh-artifacts"
DIRECTORIES = (
    "conda", "conda/installers", "conda/locks", "envs", "models", "datasets",
    "projects", "cache", "cache/conda-pkgs", "cache/pip", "cache/huggingface",
    "outputs", ".nodemesh-sync",
)


def mount_check(uuid, fsroot):
    actual = subprocess.check_output(["findmnt", "-n", "-M", str(ROOT), "-o", "UUID,FSROOT"]).decode().split()
    if actual != [uuid, fsroot] or ROOT.resolve() != ROOT or ROOT.stat().st_uid != os.getuid():
        raise RuntimeError("Workspace disk UUID, mount root, or ownership mismatch")


def safe_dir(path):
    if path.resolve() != path:
        raise RuntimeError("Unsafe directory path: " + str(path))
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.resolve() != path or not path.is_dir() or path.stat().st_uid != os.getuid():
        raise RuntimeError("Unsafe directory: " + str(path))


def setup():
    for directory in DIRECTORIES:
        safe_dir(ROOT / directory)
    return status()


def status():
    for directory in DIRECTORIES:
        path = ROOT / directory
        if not path.is_dir() or path.resolve() != path or path.stat().st_uid != os.getuid():
            raise RuntimeError("Missing or unsafe workspace directory: " + str(path))
    return {"workspace": str(ROOT), "directories": len(DIRECTORIES)}


def inspect():
    info = os.statvfs(str(ROOT))
    return {"workspace": str(ROOT), "available_bytes": info.f_bavail * info.f_frsize,
            "total_bytes": info.f_blocks * info.f_frsize}


def relative_path(value):
    path = PurePosixPath(value)
    if (not path.parts or path.is_absolute() or str(path) != value or
            any(part in (".", "..", ".rsync-partial") or
                not re.fullmatch(r"[A-Za-z0-9._-]+", part) for part in path.parts)):
        raise ValueError("Use a relative versioned directory such as organization/model/revision")
    return path


def artifact(kind, rel):
    if kind not in ("models", "datasets"):
        raise ValueError("Only models and datasets are artifacts")
    path = (ROOT / kind).joinpath(*relative_path(rel).parts)
    if path.resolve() != path:
        raise RuntimeError("Artifact path must not traverse a symlink")
    return path


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_manifest(path):
    """Hash names, nested directories, file contents and sizes; reject links/mount boundaries."""
    if not path.is_dir() or path.is_symlink() or path.resolve() != path:
        raise RuntimeError("Missing or unsafe artifact directory: " + str(path))
    device = ROOT.stat().st_dev
    if path.stat().st_dev != device:
        raise RuntimeError("Artifact directory is on a different filesystem")
    tree = hashlib.sha256()
    count = size = 0

    def error(exc):
        raise exc

    for directory, dirs, files in os.walk(str(path), onerror=error, followlinks=False):
        dirs.sort()
        files.sort()
        for name in dirs + files:
            if name == ".rsync-partial":
                raise RuntimeError("Artifact uses reserved rsync staging name")
            current = Path(directory) / name
            info = current.lstat()
            relative = str(current.relative_to(path))
            if info.st_dev != device or stat.S_ISLNK(info.st_mode):
                raise RuntimeError("Artifact contains a mount boundary or symlink: " + relative)
            if stat.S_ISDIR(info.st_mode):
                row = ("directory", relative)
            elif stat.S_ISREG(info.st_mode):
                digest = file_digest(current)
                final = current.stat()
                before = (info.st_size, info.st_mtime_ns, info.st_ino, info.st_dev)
                after = (final.st_size, final.st_mtime_ns, final.st_ino, final.st_dev)
                if before != after:
                    raise RuntimeError("File changed while hashing: " + relative)
                row = ("file", relative, info.st_size, digest)
                count += 1
                size += info.st_size
            else:
                raise RuntimeError("Unsupported artifact entry: " + relative)
            tree.update((json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n").encode())
    return {"sha256": tree.hexdigest(), "files": count, "bytes": size}


def stage_paths(kind, rel):
    destination = artifact(kind, rel)
    key = hashlib.sha256((kind + ":" + rel).encode()).hexdigest()
    parent = ROOT / ".nodemesh-sync" / kind
    safe_dir(parent)
    return destination, parent / key, parent / (key + ".lock")


def password_file():
    path = CONFIG / "client.password"
    if not path.is_file() or path.is_symlink() or path.stat().st_uid != os.getuid():
        raise RuntimeError("Missing or unsafe rsync client password file")
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise RuntimeError("The rsync client password file must have mode 0600")
    return path


def transfer(kind, rel, expected, source):
    destination, stage, lock_path = stage_paths(kind, rel)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if destination.exists():
            if tree_manifest(destination) == expected:
                return {"already_present": True}
            raise RuntimeError("Destination contains a different version; select a new versioned path")
        safe_dir(stage)
        info = os.statvfs(str(ROOT))
        if info.f_bavail * info.f_frsize < expected["bytes"]:
            # Partial files can be reused after interruption. Reserve space for any
            # remaining data, and let rsync report errors if it needs extra scratch space.
            preserved = sum((Path(directory) / name).lstat().st_size
                            for directory, _, files in os.walk(str(stage)) for name in files)
            if info.f_bavail * info.f_frsize + preserved < expected["bytes"]:
                raise RuntimeError("Insufficient destination disk space")
        cmd = ["rsync", "-rlt", "--checksum", "--partial-dir=.rsync-partial", "--delete-delay",
               "--no-links", "--no-specials", "--no-devices", "--timeout=120",
               "--password-file=" + str(password_file()),
               source + "/" + kind + "/" + rel + "/", str(stage) + "/"]
        try:
            subprocess.check_output(cmd, stderr=subprocess.STDOUT)
        except subprocess.CalledProcessError as error:
            raise RuntimeError("rsync transfer failed: " + error.output.decode(errors="replace"))
        if tree_manifest(stage) != expected:
            raise RuntimeError("Staged content does not match the source SHA256 manifest")
        return {"staged": True}


def publish(kind, rel, expected):
    destination, stage, lock_path = stage_paths(kind, rel)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if destination.exists():
            if tree_manifest(destination) != expected:
                raise RuntimeError("Conflicting destination artifact")
            return {"already_present": True}
        if tree_manifest(stage) != expected:
            raise RuntimeError("Staged artifact changed before publication")
        safe_dir(destination.parent)
        stage.rename(destination)
        return {"published": True}


def conda_info():
    base = ROOT / "conda/miniforge3/bin/conda"
    prefix = ROOT / "envs/base-py312"
    packages = json.loads(subprocess.check_output([str(base), "list", "--prefix", str(prefix), "--json"]))
    rows = sorted((item["name"], item["version"], item.get("build_string", item.get("build")),
                   item["channel"]) for item in packages)
    digest = hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
    return {
        "conda": subprocess.check_output([str(base), "--version"]).decode().strip(),
        "python": subprocess.check_output([str(prefix / "bin/python"), "--version"]).decode().strip(),
        "packages": len(packages),
        "package_sha256": digest,
    }


def main():
    global ROOT
    os.umask(0o077)
    root, uuid, fsroot, operation = sys.argv[1:5]
    args = sys.argv[5:]
    ROOT = Path(root)
    mount_check(uuid, fsroot)
    if operation == "inspect":
        result = inspect()
    elif operation == "setup":
        result = setup()
    elif operation == "status":
        result = status()
    elif operation == "manifest":
        result = tree_manifest(artifact(*args))
    elif operation == "transfer":
        result = transfer(args[0], args[1], json.loads(args[2]), args[3])
    elif operation == "publish":
        result = publish(args[0], args[1], json.loads(args[2]))
    elif operation == "conda-info":
        result = conda_info()
    else:
        raise SystemExit("Unknown worker operation")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
