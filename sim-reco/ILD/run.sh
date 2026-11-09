#!/usr/bin/env bash
set -e

cd ILD/ILDConfig
ddsim \
  --steeringFile "ddsim_steer.py" \
  --compactFile "${K4GEO}/FCCee/ILD_FCCee/compact/ILD_FCCee_v01/ILD_FCCee_v01.xml" \
  --inputFiles "../../gen.hepmc" \
  --outputFile "../../sim.edm4hep.root" \
  --numberOfEvents -1

k4run ILDReconstruction.py \
  --detectorModel "ILD_FCCee_v01" \
  --trackMerge \
  --inputFiles "../../sim.edm4hep.root" \
  --outputFileBase "../../rec" \
  --num-events -1
cd ../..

mv rec_REC.edm4hep.root rec.edm4hep.root
