# Production

Events for MLPF: generation -> simulation and reconstruction (key4hep) -> preprocessing to parquet.

```
gen/          generate.sh, generate.sub, pythia_cards/, particle guns
sim-reco/     sim-reco.sh, sim-reco.sub, <detector>/run.sh
preprocess/   preprocess.py, preprocess.sh, preprocess.sub, detectors/<detector>.py
convert/      parquet files of the old format -> this one
```

Each step is an HTCondor job; the `queue` table at the end of its `.sub` lists the jobs, edit it to choose what runs.
Submit from the step's folder, with `module load lxbatch/eossubmit`:

| Step | Submit | Cost per 100k events |
|---|---|---|
| generation | `cd gen; condor_submit generate.sub` | ~5 CPU-h, 10 jobs of ~30 min |
| sim-reco | `cd sim-reco; condor_submit sim-reco.sub` | ~250 CPU-h, 1000 jobs of 10-17 min |
| preprocessing | `cd preprocess; condor_submit preprocess.sub` | 3-9 CPU-h, 20 jobs of 10-30 min per 1000 files |

Locally, in the key4hep nightly: `cd preprocess; python3 preprocess.py --detector CLD_o2_v09_2T --input-files <files>
--output-dir <dir>`, 2-3 min per file of 100 events.

Output layout, in `/eos/experiment/drdcalo/wg1/bdudar/samples`: `gen/<physics>/<split>/` and
`{rec,preprocessed}/<physics>/<split>/<detector>/`, files `<job>.<process>.<ext>`. `<physics>` is the card or gun name,
with a suffix (`_batch1`) for a separate production of the same card.
`preprocessed` files: one row per event with the records `hits`, `tracks`, `tracker_hits` (if the detector config
lists them), `pandora` (if the file has it) and `truth`: the MC particles linked to a hit or track and all stable
generator particles. `<record>_id` on a hit or track is the row of that record in the event, -1 = none.

<sub>Fixed paths: the key4hep nightly in `*/*.sh`, the samples folder in `gen/generate.sh`, the input files and
`+AccountingGroup` in `*/*.sub`. Costs: CLD, 100 events per file; tt is the slowest sample to preprocess.</sub>
