#!/usr/bin/env bash
set -e

timeout 300 wget --no-clobber https://fccsw.web.cern.ch/fccsw/filesForSimDigiReco/IDEA/DataAlgFORGEANT.root

cd IDEA/IDEA_o2_v01
ddsim \
  --steeringFile "SteeringFile_IDEA_o2_v01.py" \
  --compactFile "${K4GEO}/FCCee/IDEA/compact/IDEA_o2_v01/IDEA_o2_v01.xml" \
  --inputFiles "../../gen.hepmc" \
  --outputFile "../../sim.edm4hep.root" \
  --numberOfEvents -1

k4run run_digi_reco.py \
  --IOSvc.Input "../../sim.edm4hep.root" \
  --IOSvc.Output "../../rec.edm4hep.root" \
  --num-events -1
