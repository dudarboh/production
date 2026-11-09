#!/usr/bin/env bash
set -e

t1=$(date +%s)

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 <input_file> <output_file>"
  exit 1
fi

input_file=$1
output_file=$2

project_dir="/eos/home-b/bdudar/projects/mlpf-prod-2026/sim-reco/ALLEGRO"

if [ -f "$output_file" ]; then
  echo "Output file already exists, skipping (likely a rerun after eviction)."
  exit 0
fi

echo "input_file ${input_file}"
echo "output_file ${output_file}"

# Wrapper function avoids passing CLI arguments to the source command
setup_key4hep_environment() {
  source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags
}
setup_key4hep_environment

xrdcp -fs ${input_file} gen.hepmc
xrdcp -rfs ${project_dir}/FCC-config/FCCee/FullSim/ALLEGRO .

cd ./ALLEGRO/ALLEGRO_o1_v03
xrdcp -rfs /eos/project/f/fccsw-web/www/filesForSimDigiReco/ALLEGRO/ALLEGRO_o1_v03/* .
ddsim \
  --steeringFile "SteeringFile_ALLEGRO_o1_v03.py" \
  --compactFile "${K4GEO}/FCCee/ALLEGRO/compact/ALLEGRO_o1_v03/ALLEGRO_o1_v03.xml" \
  --inputFiles "../../gen.hepmc" \
  --outputFile "../../sim.edm4hep.root" \
  --numberOfEvents 10

k4run run_digi_reco.py \
  --IOSvc.Input "../../sim.edm4hep.root" \
  --IOSvc.Output "../../rec.edm4hep.root" \
  --num-events 10
cd ..

xrdcp rec_REC.edm4hep.root "${output_file}"

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
