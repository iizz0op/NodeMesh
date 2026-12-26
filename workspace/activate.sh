#!/usr/bin/env bash
# Source this file after workspace-init and conda-setup.
work=${NODEMESH_WORKSPACE:-/mnt/nodemesh_work}
source "$work/conda/miniforge3/etc/profile.d/conda.sh"
conda activate "$work/envs/base-py312"
export CONDA_PKGS_DIRS="$work/cache/conda-pkgs"
export CONDA_ENVS_PATH="$work/envs"
export PIP_CACHE_DIR="$work/cache/pip"
export HF_HOME="$work/cache/huggingface"
