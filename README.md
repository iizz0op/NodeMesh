# NodeMesh

**Bring your own GPU servers. Give AI projects and agents a common compute entry point.**

[简体中文](README.zh-CN.md) · [Quick start](docs/QUICKSTART.md) · [Workspace and artifacts](docs/WORKSPACE.md) · [Operations](docs/OPERATIONS.md)

NodeMesh is a small, self-hosted infrastructure toolkit for researchers, small teams and independent developers with existing Linux GPU servers. It uses [dstack](https://github.com/dstackai/dstack) for scheduling and provides an inventory-driven interface for SSH access, verified local workspaces, distributed artifact storage, and job submission from other repositories.

```mermaid
flowchart TD
    A[Business projects / AI agents] --> B[NodeMesh CLI]
    B --> C[dstack scheduler]
    B --> D[SSH inventory and diagnostics]
    C --> E[GPU server A]
    C --> F[GPU server B]
    C --> G[Additional GPU servers]
    F <-->|SHA256-verified artifacts| E
    G <-->|SHA256-verified artifacts| E
```

## Why NodeMesh?

- **Existing hardware:** enroll your own SSH-accessible NVIDIA GPU servers. Keep workload scheduling in dstack and use the same task entry point across projects.
- **Agent-ready:** provide agents with a documented cluster inventory, health checks, task submission, and artifact sync through a simple CLI.
- **Local workspaces:** allocate data disks explicitly, expose a common host path, and verify filesystem identity before workspace operations.
- **Distributed artifacts:** publish immutable model and dataset versions from a designated source using authenticated rsync, resumable staging, and SHA256 tree validation.
- **Offline-friendly management:** optionally serve checksum-pinned dstack runner and shim binaries through authenticated SSH reverse tunnels. Supervise management processes with automatic retries.
- **Environment consistency:** create a Python 3.12 Conda baseline from a pinned Miniforge installer and compare package manifests.
- **Multi-node execution:** run a scheduled CUDA smoke test, a workspace test or an illustrative PyTorch NCCL collective across nodes.

The management CLI uses Python's standard library. dstack, NVIDIA drivers, Docker, rsync and Miniforge remain separate components.

## Quick start

Run on a Linux management machine or in WSL2. The examples assume x86-64 Linux GPU nodes and Python 3.10+ on the manager.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dstack.txt

cp cluster/machines.example.json cluster/machines.json
# Edit the private inventory: replace every example host, internal IP,
# SSH key path, disk UUID, filesystem root and GPU count as appropriate.
python mesh.py validate
python mesh.py machines
python mesh.py fleet-config --output cluster/fleet.generated.dstack.yml
```

Prepare verified SSH access, the GPU runtime and the work disks, then start or configure dstack and explicitly enroll the fleet. Follow the [step-by-step guide](docs/QUICKSTART.md).

```bash
python mesh.py health
python mesh.py status
python mesh.py storage
```

From a separate business project:

```bash
python /path/to/NodeMesh/mesh.py submit \
  --project-dir . --task ./task.dstack.yml
```

Use `--dry-run` for a local command preview, `--yes` for automation, and `--no-repo` when the code is already on the mounted disk or inside the image.

### Windows

Use the PowerShell entry point to call the same CLI inside WSL. Configure the distribution and Linux account as needed.

```powershell
$env:NODEMESH_WSL_DISTRO = 'Ubuntu-24.04'
$env:NODEMESH_WSL_USER = 'gpu-admin'
.\mesh.ps1 health
.\mesh.ps1 status
.\mesh.ps1 submit -ProjectDir 'C:\MyProject' -Config 'C:\MyProject\task.dstack.yml'
```

Set the inventory's `dstack` field to the absolute Linux path to the dstack executable when it is installed in a virtual environment.

## CLI overview

| Command | Purpose |
| --- | --- |
| `validate`, `machines` | Check and examine the local inventory |
| `fleet-config` | Generate a dstack fleet YAML |
| `health` | Verify mounted storage, GPU inventory/occupancy and scheduler readiness |
| `status`, `storage`, `check` | Inspect workload history, verified disk capacity and a node |
| `submit`, `run-logs` | Submit using existing fleet resources and read logs |
| `workspace-init`, `workspace-status` | Initialize or validate the shared workspace structure |
| `artifact-config` | Generate the source's read-only rsync daemon configuration |
| `sync`, `sync-verify` | Transfer or verify an immutable artifact version |
| `conda-setup`, `conda-info` | Build or inspect an offline Conda baseline |
| `serve` | Supervise the local dstack server and optional offline file service/tunnels |

Run `python mesh.py --help` and `python mesh.py COMMAND --help` for options. For a private inventory outside the repository, use `--config /path/to/inventory.json` before the command or set `NODEMESH_CONFIG`.

## Repository layout

| Path | Contents |
| --- | --- |
| `nodemesh/` | Inventory validation, scheduling, SSH transport, workspace synchronization and supervision |
| `cluster/machines.example.json` | Example inventory with reserved documentation addresses |
| `examples/tasks/` | dstack task templates |
| `control/`, `diagnostics/` | Offline component and read-only host diagnostics |
| `workspace/`, `images/` | Offline Conda installer and test image recipe |
| `docs/`, `AGENTS.md` | Operator and AI-agent instructions |
| `tests/` | Local regression checks that need no GPU or live server |

## Project status

NodeMesh is extracted from an operational three-node, six-GPU deployment. The original environment validated dstack multi-node scheduling, NCCL AllReduce, workspace mounts, artifact synchronization and supervisor recovery.

This portable edition is an initial **0.1.0** release candidate. Its inventory, command construction, synchronization logic and examples are locally testable. Re-run the scheduled smoke tests on each new cluster to validate its hardware, runtime and network. See [Operations](docs/OPERATIONS.md) for the validation procedure.

## Development

```bash
python -m unittest discover -s tests -v
```

The public repository contains source code and illustrative configuration. Keep real inventories, keys, tokens, scheduler state, logs, weights, and datasets outside version control.

## License

[MIT](LICENSE).
