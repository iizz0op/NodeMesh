# Operations and validation

## Management services

Run the Linux/WSL management supervisor using a dedicated account:

```bash
python /path/to/NodeMesh/mesh.py serve
```

It owns the child processes it starts, keeps private logs under
`~/.local/state/nodemesh/<fleet>/`, and restarts exited children. A local lock prevents duplicate supervisors for the same state directory. It checks for an existing listening port before startup. Ctrl+C or SIGTERM stops its children.

Use the same management user's dstack configuration and state. The CLI assumes one controller or a separately configured dstack project. Change `--port` and configure your dstack client accordingly if you use a nonstandard port. Supervisor and dstack logs can include sensitive management details.

For automatic startup, run the foreground `serve` command under a user-level systemd service (or a WSL launch task). An example user unit follows; substitute absolute paths and enable it only after a successful interactive test:

```ini
[Unit]
Description=NodeMesh manager

[Service]
ExecStart=/home/gpu-admin/nodemesh/.venv/bin/python /home/gpu-admin/nodemesh/mesh.py serve
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```

Set the private inventory's `dstack` value to its absolute virtual-environment executable path for service launches.

With WSL, a Windows login task can launch `wsl.exe -d <distribution> -u <user> --exec <python> <mesh.py> serve`. Review its account and paths and confirm the VPN is connected when required.

## Offline controller

Some GPU servers are reachable by SSH yet cannot download the dstack host components. On a connected Linux management machine:

```bash
bash control/prepare-offline.sh "$HOME/.local/share/nodemesh/binaries"
python mesh.py serve --offline-dir "$HOME/.local/share/nodemesh/binaries"
```

The download script obtains the pinned dstack 0.19.0 amd64 runner and shim and verifies their SHA256 digests. The supervisor checks them again, binds a file server to loopback, and establishes an SSH reverse tunnel for each configured node. It sets the matching dstack download URLs to the node's loopback address. Keep that service and those tunnels available during enrollment and any subsequent runner downloads. The remote SSH server must permit the required loopback remote forwarding.

You can change the local and remote offline port together using `--offline-port`. Verify the port is available on all target nodes first. The offline directory may contain only the two verified files.

Docker images and machine packages still require separately prepared and checksum-verified distributions. See [Quick start](QUICKSTART.md#5-build-and-stage-the-smoke-image). The workflow does not require replacing the hosts' existing Docker engines.

### SSH jump hosts and constrained routes

For a target reachable via a jump host, verify both host keys and authorized accounts. One approach is to maintain an explicit loopback forwarding route on the manager:

```bash
ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 \
  -J jump-user@jump.example.test \
  -L 127.0.0.1:2222:127.0.0.1:22 nodemesh@gpu-hidden.example.test
```

Use the target's verified host key for `[127.0.0.1]:2222` in known_hosts before connecting through it. Fill the node's `host` and `port` in the inventory with `127.0.0.1` and `2222`, while retaining the correct target key and internal address. For restricted jump policies, coordinate the allowed forwarding or proxy command with the host operator. The initial forward needs its own supervised connection; NodeMesh supervises the configured reverse tunnels after SSH endpoints are reachable.

## Private cluster network

Every configured `internal_ip` must be reachable from other compute nodes. GPU collectives must use a route available inside the task environment. A private LAN or a WireGuard overlay can provide this.

Example of a two-node site-to-site WireGuard configuration (documentation addresses only).

```ini
# gpu-a, /etc/wireguard/nmcluster0.conf
[Interface]
Address = 198.51.100.10/24
ListenPort = 51820
PrivateKey = <gpu-a-private-key>

[Peer]
PublicKey = <gpu-b-public-key>
AllowedIPs = 198.51.100.11/32
Endpoint = 192.0.2.11:51820
PersistentKeepalive = 20
```

On gpu-b, use its own interface address/key and the reciprocal peer and endpoint. Generate each private key on its own node, and exchange the public keys. Substitute a non-conflicting private subnet, use appropriate firewall rules and document changes. For hub-and-spoke networks, configure authorized IP forwarding on the hub and route each spoke's allowed prefixes through that hub. WireGuard's official [quick start](https://www.wireguard.com/quickstart/) explains key generation and interface setup.

Verify ping/route reachability between internal addresses and test that the selected interface and dstack-provided master IP are reachable in task containers. If configuring NCCL over TCP, select the appropriate interface via `NCCL_SOCKET_IFNAME` if necessary and set `NCCL_SOCKET_FAMILY=AF_INET`; the supplied smoke task disables RDMA. Confirm any firewall or MTU constraints.

## Multi-node GPU validation

The generic test expects two nodes with two GPUs each and a compatible PyTorch CUDA image with `torchrun`. Choose a base image that includes a version of PyTorch compatible with the installed drivers. Build the same SSH-enabled image on a connected builder, and stage it to all intended engines:

```bash
TORCH_BASE='<your-validated-pytorch-cuda-image>'
docker build --build-arg BASE_IMAGE="$TORCH_BASE" \
  -t nodemesh/torch-smoke:local -f images/smoke/Dockerfile images/smoke
```

Replace the placeholder before building. Record the image identity. If you need a different cluster size or GPU count, update `nodes` and `resources.gpu` in `examples/tasks/cluster-smoke.dstack.yml`. Adjust the workspace mount, image and NCCL interface settings to match your site.

```bash
python mesh.py health
python mesh.py submit --task examples/tasks/cluster-smoke.dstack.yml --no-repo
python mesh.py status
python mesh.py run-logs --run nodemesh-cluster-smoke --job 0
python mesh.py run-logs --run nodemesh-cluster-smoke --job 1
```

The task uses dstack's `DSTACK_NODE_RANK`, `DSTACK_NODES_NUM`, `DSTACK_GPUS_PER_NODE` and `DSTACK_MASTER_NODE_IP` to launch `torchrun`. Every rank reduces both a 4-byte and a 1-MiB CUDA tensor. For a world size of four, every result must equal 10. The rank IDs must cover the expected world size exactly once at each size. Review the actual allocated GPU device identifiers and the workspace marker for each node.

Successful acceptance consists of the expected GPU inventory, all `NCCL_OK` markers, distinct ranks, `WORKSPACE_OK` for every allocated node, completed jobs in dstack, and released resources. On a shared machine, unrelated GPU processes may remain active; use scheduler records and NVML together to identify ownership.

## Embedded worker and diagnostics

`health` streams the NVML script over verified SSH and reads actual GPU UUIDs and compute-process presence. It also validates work mounts and the dstack SSH fleet table. `healthy: true` describes the node check; `scheduler_ready: true` describes the matching scheduler inventory. GPU occupancy can change between commands, so neither result reserves hardware.

`check --node NAME` reports OS, Docker metadata and disks without making changes. When a host's `nvidia-smi` is suspect, use independent NVML output. The manual `diagnostics/test-docker-gpu.sh` is intended only for an idle pre-enrollment target with an authorized Docker engine. Use scheduled smoke tests for enrolled nodes.

If dstack records fail, the fleet is absent, or the scheduler and real workload disagree, check the management process, SSH routes, NVML and existing job outputs before restarting anything or submitting replacement work. Preserve records and use the same deployment paths until the current task ownership is established.

## Release verification

The original NodeMesh deployment demonstrated three machines and six GPUs, native dstack allocation, a six-rank NCCL collective and resumable artifact publication. The public templates use illustrative inventory values and require a site-specific hardware test. The local test suite exercises configuration, CLI arguments, SHA256 manifests, conflict detection and synchronization order without SSH connections or GPU allocation.
