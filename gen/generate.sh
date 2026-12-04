#!/usr/bin/env bash
# Usage: generate.sh <job_id> <pythia card> <split> <production>
# Writes files_per_job files <productions>/<production>/gen/<card name>/<split>/<job_id>.<file>.hepmc of events_per_file events each.
set -e

t1=$(date +%s)

productions_dir=/eos/experiment/drdcalo/wg1/bdudar/productions
files_per_job=20
events_per_file=100
job_id=$1
pythia_card=$2
output_dir=${productions_dir}/$4/gen/$(basename ${pythia_card} .cmd)/$3
echo "${pythia_card} -> ${output_dir}, job ${job_id}"

# Wrapper function avoids passing CLI arguments to the source command
setup_key4hep_environment() {
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh
}
setup_key4hep_environment

cp ${pythia_card} card.cmd

for file in $(seq 0 $((files_per_job - 1))); do
  output_file="${output_dir}/${job_id}.${file}.hepmc"
  if [ -f "${output_file}" ]; then
    echo "Skipping ${output_file}: already exists (likely a rerun after eviction)."
    continue
  fi
  seed=$((1 + (0x$(openssl rand -hex 4) % 900000000))) # generate random seeds on a fly
  sed -i "s/^Random:seed.*/Random:seed = ${seed}/" "card.cmd"
  k4run pythia.py \
    --Pythia8.PythiaInterface.pythiacard "card.cmd" \
    --Dumper.Filename "gen.hepmc" \
    --num-events ${events_per_file}
  xrdcp -f gen.hepmc "${output_file}"
done

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
