import argparse
import hashlib
import importlib
import json
import pathlib
import uuid

import edm4hep
import numpy as np
import podio.root_io
import pyarrow as pa
import pyarrow.parquet as pq

DETECTOR_CODES = {"ECAL": 0, "HCAL": 1, "MUON": 2, "OTHER": 3}
TRACKER_DETECTOR_CODES = {"VERTEX": 0, "INNER": 1, "OUTER": 2}
READOUT_CODES = {"TOTAL": 0, "SCINT": 1, "CHER": 2}
GEV_PER_TESLA_MM = 2.99792458e-4

f32, i32, i8 = pa.float32(), pa.int32(), pa.int8()
CALO_HIT_FIELDS = {
    "x": f32,
    "y": f32,
    "z": f32,
    "total_energy": f32,
    "time": f32,
    "cell_id": pa.uint64(),
    "detector": i8,
    "readout": i8,
}
TRACKER_HIT_FIELDS = {
    "x": f32,
    "y": f32,
    "z": f32,
    "total_energy": f32,
    "time": f32,
    "cell_id": pa.uint64(),
    "detector": i8,
}
TRACK_FIELDS = {
    "d0": f32,
    "z0": f32,
    "phi": f32,
    "theta": f32,
    "qop": f32,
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
    "chi2_ndf": f32,
}
PARTICLE_FIELDS = {
    "particle_id": i32,
    "pdg_id": i32,
    "charge": i8,
    "px": f32,
    "py": f32,
    "pz": f32,
    "energy": f32,
}
MC_PARTICLE_FIELDS = {
    **PARTICLE_FIELDS,
    "mc_index": i32,
    "parent_id": i32,
    "vx": f32,
    "vy": f32,
    "vz": f32,
}
TARGET_FIELDS = {**MC_PARTICLE_FIELDS, "generator_status": i32}
GENERATOR_FIELDS = {**MC_PARTICLE_FIELDS, "tracked_by_geant4": pa.bool_()}
# the link from each kind of object to the target record
TARGET_LINKS = {"calo_hits": "particle_id", "tracker_hits": "particle_id", "tracks": "majority_particle_id"}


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
        records.new_event(event, config.LINK_COLLECTIONS, config.MC_COLLECTION)
        records.add_calo_hits("calo_hits", config.HIT_COLLECTIONS)
        for name, collection in config.TRACK_COLLECTIONS.items():
            records.add_tracks(name, collection, config.BZ_TESLA)
        if tracker_hit_needs and tracker_hit_needs <= available:
            records.add_tracker_hits("tracker_hits", tracker_hit_collections)
        for name, collection in particle_collections.items():
            if collection in available:
                records.add_particles(name, collection)
        records.add_target("target", config.MC_COLLECTION)
        records.add_generator("generator", config.MC_COLLECTION)
    records.write(output_file, {"detector": detector, "bz_tesla": str(config.BZ_TESLA)})


class Records:
    """The rows of the output file, one per event, and the fields, kind and EDM4hep collections of every record.
    A link is a field on a hit or track holding the row of an object of another record in the same event, -1 = none."""
    def __init__(self):
        self.rows, self.fields, self.sources = [], {}, {}

    def new_event(self, event, link_collections, mc_collection):
        self.event = event
        self.row = {"event_id": generated_event_id(event.get(mc_collection))}
        self.rows.append(self.row)
        self.keys, self.track_hit_keys = {}, {}
        self.mc_index = mc_index_by_key(event, link_collections)

    def add_record(self, name, objects, keys, fields, kind, collections):
        self.row[name] = objects
        if keys is not None:
            self.keys[name] = keys
        self.fields.setdefault(name, dict(fields))
        self.sources[name] = {"kind": kind, "collections": collections}

    def add_link(self, record, field, index_by_key):
        """Set field on every object of record from the object's EDM4hep key."""
        for obj, key in zip(self.row[record], self.keys[record]):
            obj[field] = index_by_key.get(key, -1)
        self.fields[record][field] = i32

    def add_calo_hits(self, name, collections):
        """CalorimeterHits (or SimTrackerHits used as calorimeter hits) with energy > 0.
        collections: {name: (detector, readout)}."""
        hits, keys = [], []
        for collection_name, (detector, readout) in collections.items():
            for hit in self.event.get(collection_name):
                energy = hit.getEnergy() if hasattr(hit, "getEnergy") else hit.getEDep()
                if energy <= 0:
                    continue
                position = hit.getPosition()
                keys.append(object_key(hit))
                hits.append({
                    "x": position.x,
                    "y": position.y,
                    "z": position.z,
                    "total_energy": energy,
                    "time": hit.getTime(),
                    "cell_id": hit.getCellID(),
                    "detector": DETECTOR_CODES[detector],
                    "readout": READOUT_CODES[readout],
                })
        self.add_record(name, hits, keys, CALO_HIT_FIELDS, "calo_hits", list(collections))

    def add_tracks(self, name, collection, bz_tesla):
        """Tracks with a state at the IP (perigee d0, z0, phi, theta, q/p) and at the calorimeter; momenta from the
        curvature in the field bz_tesla."""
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
            charge = np.sign(ip.omega)
            tracks.append({
                "d0": ip.D0,
                "z0": ip.Z0,
                "phi": ip.phi,
                "theta": np.arctan2(1, ip.tanLambda),
                "qop": charge / np.linalg.norm(momentum_ip),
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
                "chi2_ndf": track.getChi2() / max(track.getNdf(), 1),
            })
        self.add_record(name, tracks, keys, TRACK_FIELDS, "tracks", [collection])
        self.track_hit_keys[name] = hit_keys

    def add_tracker_hits(self, name, collections):
        """TrackerHits with track_id, the row of their track in the tracks record added before.
        collections: {name: (detector, TrackerHit -> SimTrackerHit link collection)}."""
        hits, keys = [], []
        for collection_name, (detector, link_collection) in collections.items():
            self.mc_index.update(mc_index_by_key(self.event, [link_collection]))
            for hit in self.event.get(collection_name):
                position = hit.getPosition()
                keys.append(object_key(hit))
                hits.append({
                    "x": position.x,
                    "y": position.y,
                    "z": position.z,
                    "total_energy": hit.getEDep(),
                    "time": hit.getTime(),
                    "cell_id": hit.getCellID(),
                    "detector": TRACKER_DETECTOR_CODES[detector],
                })
        self.add_record(name, hits, keys, TRACKER_HIT_FIELDS, "tracker_hits", list(collections))
        hit_keys_per_track = self.track_hit_keys["tracks"]
        track_by_hit_key = {key: track for track, hit_keys in enumerate(hit_keys_per_track) for key in hit_keys}
        self.add_link(name, "track_id", track_by_hit_key)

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
                "particle_id": len(particles),
                "pdg_id": particle.getPDG(),
                "charge": int(particle.getCharge()),
                "px": momentum.x,
                "py": momentum.y,
                "pz": momentum.z,
                "energy": particle.getEnergy(),
            })
        self.add_record(name, particles, None, PARTICLE_FIELDS, "particles", [collection])
        for record in self.keys:
            if self.sources[record]["kind"] in ("calo_hits", "tracks"):
                self.add_link(record, f"{name}_id", index_by_key)

    def add_target(self, name, collection):
        """The reconstruction targets: the MC particles linked to any hit or track added before, with the links of
        TARGET_LINKS on the hits and tracks."""
        all_keys = [key for keys in self.keys.values() for key in keys]
        mc_indices = sorted({self.mc_index[key] for key in all_keys if key in self.mc_index})
        target_id_by_mc_index = {mc_index: target_id for target_id, mc_index in enumerate(mc_indices)}
        target_id_by_key = {key: target_id_by_mc_index[self.mc_index[key]] for key in all_keys if key in self.mc_index}
        mc_particles = self.event.get(collection)
        targets = mc_particle_rows(mc_particles, mc_indices)
        for target, mc_index in zip(targets, mc_indices):
            target["generator_status"] = mc_particles[mc_index].getGeneratorStatus()
        self.add_record(name, targets, None, TARGET_FIELDS, "target_particles", [collection])
        for record in self.keys:
            self.add_link(record, TARGET_LINKS[self.sources[record]["kind"]], target_id_by_key)

    def add_generator(self, name, collection):
        """All stable generator particles (generator status 1, incl. neutrinos): their energies sum to the collision
        energy. tracked_by_geant4 is false for daughters of a particle Geant4 decayed itself (DD4hep issue 1431)."""
        mc_particles = self.event.get(collection)
        mc_indices = [index for index, mc in enumerate(mc_particles) if mc.getGeneratorStatus() == 1]
        particles = mc_particle_rows(mc_particles, mc_indices)
        for particle, mc_index in zip(particles, mc_indices):
            endpoint = mc_particles[mc_index].getEndpoint()
            particle["tracked_by_geant4"] = (endpoint.x, endpoint.y, endpoint.z) != (0, 0, 0)
        self.add_record(name, particles, None, GENERATOR_FIELDS, "generator_particles", [collection])

    def write(self, path, metadata):
        record_types = {name: pa.list_(pa.struct(fields)) for name, fields in self.fields.items()}
        file_metadata = {**metadata, "records": json.dumps(self.sources)}
        columns = {"event_id": pa.string(), **record_types}
        # non-nullable, because awkward reads nullable lists as option types, on which ak.concatenate returns unions
        fields = [pa.field(name, data_type, nullable=False) for name, data_type in columns.items()]
        schema = pa.schema(fields, metadata=file_metadata)
        table = pa.Table.from_pylist(self.rows, schema=schema)
        pq.write_table(table, path, compression="zstd", compression_level=19)


def generated_event_id(mc_particles):
    """UUID from the md5 of the generator particles (PDG, status, momentum, vertex): the same generated event gets the
    same id in every file and detector, different events get different ids."""
    values = []
    for mc in mc_particles:
        if mc.getGeneratorStatus() == 0:
            continue
        momentum, vertex = mc.getMomentum(), mc.getVertex()
        values.append([mc.getPDG(), mc.getGeneratorStatus(), momentum.x, momentum.y, momentum.z, vertex.x, vertex.y, vertex.z])
    digest = hashlib.md5(np.array(values, dtype=np.float64).tobytes()).digest()
    return str(uuid.UUID(bytes=digest))


def mc_particle_rows(mc_particles, mc_indices):
    """Rows of MC_PARTICLE_FIELDS for the MC particles at mc_indices; parent_id is the row of the first parent if it
    is among them, else -1."""
    row_by_mc_index = {mc_index: row for row, mc_index in enumerate(mc_indices)}
    rows = []
    for row, mc_index in enumerate(mc_indices):
        mc = mc_particles[mc_index]
        parents = [parent.getObjectID().index for parent in mc.getParents()]
        momentum, vertex = mc.getMomentum(), mc.getVertex()
        rows.append({
            "particle_id": row,
            "pdg_id": mc.getPDG(),
            "charge": int(mc.getCharge()),
            "px": momentum.x,
            "py": momentum.y,
            "pz": momentum.z,
            "energy": mc.getEnergy(),
            "mc_index": mc_index,
            "parent_id": row_by_mc_index.get(parents[0], -1) if parents else -1,
            "vx": vertex.x,
            "vy": vertex.y,
            "vz": vertex.z,
        })
    return rows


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
