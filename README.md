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

| Step | Submit | Cost per 1M events | Jobs per 1M events |
|---|---|---|---|
| generation | `cd gen; condor_submit generate.sub` | ~50 CPU-h | 500 of ~6 min (20 files per job) |
| sim-reco | `cd sim-reco; condor_submit sim-reco.sub` | ~2500 CPU-h | 10000 of 10-17 min (1 file per job) |
| preprocessing | `cd preprocess; condor_submit preprocess.sub` | 70-90 CPU-h | 500 of 5-10 min (~2000 events per job: `chunks` = events / 2000) |

Job sizes: at least 5 min per job, at most ~5k jobs per submission, otherwise shorter is better.

Locally, in the key4hep nightly: `cd preprocess; python3 preprocess.py --detector CLD_o2_v09_2T --input-files <files>
--output-dir <dir>`, 2-3 min per file of 100 events.

Output layout, in `/eos/experiment/drdcalo/wg1/bdudar/productions/<production>/`: `gen/<physics>/<split>/` and
`{rec,preprocessed}/<physics>/<split>/<detector>/`, files `<job>.<process>.<ext>`. A production is a set of samples made
for one purpose; `<physics>` is the card or gun name.

| Production | Purpose | Content |
|---|---|---|
| `bfield_scan` | 2T vs 3T study | Zuds jer 40-365 GeV, train, `CLD_o2_v08_{1,2,3,4}T` (preprocessed 2T, 3T); `gun_in_cone_dolo` train, `CLD_o2_v08_{2,3}T` |
| `multi_detector` | the same events in CLD, ILD, ALLEGRO, IDEA, ALFA | `CLD_o2_v09_2T` so far: train tt 365 and `gun_in_cone_dolo` (gen linked from `bfield_scan`); test 15 samples |

## Format

One parquet file per input file, one row per event, one list column per record. Field names follow
[ColliderML](https://huggingface.co/datasets/OpenDataDetector/ColliderML-Release-1) where the content is the same.

| Record | Fields |
|---|---|
| `event_id` | string, the same generated event has the same id in every file and detector (see below) |
| `calo_hits` | `x`, `y`, `z` [mm], `total_energy` [GeV], `time` [ns], `cell_id`, `detector` (ECAL 0, HCAL 1, MUON 2, OTHER 3), `readout` (TOTAL 0, SCINT 1, CHER 2), `particle_id`, `pandora_id` |
| `tracks` | perigee at the IP `d0`, `z0` [mm], `phi`, `theta`, `qop` [e/GeV] (EDM4hep convention); `sigma_p{x,y,z}_ip`; state at the calorimeter `{x,y,z}_calo`, `p{x,y,z}_calo`, `sigma_p{x,y,z}_calo`; `chi2_ndf`, `majority_particle_id`, `pandora_id` |
| `tracker_hits` | `x`, `y`, `z`, `total_energy`, `time`, `cell_id`, `detector` (VERTEX 0, INNER 1, OUTER 2), `track_id`, `particle_id`; only if the detector config lists them |
| `target` | the reconstruction targets: MC particles linked to a hit or track. `particle_id`, `pdg_id`, `charge`, `px`, `py`, `pz`, `energy` [GeV], `mc_index` (row in EDM4hep MCParticles), `parent_id`, `vx`, `vy`, `vz` [mm], `generator_status` |
| `generator` | all stable generator particles (status 1, incl. neutrinos): the same fields, with `tracked_by_geant4` instead of `generator_status` |
| `pandora` | Pandora particles: `particle_id`, `pdg_id`, `charge`, `px`, `py`, `pz`, `energy`; only if the file has them |

Links are rows of another record in the same event, -1 = none: `particle_id` on hits and `majority_particle_id` on
tracks point to `target`, `<record>_id` to that record, `track_id` to `tracks`, `parent_id` to the same record. A hit
or track links to the MC particle of its highest-weight link (for a calorimeter hit, the sim-hit contribution with the
most energy). The `particle_id` of a particle is its row.

`generator` and `target` are kept apart because they answer different questions. `generator` is what was produced:
its energies sum to the collision energy, use it for evaluation. `target` is what reaches the detector: particles
created in the detector (e.g. bremsstrahlung photons, conversion electrons) are targets next to their parents, whose
momentum Geant4 does not update, so target energies double count and do not sum to the collision energy; use it for
training. `tracked_by_geant4` is false for generator particles that were never simulated, because Geant4 decayed their
parent itself (DD4hep issue 1431).

`event_id`: md5 of the float64 array [PDG, generator status, px, py, pz, vx, vy, vz] of all MC particles with generator
status != 0, in file order, written as a UUID (`str(uuid.UUID(bytes=digest))`). Events with any difference in the
generator record get different ids, without any bookkeeping across jobs.

One record as a flat table, one row per object:
`pl.read_parquet(path, columns=["event_id", "calo_hits"]).explode("calo_hits").unnest("calo_hits")` (polars).

Reconstruction output (`mlpf/pipeline/3_reconstruct.py`) and submissions: the same layout, with `calo_hits` without
`cell_id` and `readout`, plus the record `ml` (`particle_id`, `pdg_id`, `charge`, `px`, `py`, `pz`, `energy`) and
`ml_id` on every calorimeter hit and track.

<sub>Old `/eos/experiment/drdcalo/wg1/bdudar/samples/...` paths are symlinks to the productions; `samples/preprocessed/`
holds the files of the old format; the `_batch1` samples (tracking study) are not moved yet. Fixed paths: the key4hep nightly in `*/*.sh`, the productions folder in `gen/generate.sh`, the input files and
`+AccountingGroup` in `*/*.sub`. Costs: CLD, 100 events per file (the `bfield_scan` Zuds files: 500); tt is the slowest sample to preprocess.</sub>
