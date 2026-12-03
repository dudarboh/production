import argparse
import importlib
import json
import pathlib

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


def main(detector, input_files, output_dir):
    for input_file in input_files:
        name = pathlib.Path(input_file).name.removesuffix(".edm4hep.root")
        output_file = f"{output_dir}/{name}.parquet"
        print(f"{input_file} -> {output_file}")
        preprocess_file(detector, input_file, output_file)


def preprocess_file(detector, input_file, output_file):
    """Tracker hits and particle records are written if the file has their collections."""
    config = importlib.import_module(f"detectors.{detector}")
    tracker_hit_collections = getattr(config, "TRACKER_HIT_COLLECTIONS", {})
    particle_collections = getattr(config, "PARTICLE_COLLECTIONS", {})
    tracker_hit_needs = set(tracker_hit_collections) | {link for _, link in tracker_hit_collections.values()}
    records = Records()
    for event in podio.root_io.Reader(input_file).get("events"):
        available = set(event.getAvailableCollections())
        records.new_event(event, config.LINK_COLLECTIONS)
        records.add_calo_hits("hits", config.HIT_COLLECTIONS)
        for name, collection in config.TRACK_COLLECTIONS.items():
            records.add_tracks(name, collection, config.BZ_TESLA)
        if tracker_hit_needs and tracker_hit_needs <= available:
            records.add_tracker_hits("tracker_hits", tracker_hit_collections)
        for name, collection in particle_collections.items():
            if collection in available:
                records.add_particles(name, collection)
        records.add_truth("truth", config.MC_COLLECTION)
    records.write(output_file, {"detector": detector, "bz_tesla": str(config.BZ_TESLA)})


class Records:
    """The rows of the output file, one per event, and the fields, kind and EDM4hep collections of every record.
    A link is the field <record>_id on a hit or track: the row of that record in the same event, -1 = none."""
    def __init__(self):
        self.rows, self.fields, self.sources = [], {}, {}

    def new_event(self, event, link_collections):
        self.event = event
        self.row = {"event_id": len(self.rows)}
        self.rows.append(self.row)
        self.keys, self.track_hit_keys = {}, {}
        self.mc_index = mc_index_by_key(event, link_collections)

    def add_record(self, name, objects, keys, fields, kind, collections):
        self.row[name] = objects
        if keys is not None:
            self.keys[name] = keys
        self.fields.setdefault(name, dict(fields))
        self.sources[name] = {"kind": kind, "collections": collections}

    def add_link(self, record, target, index_by_key):
        """Set <target>_id on every object of record from the object's EDM4hep key."""
        for obj, key in zip(self.row[record], self.keys[record]):
            obj[f"{target}_id"] = index_by_key.get(key, -1)
        self.fields[record][f"{target}_id"] = i32

    def add_calo_hits(self, name, collections):
        """CalorimeterHits (or SimTrackerHits used as calorimeter hits) with E > 0. collections: {name: (subdet, readout)}."""
        hits, keys = [], []
        for collection_name, (subdet, readout) in collections.items():
            for hit in self.event.get(collection_name):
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
        self.add_record(name, hits, keys, CALO_HIT_FIELDS, "calo_hits", list(collections))

    def add_tracks(self, name, collection, bz_tesla):
        """Tracks with a state at the IP and at the calorimeter; momenta from the curvature in the field bz_tesla."""
        tracks, keys, hit_keys = [], [], []
        for track in self.event.get(collection):
            states = {state.location: state for state in track.getTrackStates()}
            ip = states.get(edm4hep.TrackState.AtIP)
            calo = states.get(edm4hep.TrackState.AtCalorimeter, states.get(edm4hep.TrackState.AtLastHit))
            if ip is None or calo.omega == 0:
                continue
            momentum_ip, sigma_ip = momentum_and_sigma(ip, bz_tesla)
            momentum_calo, sigma_calo = momentum_and_sigma(calo, bz_tesla)
            keys.append(object_key(track))
            hit_keys.append([object_key(hit) for hit in track.getTrackerHits()])
            tracks.append({
                "id": len(tracks),
                "x_ip": ip.referencePoint.x - ip.D0 * np.sin(ip.phi),
                "y_ip": ip.referencePoint.y + ip.D0 * np.cos(ip.phi),
                "z_ip": ip.referencePoint.z + ip.Z0,
                "px_ip": momentum_ip[0],
                "py_ip": momentum_ip[1],
                "pz_ip": momentum_ip[2],
                "sigma_px_ip": sigma_ip[0],
                "sigma_py_ip": sigma_ip[1],
                "sigma_pz_ip": sigma_ip[2],
                "x_calo": calo.referencePoint.x,
                "y_calo": calo.referencePoint.y,
                "z_calo": calo.referencePoint.z,
                "px_calo": momentum_calo[0],
                "py_calo": momentum_calo[1],
                "pz_calo": momentum_calo[2],
                "sigma_px_calo": sigma_calo[0],
                "sigma_py_calo": sigma_calo[1],
                "sigma_pz_calo": sigma_calo[2],
                "charge": int(np.sign(ip.omega)),
                "chi2_ndf": track.getChi2() / max(track.getNdf(), 1),
            })
        self.add_record(name, tracks, keys, TRACK_FIELDS, "tracks", [collection])
        self.track_hit_keys[name] = hit_keys

    def add_tracker_hits(self, name, collections):
        """TrackerHits with <tracks record>_id for every track record added before.
        collections: {name: (subdet, TrackerHit -> SimTrackerHit link collection)}."""
        hits, keys = [], []
        for collection_name, (subdet, link_collection) in collections.items():
            self.mc_index.update(mc_index_by_key(self.event, [link_collection]))
            for hit in self.event.get(collection_name):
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
        self.add_record(name, hits, keys, TRACKER_HIT_FIELDS, "tracker_hits", list(collections))
        for track_record, hit_keys_per_track in self.track_hit_keys.items():
            track_by_hit_key = {key: track for track, hit_keys in enumerate(hit_keys_per_track) for key in hit_keys}
            self.add_link(name, track_record, track_by_hit_key)

    def add_particles(self, name, collection):
        """ReconstructedParticles, with <name>_id on the calorimeter hits and tracks added before."""
        particles, index_by_key = [], {}
        for particle in self.event.get(collection):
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
        self.add_record(name, particles, None, PARTICLE_FIELDS, "particles", [collection])
        for record in self.keys:
            if self.sources[record]["kind"] in ("calo_hits", "tracks"):
                self.add_link(record, name, index_by_key)

    def add_truth(self, name, collection):
        """The MC particles linked to any hit or track added before, and all stable generator particles (generator
        status 1, for the generator energy), with <name>_id on the hits and tracks."""
        all_keys = [key for keys in self.keys.values() for key in keys]
        mc_particles = self.event.get(collection)
        linked = {self.mc_index[key] for key in all_keys if key in self.mc_index}
        stable = {index for index, mc in enumerate(mc_particles) if mc.getGeneratorStatus() == 1}
        mc_indices = sorted(linked | stable)
        truth_id_by_mc_index = {mc_index: truth_id for truth_id, mc_index in enumerate(mc_indices)}
        truth_id_by_key = {key: truth_id_by_mc_index[self.mc_index[key]] for key in all_keys if key in self.mc_index}
        truth = []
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
        self.add_record(name, truth, None, TRUTH_FIELDS, "truth_particles", [collection])
        for record in self.keys:
            self.add_link(record, name, truth_id_by_key)

    def write(self, path, metadata):
        record_types = {name: pa.list_(pa.struct(fields)) for name, fields in self.fields.items()}
        file_metadata = {**metadata, "records": json.dumps(self.sources)}
        columns = {"event_id": pa.int64(), **record_types}
        # non-nullable, because awkward reads nullable lists as option types, on which ak.concatenate returns unions
        fields = [pa.field(name, data_type, nullable=False) for name, data_type in columns.items()]
        schema = pa.schema(fields, metadata=file_metadata)
        table = pa.Table.from_pylist(self.rows, schema=schema)
        pq.write_table(table, path, compression="zstd", compression_level=19)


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


def momentum_and_sigma(state, bz_tesla):
    """Momentum (px, py, pz) [GeV] of a track state and its uncertainty from the (phi, omega, tanLambda) covariance."""
    pt = GEV_PER_TESLA_MM * bz_tesla / abs(state.omega)
    px, py, pz = pt * np.cos(state.phi), pt * np.sin(state.phi), pt * state.tanLambda
    params = [edm4hep.TrackParams.phi, edm4hep.TrackParams.omega, edm4hep.TrackParams.tanLambda]
    covariance = np.array([[state.covMatrix.getValue(a, b) for b in params] for a in params])
    jacobian = np.array([[-py, -px / state.omega, 0], [px, -py / state.omega, 0], [0, -pz / state.omega, pt]])
    sigma = np.sqrt(np.diag(jacobian @ covariance @ jacobian.T))
    return (px, py, pz), sigma


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Convert reconstructed EDM4hep files to the MLPF Parquet format.")
    parser.add_argument("--detector", required=True, help="loads detectors/<detector>.py, e.g. CLD_o2_v09_2T")
    parser.add_argument("--input-files", nargs="+", required=True, help="EDM4hep ROOT files")
    parser.add_argument("--output-dir", required=True, help="writes <input file name without .edm4hep.root>.parquet here")
    args = parser.parse_args()
    main(args.detector, args.input_files, args.output_dir)
