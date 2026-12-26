#!/bin/sh
# Manual pre-enrollment test on an idle, authorized host only.
set -eu
image=${1:?Pass a trusted local image containing Python 3 and CUDA-compatible userspace}
docker image inspect --format '{{.Id}}' "$image"
docker run --rm --pull=never --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --gpus device=0 --entrypoint /bin/sh "$image" \
  -ec 'nvidia-smi -L && python3 -c "import ctypes; assert ctypes.CDLL(\"libcuda.so.1\").cuInit(0)==0; print(\"CUDA_OK\")"'
