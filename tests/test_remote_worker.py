import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

if os.name == "posix":
    from nodemesh import remote_worker as worker


@unittest.skipUnless(os.name == "posix", "Remote worker requires Linux/POSIX")
class RemoteWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.previous = worker.ROOT
        self.addCleanup(setattr, worker, "ROOT", self.previous)
        worker.ROOT = self.root
        worker.setup()

    def test_manifest_includes_names_contents_and_empty_directories(self):
        source = self.root / "models/example/v1"
        source.mkdir(parents=True)
        (source / "file.txt").write_text("original")
        first = worker.tree_manifest(source)
        self.assertEqual(first["files"], 1)
        (source / "empty").mkdir()
        second = worker.tree_manifest(source)
        self.assertNotEqual(first["sha256"], second["sha256"])
        (source / "file.txt").write_text("changed!")
        self.assertNotEqual(worker.tree_manifest(source)["sha256"], second["sha256"])

    def test_symlink_rejected(self):
        source = self.root / "models/version"
        source.mkdir()
        (source / "link").symlink_to("/etc")
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            worker.tree_manifest(source)

    def test_stage_and_atomic_publication_with_idempotent_retry(self):
        destination, stage, _ = worker.stage_paths("datasets", "example/v1")
        stage.mkdir()
        (stage / "data.bin").write_bytes(b"example-payload")
        expected = worker.tree_manifest(stage)
        self.assertFalse(destination.exists())
        self.assertEqual(worker.publish("datasets", "example/v1", expected), {"published": True})
        self.assertFalse(stage.exists())
        self.assertEqual(worker.tree_manifest(destination), expected)
        self.assertEqual(worker.publish("datasets", "example/v1", expected), {"already_present": True})
        with patch.object(worker, "password_file", side_effect=AssertionError("No transfer needed")):
            self.assertEqual(worker.transfer("datasets", "example/v1", expected, "unused"), {"already_present": True})
        (destination / "data.bin").write_bytes(b"conflict")
        with self.assertRaisesRegex(RuntimeError, "Conflicting"):
            worker.publish("datasets", "example/v1", expected)

    def test_mismatched_stage_is_not_published(self):
        destination, stage, _ = worker.stage_paths("models", "model/v1")
        stage.mkdir()
        (stage / "weights").write_bytes(b"old")
        expected = worker.tree_manifest(stage)
        (stage / "weights").write_bytes(b"new")
        with self.assertRaisesRegex(RuntimeError, "changed"):
            worker.publish("models", "model/v1", expected)
        self.assertFalse(destination.exists())
        self.assertTrue(stage.exists())

    @unittest.skipUnless(shutil.which("rsync"), "rsync is required for the loopback transfer test")
    def test_authenticated_rsync_stages_and_publishes(self):
        source_root = self.root / "test-rsync-source"
        source = source_root / "model/v1"
        source.mkdir(parents=True)
        (source / "weights.bin").write_bytes(b"original model content" * 1024)
        (source / "empty").mkdir()
        expected = worker.tree_manifest(source)
        credentials = self.root / "test-rsync-credentials"
        credentials.mkdir(mode=0o700)
        server_secret = credentials / "server.secrets"
        client_secret = credentials / "client.password"
        temporary_secret = secrets.token_hex(16)
        server_secret.write_text("nodemesh:" + temporary_secret + "\n")
        client_secret.write_text(temporary_secret + "\n")
        server_secret.chmod(0o600)
        client_secret.chmod(0o600)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        config = credentials / "rsyncd.conf"
        # An unprivileged daemon already runs as the selected workspace owner.
        # Root-run test environments must explicitly keep access to the temp directory.
        identity = f"uid = {os.getuid()}\ngid = {os.getgid()}\n" if os.getuid() == 0 else ""
        config.write_text(
            f"address = 127.0.0.1\nport = {port}\nuse chroot = no\n"
            f"{identity}read only = yes\n"
            f"lock file = {credentials}/rsync.lock\n"
            f"auth users = nodemesh\nsecrets file = {server_secret}\n"
            f"hosts allow = 127.0.0.1\nhosts deny = *\n"
            f"[models]\npath = {source_root}\n"
        )
        with subprocess.Popen(["rsync", "--daemon", "--no-detach", "--config=" + str(config)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as daemon:
            try:
                for _ in range(30):
                    if daemon.poll() is not None:
                        self.fail("Local rsync daemon exited")
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    self.fail("Local rsync daemon did not start")
                with patch.object(worker, "CONFIG", credentials):
                    result = worker.transfer("models", "model/v1", expected,
                                             f"rsync://nodemesh@127.0.0.1:{port}")
                self.assertEqual(result, {"staged": True})
                self.assertFalse(worker.artifact("models", "model/v1").exists())
                self.assertEqual(worker.publish("models", "model/v1", expected), {"published": True})
                self.assertEqual(worker.tree_manifest(worker.artifact("models", "model/v1")), expected)
            finally:
                daemon.terminate()
                daemon.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
