#!/bin/sh
# Read-only host inventory. No pulls, configuration changes or service restarts.
set -u
. /etc/os-release
printf '%s %s kernel=%s\n' "$PRETTY_NAME" "$(uname -m)" "$(uname -r)"
ldd --version | head -1
lsblk -e7 -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,UUID
df -hT -x tmpfs -x devtmpfs -x squashfs
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=uuid,name,driver_version,memory.free --format=csv
fi
for unit in docker containerd; do
  printf '%s: %s\n' "$unit" "$(systemctl is-active "$unit" 2>/dev/null || true)"
done
if command -v docker >/dev/null 2>&1; then
  docker --version
  docker info --format 'Engine={{.ServerVersion}} root={{.DockerRootDir}} default={{.DefaultRuntime}} runtimes={{json .Runtimes}}' ||
    echo 'Docker is inaccessible as this SSH user; verify the intended socket with the operator.'
fi
exit 0
