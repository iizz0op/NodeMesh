# Deployment guide

## 1. Prepare the management machine

Use Linux or WSL2 with Python 3.10+, OpenSSH, Git and access to the target hosts.
NodeMesh is tested against the dstack 0.19.0 interface. The offline runner, shim and Miniforge recipes target Linux amd64. Other architectures and scheduler versions require corresponding artifacts and verification.

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dstack.txt
cp cluster/machines.example.json cluster/machines.json
```

Use a dedicated management account. Create its SSH keys locally, authorize the intended public keys on the GPU servers, and verify each host fingerprint via a trusted channel before adding it to the management user's known_hosts. Use the same pre-verified route for both NodeMesh and dstack. Confirm the intended account meets the SSH Fleet installation prerequisites in the [dstack documentation](https://dstack.ai/docs/concepts/fleets/).

## 2. Describe your cluster

Edit the copy of the example inventory. All sample IP addresses are from RFC 5737 documentation ranges; replace them with actual reachable addresses.

| Field | Meaning |
| --- | --- |
| `fleet` | Name of the dstack SSH fleet |
| `project` | dstack project containing the fleet and business runs |
| `dstack` | Executable name or full Linux path, for example `/home/gpu-admin/nodemesh/.venv/bin/dstack` |
| `ssh_user` | Authorized account common to the nodes |
| `workspace_path` | Identical absolute host path on all nodes |
| `nodes[].name` | Unique friendly name |
| `nodes[].host`, `port` | SSH endpoint reachable from the manager |
| `nodes[].identity_file` | Absolute local key path or path under `~/` |
| `nodes[].internal_ip` | IPv4 address reachable between nodes and used as a dstack internal IP |
| `nodes[].workspace_uuid` | Filesystem UUID of the exact work mount |
| `nodes[].workspace_fsroot` | FSROOT, for example `/nodemesh` after a bind mount |
| `nodes[].gpu_count` | Number of physical GPUs expected on that machine |
| `nodes[].gpu_uuids` | Optional exact physical GPU UUID inventory. Fill this after checking the hardware |
| `artifacts.source` | Node that owns the primary model and dataset versions |
| `artifacts.port`, `secrets_file` | Internal rsync daemon port and absolute source secret-file location |

For jump-host access, establish an authorized local SSH forwarding route as described in [Operations](OPERATIONS.md). Record its local endpoint in the node inventory.

```bash
python mesh.py validate
python mesh.py check --node gpu-a
python mesh.py check --node gpu-b
```

`validate` only parses the local JSON. The other commands make read-only SSH queries.

## 3. Prepare the GPU nodes

Each Linux node requires a working NVIDIA driver, NVIDIA container runtime, Docker, SSH server, system Python 3.6+, and the utilities used by the worker (`findmnt`, `df`, `rsync`, `bash`, `sha256sum`). Confirm the Docker engine that dstack will use and its storage location. Docker client and engine versions may differ.

On a server, run the following with the intended user:

```bash
nvidia-smi -L
lsblk -f
df -hT
docker info
```

Install missing packages using the appropriate distribution procedure and [NVIDIA's container toolkit guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). Coordinate installation and service restarts with the server operator. On shared machines, distinguish existing rootless/system engines and verify the socket before any changes.

### Prepare the workspace mount

Example for a pre-existing data disk mounted at `/data` with a dedicated directory named `nodemesh`. First verify the actual disk and ownership. Substitute your paths and account.

```bash
mountpoint -q /data
findmnt -n -M /data -o SOURCE,UUID,FSROOT
sudo install -d -m 0700 -o nodemesh -g nodemesh /data/nodemesh
# Use an unused mount directory; inspect it before creating the bind.
sudo install -d -m 0700 /mnt/nodemesh_work
sudo mount --bind /data/nodemesh /mnt/nodemesh_work
findmnt -n -M /mnt/nodemesh_work -o SOURCE,UUID,FSROOT
stat -c '%U:%a' /mnt/nodemesh_work
df -hT /mnt/nodemesh_work
```

Record the exact UUID and FSROOT in your private inventory. NodeMesh requires the workspace alias itself to be a mount point and owned by the configured SSH user. A dedicated filesystem can also be mounted directly at the workspace path, commonly with FSROOT `/`. Use your system's mount configuration for persistence. Ensure the work disk is mounted before the dstack shim or artifact daemon starts. If changing an active server, first coordinate its workloads.

After preparing all nodes:

```bash
python mesh.py storage
python mesh.py workspace-init
python mesh.py workspace-status
```

These commands validate identity and ownership before any workspace directory creation.

## 4. Start dstack and enroll your servers

On a clean management account, run the local supervisor in a separate terminal:

```bash
python mesh.py serve
```

It launches dstack on loopback at `http://127.0.0.1:3000`. If you already have a dstack controller, use its client configuration and omit this step. The pinned [offline controller workflow](OPERATIONS.md#offline-controller) covers restricted networks.

Use the server's login instructions to obtain the admin token, then configure the client interactively with `dstack config`. Keep the token in the manager's private configuration. The inventory's project name must match the configured project.

Generate the fleet YAML and review it:

```bash
python mesh.py fleet-config --output cluster/fleet.generated.dstack.yml
cat cluster/fleet.generated.dstack.yml
dstack apply --project main -f cluster/fleet.generated.dstack.yml
```

Replace `main` if using another configured project. Enrollment installs/registers the dstack host components on the nominated nodes. Confirm the target hosts, the approved SSH user and resource plan before applying.

```bash
python mesh.py status
python mesh.py health
```

The healthy status is based separately on the GPU/workspace check and on the scheduler's SSH fleet table. Busy nodes can be healthy. If the scheduler and observed processes disagree, investigate before submitting another job.

Use a dstack project dedicated to the intended NodeMesh fleet. The task submission wrapper uses dstack's reuse flag to allocate existing fleet instances in that project. When multiple fleets share a project, constrain placement in the task configuration or use a separate project.

## 5. Build and stage the smoke image

On a connected build machine with sufficient Docker storage, build an image that contains the SSH server expected by dstack:

```bash
docker build -t nodemesh/smoke:local -f images/smoke/Dockerfile images/smoke
docker image inspect nodemesh/smoke:local --format '{{.Id}}'
docker save -o smoke.tar nodemesh/smoke:local
sha256sum smoke.tar
```

Transfer the same archive through your approved storage/SSH mechanism to the intended nodes. Verify its hash, load it into the exact Docker engine used by dstack, and compare image IDs:

```bash
docker load -i smoke.tar
docker image inspect nodemesh/smoke:local --format '{{.Id}}'
```

The recipe accepts `--build-arg BASE_IMAGE=...` so you can use an explicitly validated base image. Keep large image archives on a data disk. The small Python image relies on host injection of the CUDA driver library via the NVIDIA container runtime.

## 6. Submit the first job

Review and adjust `examples/tasks/gpu-smoke.dstack.yml`, particularly the mounted host path, GPU and disk resources, image and target fleet. The sample uses one GPU and the default workspace path. Use a separate task name for each intended run.

```bash
python mesh.py submit --task examples/tasks/gpu-smoke.dstack.yml --no-repo --dry-run
python mesh.py submit --task examples/tasks/gpu-smoke.dstack.yml --no-repo
python mesh.py status
python mesh.py run-logs --run nodemesh-gpu-smoke --job 0
```

Expected markers are `CUDA_OK 42` and `WORKSPACE_OK`, followed by a completed run and released resources. For multi-node validation and recovery, continue to [Operations](OPERATIONS.md).
