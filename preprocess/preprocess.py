import argparse
import importlib
import json

import edm4hep
import numpy as np
import podio.root_io
import pyarrow as pa
import pyarrow.parquet as pq

SUBDET_CODES = {"ECAL": 0, "HCAL": 1, "MUON": 2, "OTHER": 3}
TRACKER_SUBDET_CODES = {"VERTEX": 0, "INNER": 1, "OUTER": 2}
READOUT_CODES = {"TOTAL": 0, "SCINT": 1, "CHER": 2}
GEV_PER_TESLA_MM = 2.99792458e-4

f32, i32, i8 = pa.float32(), pa.int32(), pa.int8()
CALO_HIT_FIELDS = {
    "id": i32,
    "x": f32,
    "y": f32,
    "z": f32,
    "E": f32,
    "t": f32,
    "cell_id": pa.uint64(),
    "subdet": i8,
    "readout": i8,
}
TRACKER_HIT_FIELDS = {
    "id": i32,
    "x": f32,
    "y": f32,
    "z": f32,
    "E": f32,
    "t": f32,
    "cell_id": pa.uint64(),
    "subdet": i8,
}
TRACK_FIELDS = {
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
    "charge": i8,
    "chi2_ndf": f32,
}
PARTICLE_FIELDS = {
    "id": i32,
    "pid": i32,
    "charge": i8,
    "px": f32,
    "py": f32,
    "pz": f32,
    "E": f32,
}
TRUTH_FIELDS = {
    **PARTICLE_FIELDS,
    "mc_index": i32,
    "vx": f32,
    "vy": f32,
    "vz": f32,
    "generator_status": i32,
}


def object_key(obj):
    object_id = obj.getObjectID()
    return (object_id.collectionID, object_id.index)


def mc_index_by_key(event, link_collections):
    """Object key -> index in MCParticles of its highest-weight MC particle; sim hits resolve to their particle."""
    mc_index = {}
    for link_collection in link_collections:
        for link in sorted(event.get(link_collection), key=lambda link: link.getWeight()):
            target = link.getTo()
            if hasattr(target, "getContributions"):
                target = max(target.getContributions(), key=lambda contribution: contribution.getEnergy())
            mc_particle = target.getParticle() if hasattr(target, "getParticle") else target
            mc_index[object_key(link.getFrom())] = mc_particle.getObjectID().index
    return mc_index


def read_calo_hits(event, hit_collections):
    hits, keys = [], []
    for collection_name, (subdet, readout) in hit_collections.items():
        for hit in event.get(collection_name):
            energy = hit.getEnergy() if hasattr(hit, "getEnergy") else hit.getEDep()
            if energy <= 0:
                continue
            position = hit.getPosition()
            keys.append(object_key(hit))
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
            })
    return hits, keys


def read_tracker_hits(event, tracker_hit_collections):
    hits, keys = [], []
    for collection_name, (subdet, _) in tracker_hit_collections.items():
        for hit in event.get(collection_name):
            position = hit.getPosition()
            keys.append(object_key(hit))
            hits.append({
                "id": len(hits),
                "x": position.x,
                "y": position.y,
                "z": position.z,
                "E": hit.getEDep(),
                "t": hit.getTime(),
                "cell_id": hit.getCellID(),
                "subdet": TRACKER_SUBDET_CODES[subdet],
            })
    return hits, keys


def read_tracks(event, collection_name, bz_tesla):
    """Tracks with a state at the IP and at the calorimeter. Returns rows, keys, and the tracker hit keys of each track."""
    tracks, keys, hit_keys = [], [], []
    for track in event.get(collection_name):
        states = {state.location: state for state in track.getTrackStates()}
        ip = states.get(edm4hep.TrackState.AtIP)
        calo = states.get(edm4hep.TrackState.AtCalorimeter, states.get(edm4hep.TrackState.AtLastHit))
        if ip is None or calo.omega == 0:
            continue
        params = [edm4hep.TrackParams.phi, edm4hep.TrackParams.omega, edm4hep.TrackParams.tanLambda]

        pt_ip = GEV_PER_TESLA_MM * bz_tesla / abs(ip.omega)
        px_ip, py_ip, pz_ip = pt_ip * np.cos(ip.phi), pt_ip * np.sin(ip.phi), pt_ip * ip.tanLambda
        covariance_ip = np.array([[ip.covMatrix.getValue(a, b) for b in params] for a in params])
        jacobian_ip = np.array([[-py_ip, -px_ip / ip.omega, 0], [px_ip, -py_ip / ip.omega, 0], [0, -pz_ip / ip.omega, pt_ip]])
        sigma_ip = np.sqrt(np.diag(jacobian_ip @ covariance_ip @ jacobian_ip.T))

        pt_calo = GEV_PER_TESLA_MM * bz_tesla / abs(calo.omega)
        px_calo, py_calo, pz_calo = pt_calo * np.cos(calo.phi), pt_calo * np.sin(calo.phi), pt_calo * calo.tanLambda
        covariance_calo = np.array([[calo.covMatrix.getValue(a, b) for b in params] for a in params])
        jacobian_calo = np.array([[-py_calo, -px_calo / calo.omega, 0], [px_calo, -py_calo / calo.omega, 0], [0, -pz_calo / calo.omega, pt_calo]])
        sigma_calo = np.sqrt(np.diag(jacobian_calo @ covariance_calo @ jacobian_calo.T))

        keys.append(object_key(track))
        hit_keys.append([object_key(hit) for hit in track.getTrackerHits()])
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
        })
    return tracks, keys, hit_keys


def read_particles(event, collection_name):
    """ReconstructedParticles. Returns rows and particle index by key of their calorimeter hits and tracks."""
    particles, index_by_key = [], {}
    for particle in event.get(collection_name):
        for cluster in particle.getClusters():
            for hit in cluster.getHits():
                index_by_key[object_key(hit)] = len(particles)
        for track in particle.getTracks():
            index_by_key[object_key(track)] = len(particles)
        momentum = particle.getMomentum()
        particles.append({
            "id": len(particles),
            "pid": particle.getPDG(),
            "charge": int(particle.getCharge()),
            "px": momentum.x,
            "py": momentum.y,
            "pz": momentum.z,
            "E": particle.getEnergy(),
        })
    return particles, index_by_key


def read_truth(event, mc_collection, mc_indices):
    truth = []
    mc_particles = event.get(mc_collection)
    for truth_id, mc_index in enumerate(mc_indices):
        mc = mc_particles[mc_index]
        momentum, vertex = mc.getMomentum(), mc.getVertex()
        truth.append({
            "id": truth_id,
            "pid": mc.getPDG(),
            "charge": int(mc.getCharge()),
            "px": momentum.x,
            "py": momentum.y,
            "pz": momentum.z,
            "E": mc.getEnergy(),
            "mc_index": mc_index,
            "vx": vertex.x,
            "vy": vertex.y,
            "vz": vertex.z,
            "generator_status": mc.getGeneratorStatus(),
        })
    return truth


def add_links(objects, keys, record_name, index_by_key):
    for obj, key in zip(objects, keys):
        obj[f"{record_name}_id"] = index_by_key.get(key, -1)


def record_type(fields, linked_records):
    link_fields = {f"{name}_id": i32 for name in linked_records}
    return pa.list_(pa.struct({**fields, **link_fields}))


def main(detector, input_file, output_file, track_collections, particle_collections, tracker_hits):
    config = importlib.import_module(f"config_{detector}")
    particle_names = ["truth", *particle_collections]
    link_collections = list(config.LINK_COLLECTIONS)
    if tracker_hits:
        link_collections += [link for _, link in config.TRACKER_HIT_COLLECTIONS.values()]
    events = podio.root_io.Reader(input_file).get("events")
    rows = []
    for event_id, event in enumerate(events):
        mc_index = mc_index_by_key(event, link_collections)
        hits, hit_keys = read_calo_hits(event, config.HIT_COLLECTIONS)
        track_records = {name: read_tracks(event, collection, config.BZ_TESLA) for name, collection in track_collections.items()}
        tracker_hit_rows, tracker_hit_keys = read_tracker_hits(event, config.TRACKER_HIT_COLLECTIONS) if tracker_hits else ([], [])

        all_keys = hit_keys + tracker_hit_keys + [key for _, keys, _ in track_records.values() for key in keys]
        mc_indices = sorted({mc_index[key] for key in all_keys if key in mc_index})
        truth_id_by_mc_index = {index: truth_id for truth_id, index in enumerate(mc_indices)}
        truth_id_by_key = {key: truth_id_by_mc_index[mc_index[key]] for key in all_keys if key in mc_index}
        index_by_key = {"truth": truth_id_by_key}
        row = {"event_id": event_id, "hits": hits, "truth": read_truth(event, config.MC_COLLECTION, mc_indices)}
        for name, collection in particle_collections.items():
            row[name], index_by_key[name] = read_particles(event, collection)

        for name in particle_names:
            add_links(hits, hit_keys, name, index_by_key[name])
        for name, (tracks, keys, _) in track_records.items():
            for particle_name in particle_names:
                add_links(tracks, keys, particle_name, index_by_key[particle_name])
            row[name] = tracks
        if tracker_hits:
            add_links(tracker_hit_rows, tracker_hit_keys, "truth", truth_id_by_key)
            for name, (_, _, hit_keys_per_track) in track_records.items():
                track_by_hit_key = {key: track for track, keys in enumerate(hit_keys_per_track) for key in keys}
                add_links(tracker_hit_rows, tracker_hit_keys, name, track_by_hit_key)
            row["tracker_hits"] = tracker_hit_rows
        rows.append(row)

    schema = {"event_id": pa.int64(), "hits": record_type(CALO_HIT_FIELDS, particle_names)}
    records = {"hits": {"kind": "calo_hits", "collections": list(config.HIT_COLLECTIONS)}}
    for name, collection in track_collections.items():
        schema[name] = record_type(TRACK_FIELDS, particle_names)
        records[name] = {"kind": "tracks", "collections": [collection]}
    if tracker_hits:
        schema["tracker_hits"] = record_type(TRACKER_HIT_FIELDS, ["truth", *track_collections])
        records["tracker_hits"] = {"kind": "tracker_hits", "collections": list(config.TRACKER_HIT_COLLECTIONS)}
    schema["truth"] = record_type(TRUTH_FIELDS, [])
    records["truth"] = {"kind": "truth_particles", "collections": [config.MC_COLLECTION]}
    for name, collection in particle_collections.items():
        schema[name] = record_type(PARTICLE_FIELDS, [])
        records[name] = {"kind": "particles", "collections": [collection]}
    metadata = {"detector": detector, "bz_tesla": str(config.BZ_TESLA), "records": json.dumps(records)}
    schema = pa.schema(schema, metadata=metadata)
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, output_file, compression="zstd", compression_level=19)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Convert a reconstructed EDM4hep file to the MLPF Parquet format.")
    parser.add_argument("--detector", required=True, help="loads config_<detector>.py, e.g. CLD")
    parser.add_argument("--input-file", required=True, help="EDM4hep ROOT file")
    parser.add_argument("--output-file", required=True, help="Parquet file to write")
    parser.add_argument("--tracks", nargs="+", default=["tracks"], help="track records, names in TRACK_COLLECTIONS")
    parser.add_argument("--particles", nargs="+", default=[], help="particle records, names in PARTICLE_COLLECTIONS")
    parser.add_argument("--tracker-hits", action="store_true", help="write the TRACKER_HIT_COLLECTIONS")
    args = parser.parse_args()
    config = importlib.import_module(f"config_{args.detector}")
    tracks = {name: config.TRACK_COLLECTIONS[name] for name in args.tracks}
    particles = {name: config.PARTICLE_COLLECTIONS[name] for name in args.particles}
    main(args.detector, args.input_file, args.output_file, tracks, particles, args.tracker_hits)
