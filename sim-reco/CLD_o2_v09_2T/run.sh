#!/usr/bin/env bash
set -e

ddsim \
  --steeringFile "CLD_o2_v09_2T/CLDConfig/cld_steer.py" \
  --compactFile "${K4GEO}/FCCee/CLD/compact/CLD_o2_v09/CLD_o2_v09.xml" \
  --inputFiles "gen.hepmc" \
  --outputFile "sim.edm4hep.root" \
  --numberOfEvents -1

cd CLD_o2_v09_2T/CLDConfig
k4run CLDReconstruction.py \
  --compactFile "${K4GEO}/FCCee/CLD/compact/CLD_o2_v09/CLD_o2_v09.xml" \
  --inputFiles "../../sim.edm4hep.root" \
  --outputBasename "../../rec" \
  --num-events -1
cd ../..

mv rec_REC.edm4hep.root rec.edm4hep.root
