#!/usr/bin/env bash
set -euo pipefail
umask 077

work=${1:?workspace required}
uuid=${2:?workspace UUID required}
fsroot=${3:?workspace filesystem root required}
test "$(findmnt -n -M "$work" -o UUID)" = "$uuid"
test "$(findmnt -n -M "$work" -o FSROOT)" = "$fsroot"
test "$(realpath -e "$work")" = "$work"
test "$(stat -c %u "$work")" = "$(id -u)"
file=Miniforge3-25.3.1-0-Linux-x86_64.sh
digest=376b160ed8130820db0ab0f3826ac1fc85923647f75c1b8231166e3d559ab768
installer=$work/conda/installers/$file
base=$work/conda/miniforge3
env=$work/envs/base-py312
test ! -L "$base"
test ! -L "$env"
test "$(realpath -e "$installer")" = "$installer"
echo "$digest  $installer" | sha256sum -c
for directory in "$work/conda" "$work/conda/locks" "$work/envs" "$work/cache"; do
  test "$(realpath -e "$directory")" = "$directory"
  test "$(stat -c %u "$directory")" = "$(id -u)"
done
export TMPDIR="$work/cache/conda-tmp"
mkdir -p "$TMPDIR"
test "$(realpath -e "$TMPDIR")" = "$TMPDIR"
if [ ! -e "$base" ]; then
  bash "$installer" -b -k -p "$base"
fi
test "$(realpath -e "$base")" = "$base"
test "$("$base/bin/conda" --version)" = 'conda 25.3.1'
test "$("$base/bin/python" -c 'import sys;print("%d.%d" % sys.version_info[:2])')" = 3.12

if [ ! -e "$env" ]; then
  # Build from exactly the package archives embedded in the checked installer.
  lock=$(mktemp "$work/conda/locks/local-explicit.XXXXXXXX")
  trap 'rm -f -- "$lock"' EXIT
  "$base/bin/conda" list --explicit | "$base/bin/python" -c '
import sys
from pathlib import Path
from urllib.parse import urlsplit
cache = Path(sys.argv[1]) / "pkgs"
print("@EXPLICIT")
for line in sys.stdin:
    if line.startswith(("https://", "http://", "file://")):
        archive = cache / Path(urlsplit(line.strip()).path).name
        if not archive.is_file():
            raise SystemExit("Missing offline archive: " + str(archive))
        print(archive.as_uri())
' "$base" > "$lock"
  CONDA_PKGS_DIRS="$base/pkgs" "$base/bin/conda" create --offline --yes --file "$lock" --prefix "$env"
  mv -f -- "$lock" "$work/conda/locks/miniforge-local-linux-64.explicit.txt"
  trap - EXIT
fi
test "$(realpath -e "$env")" = "$env"
test "$("$env/bin/python" -c 'import sys;print("%d.%d" % sys.version_info[:2])')" = 3.12
lock=$(mktemp "$work/conda/locks/base-explicit.XXXXXXXX")
trap 'rm -f -- "$lock"' EXIT
"$base/bin/conda" list --prefix "$env" --explicit > "$lock"
mv -f -- "$lock" "$work/conda/locks/base-linux-64.explicit.txt"
trap - EXIT
"$env/bin/python" --version
