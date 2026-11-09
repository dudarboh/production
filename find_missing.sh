gen=/eos/experiment/drdcalo/wg1/mlpf-prod-2026/gen/train
for f in $gen/*/*.hepmc; do
  out=${f/\/gen\//\/sim-reco\/CLD\/}
  [[ -s ${out%.hepmc}.edm4hep.root ]] || echo $f
done >missing_train.txt
