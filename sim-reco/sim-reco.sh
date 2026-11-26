#!/usr/bin/env bash
set -e

t1=$(date +%s)

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <detector> <input_file> <output_file>"
  exit 1
fi

detector=$1
input_file=$2
output_file=$3

project_dir="/eos/home-b/bdudar/projects/mlpf-prod-2026/sim-reco"

if [ -f "$output_file" ]; then
  echo "Output file already exists, skipping (likely a rerun after eviction)."
  exit 0
fi

echo "detector ${detector}"
echo "input_file ${input_file}"
echo "output_file ${output_file}"

# Wrapper function avoids passing CLI arguments to the source command
setup_key4hep_environment() {
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags
}
# Fail within 5 min if cvmfs hangs; the real source below is then fast, because the files are cached
timeout 300 bash -c "source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags" > /dev/null
setup_key4hep_environment

timeout 300 xrdcp -fs ${input_file} gen.hepmc
timeout 300 xrdcp -rfs ${project_dir}/${detector} .

(source ${detector}/run.sh)

# mkdir -p on the absolute path fails in the group folder: create only the missing folders, from the deepest existing one
output_dir=$(dirname "${output_file}")
if [ ! -d "${output_dir}" ]; then
  existing_dir=${output_dir}
  while [ ! -d "${existing_dir}" ]; do
    existing_dir=$(dirname "${existing_dir}")
  done
  (cd "${existing_dir}" && mkdir -p "${output_dir#${existing_dir}/}")
fi
timeout 300 xrdcp rec.edm4hep.root "${output_file}"

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
