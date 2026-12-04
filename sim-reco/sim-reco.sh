#!/usr/bin/env bash
# Usage: sim-reco.sh <detector> <production>/gen/<physics>/<split>/<name>.hepmc
# Writes <production>/rec/<physics>/<split>/<detector>/<name>.edm4hep.root.
set -e

t1=$(date +%s)

detector=$1
input_file=$2
input_dir=$(dirname ${input_file})
output_file=${input_dir/\/gen\//\/rec\/}/${detector}/$(basename ${input_file} .hepmc).edm4hep.root
echo "${input_file} -> ${output_file}"

if [ -f "$output_file" ]; then
  echo "Output file already exists, skipping (likely a rerun after eviction)."
  exit 0
fi

# Wrapper function avoids passing CLI arguments to the source command
setup_key4hep_environment() {
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh
}
# Fail within 5 min if cvmfs hangs; the real source below is then fast, because the files are cached
timeout 300 bash -c "source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh" > /dev/null
setup_key4hep_environment

timeout 300 xrdcp -fs ${input_file} gen.hepmc

(source ${detector}/run.sh)

# mkdir -p on the absolute path fails in the group folder: create only the missing folders, from the deepest existing one
output_dir=$(dirname "${output_file}")
if [ ! -d "${output_dir}" ]; then
  existing_dir=${output_dir}
  while [ ! -d "${existing_dir}" ]; do
    existing_dir=$(dirname "${existing_dir}")
  done
  # another job may create the same folder at the same time
  (cd "${existing_dir}" && mkdir -p "${output_dir#${existing_dir}/}") || [ -d "${output_dir}" ]
fi
timeout 300 xrdcp rec.edm4hep.root "${output_file}"

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
