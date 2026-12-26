#!/usr/bin/env bash
set -euo pipefail
umask 077
source_dir=$(cd "$(dirname "$0")" && pwd)
destination=${1:?Usage: bash control/prepare-offline.sh /path/to/offline-binaries}
mkdir -p "$destination"
cd "$destination"
for name in runner shim; do
  if grep "  $name$" "$source_dir/binaries.sha256" | sha256sum -c --status; then
    continue
  fi
  curl -fsSL --compressed --retry 2 \
    "https://dstack-runner-downloads.s3.eu-west-1.amazonaws.com/0.19.0/binaries/dstack-$name-linux-amd64" \
    -o "$name.part"
  expected=$(grep "  $name$" "$source_dir/binaries.sha256" | cut -d' ' -f1)
  printf '%s  %s\n' "$expected" "$name.part" | sha256sum -c
  mv -- "$name.part" "$name"
done
sha256sum -c "$source_dir/binaries.sha256"
