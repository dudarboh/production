#!/usr/bin/env bash
# Usage: preprocess.sh <production>/rec/<physics>/<split>/<detector> <chunk> <chunks>
# Preprocesses the n-th file of the folder with n % <chunks> == <chunk>, into <production>/preprocessed/<physics>/<split>/<detector>.
set -e

t1=$(date +%s)

input_dir=${1%/}
chunk=$2
chunks=$3
detector=$(basename ${input_dir})
output_dir=${input_dir/\/rec\//\/preprocessed\/}
echo "${input_dir} -> ${output_dir}, chunk ${chunk} of ${chunks}"

mkdir inputs outputs
input_files=$(ls ${input_dir}/*.edm4hep.root | awk "NR % ${chunks} == ${chunk}")
for input_file in ${input_files}; do
  if [ -f "${output_dir}/$(basename ${input_file} .edm4hep.root).parquet" ]; then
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
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh
}
# Fail within 5 min if cvmfs hangs; the real source below is then fast, because the files are cached
timeout 300 bash -c "source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh" > /dev/null
setup_key4hep_environment

# the job gets only its detector config (EOS cannot transfer folders)
mkdir -p detectors && mv ${detector}.py detectors/
python3 preprocess.py \
        --detector ${detector} \
        --input-files inputs/* \
        --output-dir outputs

# mkdir -p on the absolute path fails in the group folder: create only the missing folders, from the deepest existing one
if [ ! -d "${output_dir}" ]; then
  existing_dir=${output_dir}
  while [ ! -d "${existing_dir}" ]; do
    existing_dir=$(dirname "${existing_dir}")
  done
  # another job may create the same folder at the same time
  (cd "${existing_dir}" && mkdir -p "${output_dir#${existing_dir}/}") || [ -d "${output_dir}" ]
fi
for output_file in outputs/*; do
  timeout 300 xrdcp ${output_file} "${output_dir}/"
done

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
