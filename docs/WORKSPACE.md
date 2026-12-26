# Workspaces, Conda and artifact synchronization

## Workspace layout

On every GPU node, the workspace is a separately verified local filesystem mounted at the configured `workspace_path` (default `/mnt/nodemesh_work`).

```text
/mnt/nodemesh_work/
  conda/
    installers/
    locks/
    miniforge3/
  envs/
    base-py312/
  projects/
  models/
  datasets/
  cache/
    conda-pkgs/
    pip/
    huggingface/
  outputs/
  .nodemesh-sync/
```

NodeMesh verifies the exact filesystem UUID, mount FSROOT, path and ownership before workspace operations. `workspace-init` creates the standard subdirectories. It doesn't install the OS mount or move data.

dstack tasks typically mount `/mnt/nodemesh_work:/work`. Use a project or version directory under the appropriate subtree. Adapt the host path in task YAML if you chose a different `workspace_path`.

### Python/Conda baseline

The optional pinned Miniforge3 25.3.1-0 Linux x86-64 installer establishes an offline Python 3.12 baseline. It is compatible only with supported host userspaces. Use a compatible container if the host's glibc or CUDA driver cannot support your business environment.

On a connected machine:

```bash
curl -fL -o Miniforge3-25.3.1-0-Linux-x86_64.sh \
  https://github.com/conda-forge/miniforge/releases/download/25.3.1-0/Miniforge3-25.3.1-0-Linux-x86_64.sh
printf '%s  %s\n' \
  376b160ed8130820db0ab0f3826ac1fc85923647f75c1b8231166e3d559ab768 \
  Miniforge3-25.3.1-0-Linux-x86_64.sh | sha256sum -c
```

With `workspace-init` already complete, distribute that verified installer to each node's `conda/installers/`. Use your authorized SSH or artifact distribution path, and ensure the destination remains on the expected mounted disk. Then run:

```bash
python mesh.py conda-setup
python mesh.py conda-info
```

The installer is checked again on each node. The baseline is built entirely from its embedded package archives, and the package fingerprints are compared across nodes. Incomplete environments may require manual examination before retrying. Avoid replacing business environments in place.

To activate on a node:

```bash
source /mnt/nodemesh_work/conda/miniforge3/etc/profile.d/conda.sh
conda activate /mnt/nodemesh_work/envs/base-py312
```

Or copy and source `workspace/activate.sh` for cache variables. For containers that use the host Conda environment, mount the workspace at its absolute original path as shown in `examples/tasks/workspace-smoke.dstack.yml`.

The baseline contains Python environment tools. Build and test separate business-specific CUDA/PyTorch/vLLM environments against each node's actual driver and user space.

## Configure a source for models and datasets

One GPU node is designated as the source. Other nodes pull immutable directory versions directly over a trusted private or encrypted network. The manager coordinates SHA256 verification; it does not relay the data.

After running `workspace-init` on all the nodes:

```bash
python mesh.py artifact-config --output cluster/artifacts.local.conf
```

The generated config binds an rsync daemon to the source node's internal IPv4 address, enables read-only modules, requires authentication and limits access to the destination addresses. It contains no password. Transfer it to the source as the intended workspace owner, for example to `~/.config/nodemesh-artifacts/rsyncd.conf`.

On the source node, create a private credential with your secure password manager or interactively using Bash. Use the same password on clients; distribute it through your authorized secure channel.

```bash
umask 077
mkdir -p ~/.config/nodemesh-artifacts
chmod 700 ~/.config/nodemesh-artifacts
read -rsp 'New rsync password: ' secret; echo
printf 'nodemesh:%s\n' "$secret" > ~/.config/nodemesh-artifacts/server.secrets
chmod 600 ~/.config/nodemesh-artifacts/server.secrets
unset secret
```

Use a strong randomly generated password. If the inventory specifies a custom `secrets_file` path, use that path on the source instead. Keep the generated config and credential directory private.

On each destination, as the workspace owner:

```bash
umask 077
mkdir -p ~/.config/nodemesh-artifacts
chmod 700 ~/.config/nodemesh-artifacts
read -rsp 'Rsync password: ' secret; echo
printf '%s\n' "$secret" > ~/.config/nodemesh-artifacts/client.password
chmod 600 ~/.config/nodemesh-artifacts/client.password
unset secret
```

On the source, start the unprivileged daemon with the reviewed config, after verifying its workspace mount and private network address:

```bash
rsync --daemon --no-detach --config="$HOME/.config/nodemesh-artifacts/rsyncd.conf"
```

For persistence, run the same command as the dedicated workspace owner under your local service manager; add dependencies for the mount and private interface. [Example service configuration](../examples/nodemesh-artifacts.service) shows a Linux systemd template for the default workspace and user. Only allow the configured encrypted/private subnet to access the daemon.

Plain rsync daemon traffic is not encrypted by rsync itself. Use a verified private encrypted network (see [Operations](OPERATIONS.md#private-cluster-network)) across untrusted links.

## Synchronize a version

Place complete, stable files in a versioned directory on the source, for example:

```text
/mnt/nodemesh_work/models/example-org/model/v1/
/mnt/nodemesh_work/datasets/example-dataset/v2/
```

Then from the management machine or a business project:

```bash
python mesh.py sync --kind models --artifact example-org/model/v1
python mesh.py sync-verify --kind models --artifact example-org/model/v1
python mesh.py sync --kind datasets --artifact example-dataset/v2 --nodes gpu-b
```

The source content is hashed, transferred into per-version staging directories, checked there, and published by a rename only after it matches. The source is checked again before publication. Concurrent requests on an individual destination are serialized using a per-artifact lock. Existing identical versions are reused; conflicting versions require a new path. The operation can be retried after interruption. Multiple destinations publish independently, so rerunning a failed multi-destination sync can complete the missing copies.

Directories must contain ordinary files and directories only. Symbolic links, special files, nested filesystem mounts and a reserved `.rsync-partial` staging name are rejected. For a Hugging Face model, use complete local files instead of a cache snapshot made of external symlinks.

Source and destination disks need space for the actual content and any transfer scratch files. A repeat `sync` can reuse partial files; keep its private staging directory intact during recovery.

## Business data and results

Model and dataset synchronization is an explicit, versioned, source-to-destination publication method. Project code, outputs and caches are local to each node. Business projects should track their own task IDs, code/configuration versions, input ranges and output locations, and gather outputs after checking task progress.
