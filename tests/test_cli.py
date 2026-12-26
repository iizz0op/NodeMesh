import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nodemesh.cli import health_node, main
from nodemesh.config import ROOT, load_config

EXAMPLE = ROOT / "cluster" / "machines.example.json"


class CliTests(unittest.TestCase):
    def test_submit_preview_uses_external_project(self):
        with tempfile.TemporaryDirectory(prefix="NodeMesh test ") as folder:
            external = Path(folder)
            task = external / "my task.dstack.yml"
            task.write_text("type: task\n")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout), patch("nodemesh.cli.dstack_call") as dstack:
                code = main(["--config", str(EXAMPLE), "submit", "--task", str(task),
                             "--project-dir", str(external), "--no-repo", "--yes", "--dry-run"])
            self.assertEqual(code, 0)
            dstack.assert_not_called()
            preview = json.loads(stdout.getvalue())
            self.assertEqual(Path(preview["cwd"]), external.resolve())
            self.assertEqual(preview["argv"], ["dstack", "apply", "-f", str(task.resolve()),
                                               "-R", "--no-repo", "-y", "-d"])

    def test_submit_attach_and_interactive(self):
        task = ROOT / "examples/tasks/gpu-smoke.dstack.yml"
        with patch("nodemesh.cli.dstack_call") as dstack:
            dstack.return_value.returncode = 0
            self.assertEqual(main(["--config", str(EXAMPLE), "submit", "--task", str(task), "--attach"]), 0)
            self.assertEqual(dstack.call_args.args[1], ["apply", "-f", str(task.resolve()), "-R"])

    def test_missing_config_fails_locally(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "absent.json"
            with contextlib.redirect_stderr(io.StringIO()) as stderr, patch("nodemesh.cli.remote") as remote:
                code = main(["--config", str(path), "health"])
            self.assertEqual(code, 1)
            self.assertIn("Cluster config not found", stderr.getvalue())
            remote.assert_not_called()

    def test_health_busy_gpu_can_be_healthy(self):
        cluster = load_config(EXAMPLE)
        with patch("nodemesh.cli.workspace.operation", return_value={"available_bytes": 123}), \
                patch("nodemesh.cli.remote", return_value="0 GPU-example1 compute_active True\n1 GPU-example2 compute_active False"):
            result = health_node(cluster, cluster.nodes[0])
        self.assertTrue(result["healthy"])
        self.assertEqual(result["gpu_compute_active"], 1)

    def test_health_duplicate_gpu_is_unhealthy(self):
        cluster = load_config(EXAMPLE)
        with patch("nodemesh.cli.workspace.operation", return_value={}), \
                patch("nodemesh.cli.remote", return_value="0 GPU-example1 compute_active True\n1 GPU-example1 compute_active False"):
            result = health_node(cluster, cluster.nodes[0])
        self.assertFalse(result["healthy"])

    def test_generated_file_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fleet.yml"
            options = ["--config", str(EXAMPLE), "fleet-config", "--output", str(path)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(options), 0)
            original = path.read_bytes()
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(options), 1)
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
