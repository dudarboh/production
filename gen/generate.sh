#!/usr/bin/env bash
set -e

t1=$(date +%s)

if [[ $# -ne 5 ]]; then
  echo "Usage: $0 <job_id> <n_files> <n_events> <pythia_card> <output_path>"
  echo "Writes <n_files> files <output_path>/<job_id>.<file>.hepmc of <n_events> events each."
  exit 1
fi

job_id=$1
n_files=$2
n_events=$3
pythia_card=$4
output_path=$5

project_dir="/eos/home-b/bdudar/projects/mlpf-prod-2026/gen"

echo "job_id ${job_id}"
echo "n_files ${n_files}"
echo "n_events ${n_events}"
echo "pythia_card ${pythia_card}"
echo "output_path ${output_path}"

# Wrapper function avoids passing CLI arguments to the source command
setup_key4hep_environment() {
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags
}
setup_key4hep_environment

xrdcp -fs ${pythia_card} ./card.cmd
xrdcp -fs ${project_dir}/pythia.py .

for file in $(seq 0 $((n_files - 1))); do
  output_file="${output_path}/${job_id}.${file}.hepmc"
  if [ -f "${output_file}" ]; then
    echo "Skipping ${output_file}: already exists (likely a rerun after eviction)."
    continue
  fi
  seed=$((1 + (0x$(openssl rand -hex 4) % 900000000))) # generate random seeds on a fly
  sed -i "s/^Random:seed.*/Random:seed = ${seed}/" "card.cmd"
  k4run pythia.py \
    --Pythia8.PythiaInterface.pythiacard "card.cmd" \
    --Dumper.Filename "gen.hepmc" \
    --num-events ${n_events}
  xrdcp -f gen.hepmc "${output_file}"
done

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
