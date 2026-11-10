import argparse
import importlib

import edm4hep
import numpy as np
import podio.root_io
import pyarrow as pa
import pyarrow.parquet as pq

SUBDET_CODES = {"ECAL": 0, "HCAL": 1, "MUON": 2, "OTHER": 3}
READOUT_CODES = {"TOTAL": 0, "SCINT": 1, "CHER": 2}
GEV_PER_TESLA_MM = 2.99792458e-4

f32, i32 = pa.float32(), pa.int32()
SCHEMA = pa.schema({
    "event_id": pa.int64(),
    "hits": pa.list_(pa.struct({
                                "id": i32, 
                                "x": f32, 
                                "y": f32, 
                                "z": f32, 
                                "E": f32, 
                                "t": f32,
                                "cell_id": pa.uint64(),
                                "subdet": pa.int8(),
                                "readout": pa.int8(),
                                "truth_id": i32}
                                )),
    "tracks": pa.list_(pa.struct({
                                "id": i32,
                                "x_ip": f32,
                                "y_ip": f32,
                                "z_ip": f32,
                                "px_ip": f32,
                                "py_ip": f32,
                                "pz_ip": f32,
                                "sigma_px_ip": f32,
                                "sigma_py_ip": f32,
                                "sigma_pz_ip": f32,
                                "x_calo": f32,
                                "y_calo": f32,
                                "z_calo": f32,
                                "px_calo": f32,
                                "py_calo": f32,
                                "pz_calo": f32,
                                "sigma_px_calo": f32,
                                "sigma_py_calo": f32,
                                "sigma_pz_calo": f32,
                                "charge": pa.int8(),
                                "chi2_ndf": f32,
                                "truth_id": i32})),
    "truth_particles": pa.list_(pa.struct({
                                "id": i32,
                                "mc_index": i32,
                                "pid": i32,
                                "px": f32,
                                "py": f32,
                                "pz": f32,
                                "E": f32,
                                "vx": f32,
                                "vy": f32,
                                "vz": f32,
                                "generator_status": i32})),
})
PANDORA_SCHEMA = pa.schema({
    "event_id": pa.int64(),
    "hits": pa.list_(pa.struct({"pfo_id": i32})),
    "tracks": pa.list_(pa.struct({"pfo_id": i32})),
    "pfos": pa.list_(pa.struct({
                                "id": i32,
                                "pid": i32,
                                "px": f32,
                                "py": f32,
                                "pz": f32,
                                "E": f32})),
})


def pandora_row(event, config, event_id, hit_id_by_key, track_id_by_key):
    hit_pfo_ids, track_pfo_ids, pfos = [-1] * len(hit_id_by_key), [-1] * len(track_id_by_key), []
    for pfo in event.get(config.PFO_COLLECTION):
        momentum = pfo.getMomentum()
        for cluster in pfo.getClusters():
            for hit in cluster.getHits():
                key = (hit.getObjectID().collectionID, hit.getObjectID().index)
                if key in hit_id_by_key:
                    hit_pfo_ids[hit_id_by_key[key]] = len(pfos)
        for track in pfo.getTracks():
            key = (track.getObjectID().collectionID, track.getObjectID().index)
            if key in track_id_by_key:
                track_pfo_ids[track_id_by_key[key]] = len(pfos)
        pfos.append({
            "id": len(pfos),
            "pid": pfo.getPDG(),
            "px": momentum.x,
            "py": momentum.y,
            "pz": momentum.z,
            "E": pfo.getEnergy(),
        })
    return {
        "event_id": event_id,
        "hits": [{"pfo_id": pfo_id} for pfo_id in hit_pfo_ids],
        "tracks": [{"pfo_id": pfo_id} for pfo_id in track_pfo_ids],
        "pfos": pfos,
    }


def main(detector, input_file, output_file, pandora_output_file=None):
    config = importlib.import_module(f"config_{detector}")
    events = podio.root_io.Reader(input_file).get("events")
    rows, pandora_rows = [], []
    for event_id, event in enumerate(events):
        truth_id_by_key = {}
        for link_collection in config.LINK_COLLECTIONS:
            for link in sorted(event.get(link_collection), key=lambda link: link.getWeight()):
                from_id = link.getFrom().getObjectID()
                target = link.getTo()
                if hasattr(target, "getContributions"):
                    target = max(target.getContributions(), key=lambda contribution: contribution.getEnergy())
                mc_particle = target.getParticle() if hasattr(target, "getParticle") else target
                truth_id_by_key[(from_id.collectionID, from_id.index)] = mc_particle.getObjectID().index

        hits, hit_id_by_key = [], {}
        for collection_name, (subdet, readout) in config.HIT_COLLECTIONS.items():
            collection = event.get(collection_name)
            for index, hit in enumerate(collection):
                energy = hit.getEnergy() if hasattr(hit, "getEnergy") else hit.getEDep()
                if energy <= 0:
                    continue
                position = hit.getPosition()
                hit_id_by_key[(collection.getID(), index)] = len(hits)
                hits.append({
                    "id": len(hits),
                    "x": position.x,
                    "y": position.y,
                    "z": position.z,
                    "E": energy,
                    "t": hit.getTime(),
                    "cell_id": hit.getCellID(),
                    "subdet": SUBDET_CODES[subdet],
                    "readout": READOUT_CODES[readout],
                    "truth_id": truth_id_by_key.get((collection.getID(), index), -1),
                })

        tracks, track_id_by_key = [], {}
        track_collection = event.get(config.TRACK_COLLECTION)
        for index, track in enumerate(track_collection):
            states = {state.location: state for state in track.getTrackStates()}
            ip = states.get(edm4hep.TrackState.AtIP)
            calo = states.get(edm4hep.TrackState.AtCalorimeter, states.get(edm4hep.TrackState.AtLastHit))
            if ip is None or calo.omega == 0:
                continue
            params = [edm4hep.TrackParams.phi, edm4hep.TrackParams.omega, edm4hep.TrackParams.tanLambda]

            pt_ip = GEV_PER_TESLA_MM * config.BZ_TESLA / abs(ip.omega)
            px_ip, py_ip, pz_ip = pt_ip * np.cos(ip.phi), pt_ip * np.sin(ip.phi), pt_ip * ip.tanLambda
            covariance_ip = np.array([[ip.covMatrix.getValue(a, b) for b in params] for a in params])
            jacobian_ip = np.array([[-py_ip, -px_ip / ip.omega, 0], [px_ip, -py_ip / ip.omega, 0], [0, -pz_ip / ip.omega, pt_ip]])
            sigma_ip = np.sqrt(np.diag(jacobian_ip @ covariance_ip @ jacobian_ip.T))

            pt_calo = GEV_PER_TESLA_MM * config.BZ_TESLA / abs(calo.omega)
            px_calo, py_calo, pz_calo = pt_calo * np.cos(calo.phi), pt_calo * np.sin(calo.phi), pt_calo * calo.tanLambda
            covariance_calo = np.array([[calo.covMatrix.getValue(a, b) for b in params] for a in params])
            jacobian_calo = np.array([[-py_calo, -px_calo / calo.omega, 0], [px_calo, -py_calo / calo.omega, 0], [0, -pz_calo / calo.omega, pt_calo]])
            sigma_calo = np.sqrt(np.diag(jacobian_calo @ covariance_calo @ jacobian_calo.T))

            track_id_by_key[(track_collection.getID(), index)] = len(tracks)
            tracks.append({
                "id": len(tracks),
                "x_ip": ip.referencePoint.x - ip.D0 * np.sin(ip.phi),
                "y_ip": ip.referencePoint.y + ip.D0 * np.cos(ip.phi),
                "z_ip": ip.referencePoint.z + ip.Z0,
                "px_ip": px_ip,
                "py_ip": py_ip,
                "pz_ip": pz_ip,
                "sigma_px_ip": sigma_ip[0],
                "sigma_py_ip": sigma_ip[1],
                "sigma_pz_ip": sigma_ip[2],
                "x_calo": calo.referencePoint.x,
                "y_calo": calo.referencePoint.y,
                "z_calo": calo.referencePoint.z,
                "px_calo": px_calo,
                "py_calo": py_calo,
                "pz_calo": pz_calo,
                "sigma_px_calo": sigma_calo[0],
                "sigma_py_calo": sigma_calo[1],
                "sigma_pz_calo": sigma_calo[2],
                "charge": int(np.sign(ip.omega)),
                "chi2_ndf": track.getChi2() / max(track.getNdf(), 1),
                "truth_id": truth_id_by_key.get((track_collection.getID(), index), -1),
            })

        mc_indices = sorted({obj["truth_id"] for obj in hits + tracks} - {-1})
        truth_id_by_mc_index = {mc_index: truth_id for truth_id, mc_index in enumerate(mc_indices)}
        for obj in hits + tracks:
            obj["truth_id"] = truth_id_by_mc_index.get(obj["truth_id"], -1)

        truth_particles = []
        mc_particles = event.get(config.MC_COLLECTION)
        for truth_id, mc_index in enumerate(mc_indices):
            mc = mc_particles[mc_index]
            momentum, vertex = mc.getMomentum(), mc.getVertex()
            truth_particles.append({
                "id": truth_id,
                "mc_index": mc_index,
                "pid": mc.getPDG(),
                "px": momentum.x,
                "py": momentum.y,
                "pz": momentum.z,
                "E": mc.getEnergy(),
                "vx": vertex.x,
                "vy": vertex.y,
                "vz": vertex.z,
                "generator_status": mc.getGeneratorStatus(),
            })

        rows.append({"event_id": event_id, "hits": hits, "tracks": tracks, "truth_particles": truth_particles})
        if pandora_output_file:
            pandora_rows.append(pandora_row(event, config, event_id, hit_id_by_key, track_id_by_key))

    schema = SCHEMA.with_metadata({"detector": detector, "bz_tesla": str(config.BZ_TESLA)})
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), output_file, compression="zstd", compression_level=19)
    if pandora_output_file:
        pandora_table = pa.Table.from_pylist(pandora_rows, schema=PANDORA_SCHEMA.with_metadata(schema.metadata))
        pq.write_table(pandora_table, pandora_output_file, compression="zstd", compression_level=19)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Convert a reconstructed EDM4hep file to the MLPF Parquet format.")
    parser.add_argument("--detector", required=True, help="loads config_<detector>.py, e.g. CLD")
    parser.add_argument("--input-file", required=True, help="EDM4hep ROOT file")
    parser.add_argument("--output-file", required=True, help="Parquet file to write")
    parser.add_argument("--pandora-output-file", help="Parquet file for the Pandora PFOs, with pfo_id per hit and track")
    args = parser.parse_args()
    main(args.detector, args.input_file, args.output_file, args.pandora_output_file)
