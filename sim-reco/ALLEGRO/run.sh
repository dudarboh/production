#!/usr/bin/env bash
set -e

cd ALLEGRO/ALLEGRO_o1_v03
timeout 300 xrdcp -rfs /eos/project/f/fccsw-web/www/filesForSimDigiReco/ALLEGRO/ALLEGRO_o1_v03/* .

ddsim \
  --steeringFile "SteeringFile_ALLEGRO_o1_v03.py" \
  --compactFile "${K4GEO}/FCCee/ALLEGRO/compact/ALLEGRO_o1_v03/ALLEGRO_o1_v03.xml" \
  --inputFiles "../../gen.hepmc" \
  --outputFile "../../sim.edm4hep.root" \
  --numberOfEvents -1

k4run run_digi_reco.py \
  --IOSvc.Input "../../sim.edm4hep.root" \
  --IOSvc.Output "../../rec.edm4hep.root" \
  --num-events -1
