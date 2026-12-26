import contextlib
import io
import unittest
from unittest.mock import patch

from nodemesh import workspace
from nodemesh.config import ROOT, load_config

EXAMPLE = ROOT / "cluster" / "machines.example.json"
MANIFEST = {"sha256": "a" * 64, "files": 1, "bytes": 16}


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.cluster = load_config(EXAMPLE)
        self.targets = self.cluster.destinations()

    def test_sync_publish_after_source_stability_check(self):
        events = []

        def fake_manifest(_cluster, node, _kind, _artifact):
            events.append(("manifest", node.name))
            return MANIFEST

        def fake_operation(_cluster, node, action, *args, **kwargs):
            events.append((action, node.name))
            return {action: True}

        with patch.object(workspace, "manifest", side_effect=fake_manifest), \
                patch.object(workspace, "operation", side_effect=fake_operation), \
                contextlib.redirect_stdout(io.StringIO()):
            workspace.sync(self.cluster, "models", "model/v1", self.targets)
        self.assertEqual(events, [("manifest", "gpu-a"), ("transfer", "gpu-b"),
                                  ("manifest", "gpu-a"), ("publish", "gpu-b"),
                                  ("manifest", "gpu-b")])

    def test_changed_source_prevents_publish(self):
        changed = {**MANIFEST, "bytes": 17}
        with patch.object(workspace, "manifest", side_effect=[MANIFEST, changed]), \
                patch.object(workspace, "operation", return_value={"staged": True}) as operation, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Source changed"):
                workspace.sync(self.cluster, "models", "model/v1", self.targets)
        self.assertEqual(operation.call_count, 1)
        self.assertEqual(operation.call_args.args[2], "transfer")

    def test_versioned_paths_reject_traversal_locally(self):
        for value in ("/root", "../models", "a/../b", "a//b", "a/.rsync-partial"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                workspace.validate_artifact(value)
        workspace.validate_artifact("example-org/model/v1")

    def test_verify_detects_content_mismatch(self):
        with patch.object(workspace, "manifest", side_effect=[MANIFEST, {**MANIFEST, "sha256": "b" * 64}]):
            with self.assertRaisesRegex(RuntimeError, "SHA256"):
                workspace.verify(self.cluster, "datasets", "data/v1", self.targets)


if __name__ == "__main__":
    unittest.main()
