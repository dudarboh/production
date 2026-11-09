#!/usr/bin/env bash
set -e

t1=$(date +%s)

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 <input_file> <output_file>"
  exit 1
fi

input_file=$1
output_file=$2

project_dir="/eos/home-b/bdudar/projects/mlpf-prod-2026/sim-reco/CLD"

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
# Fail within 5 min if cvmfs hangs; the real source below is then fast, because the files are cached
timeout 300 bash -c "source /cvmfs/sw-nightlies.hsf.org/key4hep/setup.sh --latest-tags" > /dev/null
setup_key4hep_environment

timeout 300 xrdcp -fs ${input_file} gen.hepmc
timeout 300 xrdcp -rfs ${project_dir}/CLDConfig .

ddsim \
  --steeringFile "CLDConfig/cld_steer.py" \
  --compactFile "${K4GEO}/FCCee/CLD/compact/CLD_o2_v09/CLD_o2_v09.xml" \
  --inputFiles "gen.hepmc" \
  --outputFile "sim.edm4hep.root" \
  --numberOfEvents -1

cd ./CLDConfig
k4run CLDReconstruction.py \
  --compactFile "${K4GEO}/FCCee/CLD/compact/CLD_o2_v09/CLD_o2_v09.xml" \
  --inputFiles "../sim.edm4hep.root" \
  --outputBasename "../rec" \
  --num-events -1
cd ..

timeout 300 xrdcp rec_REC.edm4hep.root "${output_file}"

t2=$(date +%s)
echo "Runtime: $((t2 - t1)) seconds"
