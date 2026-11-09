#!/usr/bin/env bash
set -e

t1=$(date +%s)

if [[ $# -ne 4 ]]; then
  echo "Usage: $0 <job_id> <n_events> <pythia_card> <output_path>"
  exit 1
fi

job_id=$1
n_events=$2
pythia_card=$3
output_path=$4

project_dir="/eos/home-b/bdudar/projects/mlpf-prod-2026/gen"
output_file="${output_path}/${job_id}.hepmc"

if [ -f "$output_file" ]; then
  echo "Output file already exists, skipping (likely a rerun after eviction)."
  exit 0
fi

echo "job_id ${job_id}"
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

seed=$((1 + (0x$(openssl rand -hex 4) % 900000000))) # generate random seeds on a fly
sed -i "s/^Random:seed.*/Random:seed = ${seed}/" "card.cmd"

k4run pythia.py \
  --Pythia8.PythiaInterface.pythiacard "card.cmd" \
  --Dumper.Filename "gen.hepmc" \
  --num-events ${n_events}

xrdcp gen.hepmc "${output_file}"

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
