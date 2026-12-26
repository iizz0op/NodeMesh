import json
import tempfile
import unittest
from pathlib import Path

from nodemesh.config import ROOT, artifact_config, fleet_config, load_config
from nodemesh.transport import fleet_ready, ssh_args

EXAMPLE = ROOT / "cluster" / "machines.example.json"


class ConfigTests(unittest.TestCase):
    def test_example_inventory(self):
        cluster = load_config(EXAMPLE)
        self.assertEqual(len(cluster.nodes), 2)
        self.assertEqual(cluster.source.name, "gpu-a")
        self.assertEqual([node.name for node in cluster.destinations()], ["gpu-b"])
        self.assertIn('hostname: "192.0.2.10"', fleet_config(cluster))
        self.assertIn('internal_ip: "198.51.100.11"', fleet_config(cluster))
        self.assertIn("read only = yes", artifact_config(cluster))
        self.assertIn("hosts allow = 198.51.100.11", artifact_config(cluster))
        command = ssh_args(cluster, cluster.nodes[0])
        self.assertIn("-oStrictHostKeyChecking=yes", command)
        self.assertEqual(command[-1], "nodemesh@192.0.2.10")

    def changed_config(self, modify):
        data = json.loads(EXAMPLE.read_text())
        modify(data)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "custom.json"
            path.write_text(json.dumps(data))
            return load_config(path)

    def test_custom_names_and_count(self):
        cluster = self.changed_config(lambda raw: raw["nodes"].append({
            **raw["nodes"][1], "name": "edge-3", "host": "192.0.2.12",
            "internal_ip": "198.51.100.12", "gpu_count": 1,
        }))
        self.assertEqual(len(cluster.destinations()), 2)
        self.assertIn("198.51.100.12", artifact_config(cluster))
        self.assertEqual(cluster.node("edge-3").gpu_count, 1)

    def test_duplicate_node_names_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate node name"):
            self.changed_config(lambda raw: raw["nodes"][1].update(name="gpu-a"))

    def test_duplicate_ssh_endpoint_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate node SSH endpoint"):
            self.changed_config(lambda raw: raw["nodes"][1].update(host="192.0.2.10"))

    def test_invalid_workspace_path_rejected(self):
        with self.assertRaisesRegex(ValueError, "workspace_path"):
            self.changed_config(lambda raw: raw.update(workspace_path="/mnt/../etc"))

    def test_gpu_inventory_must_match_count(self):
        with self.assertRaisesRegex(ValueError, "each configured GPU"):
            self.changed_config(lambda raw: raw["nodes"][0].update(gpu_uuids=["GPU-abc"]))

    def test_no_sync_to_source(self):
        cluster = load_config(EXAMPLE)
        with self.assertRaisesRegex(ValueError, "cannot also be a destination"):
            cluster.destinations(["gpu-a"])

    def test_no_duplicate_sync_destination(self):
        cluster = load_config(EXAMPLE)
        with self.assertRaisesRegex(ValueError, "distinct destination"):
            cluster.destinations(["gpu-b", "gpu-b"])

    def test_fleet_ready_requires_expected_healthy_rows(self):
        output = """ FLEET      INSTANCE  BACKEND        RESOURCES          STATUS
 example    0         ssh (remote)  2xGPU              busy
                                     (24GB)
            1         ssh (remote)  2xGPU              idle
 another    0         ssh (remote)  1xGPU              busy
"""
        self.assertTrue(fleet_ready(output, "example", 2))
        self.assertFalse(fleet_ready(output, "example", 3))
        self.assertFalse(fleet_ready(output.replace("idle", "unreachable"), "example", 2))
        self.assertFalse(fleet_ready(output, "missing", 1))


if __name__ == "__main__":
    unittest.main()
