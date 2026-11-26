#!/usr/bin/env bash
set -e

t1=$(date +%s)

if [[ $# -lt 5 ]]; then
  echo "Usage: $0 <detector> <input_dir> <output_parent_dir> <chunk> <chunks> [preprocess.py options, e.g. --particles pandora --tracker-hits]"
  echo "Processes the n-th file of <input_dir> with n % <chunks> == <chunk>, into <output_parent_dir>/<input_dir name>."
  exit 1
fi

detector=$1
input_dir=${2%/}
output_dir=$3/$(basename ${input_dir})
chunk=$4
chunks=$5

project_dir="/eos/home-b/bdudar/projects/mlpf-prod-2026/preprocess"

echo "detector ${detector}"
echo "input_dir ${input_dir}"
echo "output_dir ${output_dir}"
echo "chunk ${chunk} of ${chunks}"

mkdir inputs outputs
input_files=$(ls ${input_dir}/*.edm4hep.root | awk "NR % ${chunks} == ${chunk}")
for input_file in ${input_files}; do
  if [ -f "${output_dir}/$(basename ${input_file} .root).parquet" ]; then
    echo "Skipping ${input_file}: output already exists (likely a rerun after eviction)."
    continue
  fi
  timeout 300 xrdcp -fs ${input_file} inputs/
done
if [ -z "$(ls inputs)" ]; then
  echo "Nothing to do."
  exit 0
fi

# Wrapper function avoids passing CLI arguments to the source command
setup_key4hep_environment() {
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags
}
# Fail within 5 min if cvmfs hangs; the real source below is then fast, because the files are cached
timeout 300 bash -c "source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags" > /dev/null
setup_key4hep_environment

timeout 300 xrdcp -fs ${project_dir}/preprocess.py .
timeout 300 xrdcp -fs ${project_dir}/config_${detector}.py .

python3 preprocess.py \
        --detector ${detector} \
        --input-files inputs/* \
        --output-dir outputs \
        "${@:6}"

# mkdir -p on the absolute path fails in the group folder: create only the missing folders, from the deepest existing one
if [ ! -d "${output_dir}" ]; then
  existing_dir=${output_dir}
  while [ ! -d "${existing_dir}" ]; do
    existing_dir=$(dirname "${existing_dir}")
  done
  (cd "${existing_dir}" && mkdir -p "${output_dir#${existing_dir}/}")
fi
for output_file in outputs/*; do
  timeout 300 xrdcp ${output_file} "${output_dir}/"
done

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
