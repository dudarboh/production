#!/usr/bin/env bash
set -e

cp -r "${K4GEO}/FCCee/CLD/compact/CLD_o2_v08" .
sed -i 's/name="SolenoidField" value="2\*tesla"/name="SolenoidField" value="1*tesla"/' CLD_o2_v08/CLD_o2_v08.xml
grep -q 'name="SolenoidField" value="1\*tesla"' CLD_o2_v08/CLD_o2_v08.xml

ddsim \
  --steeringFile "CLD_o2_v08_1T/CLDConfig/cld_steer.py" \
  --compactFile "CLD_o2_v08/CLD_o2_v08.xml" \
  --inputFiles "gen.hepmc" \
  --outputFile "sim.edm4hep.root" \
  --numberOfEvents -1

cd CLD_o2_v08_1T/CLDConfig
k4run CLDReconstruction.py \
  --compactFile "../../CLD_o2_v08/CLD_o2_v08.xml" \
  --inputFiles "../../sim.edm4hep.root" \
  --outputBasename "../../rec" \
  --num-events -1
cd ../..

mv rec_REC.edm4hep.root rec.edm4hep.root
