"""Converts parquet files of the main branch (X_hit, X_track, X_gen, ...) to the mlpf-prod-2026 schema.

Files with Pandora also get the pandora record and pandora_id on hits and tracks. Fields the old
files do not have are filled with 0 (cell_id, readout, pandora charge), -1 (mc_index) or NaN (sigma_*).

    python data_generation/convert_old_to_prod.py <old files or folders> --out <folder>
"""
import argparse
import glob
import os

import awkward as ak
import numpy as np


def matrices_of(old, field, n_columns):
    matrices = old[field]
    if matrices.ndim == 2:
        return ak.unflatten(np.zeros((0, n_columns)), np.zeros(len(matrices), dtype=np.int64))
    return matrices


def records(matrices, fields):
    return ak.zip({name: ak.values_astype(values, dtype) for name, (values, dtype) in fields.items()})


def convert(path, out_path):
    old = ak.from_parquet(path)
    ild = ak.max(ak.num(old["X_hit"], axis=2)) == 16
    hit = matrices_of(old, "X_hit", 16 if ild else 14)
    track = matrices_of(old, "X_track", 27)
    gen = matrices_of(old, "X_gen", 21)
    f32, i32 = np.float32, np.int32
    hit_zeros, track_nans = 0 * hit[:, :, 0], np.nan * track[:, :, 0]
    chi2, ndf = track[:, :, 15], track[:, :, 16]
    d0, sin_phi, cos_phi = track[:, :, 18], track[:, :, 3], track[:, :, 4]

    hits = records(hit, {
        "id": (ak.local_index(hit_zeros), i32),
        "x": (hit[:, :, 6], f32),
        "y": (hit[:, :, 7], f32),
        "z": (hit[:, :, 8], f32),
        "E": (hit[:, :, 5], f32),
        "t": (hit[:, :, 9], f32),
        "cell_id": (hit_zeros, np.uint64),
        "subdet": (hit[:, :, 14 if ild else 10] - 1, np.int8),
        "readout": (hit_zeros, np.int8),
        "truth_id": (old["ygen_hit"], i32),
    })
    tracks = records(track, {
        "id": (ak.local_index(track_nans), i32),
        "x_ip": (track[:, :, 9] - d0 * sin_phi, f32),
        "y_ip": (track[:, :, 10] + d0 * cos_phi, f32),
        "z_ip": (track[:, :, 11] + track[:, :, 20], f32),
        "px_ip": (track[:, :, 6], f32),
        "py_ip": (track[:, :, 7], f32),
        "pz_ip": (track[:, :, 8], f32),
        "sigma_px_ip": (track_nans, f32),
        "sigma_py_ip": (track_nans, f32),
        "sigma_pz_ip": (track_nans, f32),
        "x_calo": (track[:, :, 12], f32),
        "y_calo": (track[:, :, 13], f32),
        "z_calo": (track[:, :, 14], f32),
        "px_calo": (track[:, :, 22], f32),
        "py_calo": (track[:, :, 23], f32),
        "pz_calo": (track[:, :, 24], f32),
        "sigma_px_calo": (track_nans, f32),
        "sigma_py_calo": (track_nans, f32),
        "sigma_pz_calo": (track_nans, f32),
        "charge": (np.sign(track[:, :, 19]), np.int8),
        "chi2_ndf": (ak.where(ndf != 0, chi2 / ak.where(ndf != 0, ndf, 1), 0), f32),
        "truth_id": (old["ygen_track"], i32),
    })
    truth = records(gen, {
        "id": (ak.local_index(gen[:, :, 0]), i32),
        "mc_index": (0 * gen[:, :, 0] - 1, i32),
        "pid": (gen[:, :, 0], i32),
        "charge": (gen[:, :, 2], np.int8),
        "px": (gen[:, :, 12], f32),
        "py": (gen[:, :, 13], f32),
        "pz": (gen[:, :, 14], f32),
        "E": (gen[:, :, 8], f32),
        "vx": (gen[:, :, 15], f32),
        "vy": (gen[:, :, 16], f32),
        "vz": (gen[:, :, 17], f32),
        "generator_status": (gen[:, :, 1], i32),
    })
    event_id = np.arange(len(old["X_hit"]), dtype=np.int64)
    events = {"event_id": event_id, "hits": hits, "tracks": tracks, "truth": truth}
    if "X_pandora" in old.fields:
        pfo = matrices_of(old, "X_pandora", 9)
        hit_pandora_id = ak.values_astype(old["pfo_calohit"], i32)
        track_pandora_id = ak.values_astype(old["pfo_track"], i32)
        events["hits"] = ak.with_field(hits, hit_pandora_id, "pandora_id")
        events["tracks"] = ak.with_field(tracks, track_pandora_id, "pandora_id")
        events["pandora"] = records(pfo, {
            "id": (ak.local_index(pfo[:, :, 0]), i32),
            "pid": (pfo[:, :, 0], i32),
            "charge": (0 * pfo[:, :, 0], np.int8),
            "px": (pfo[:, :, 1], f32),
            "py": (pfo[:, :, 2], f32),
            "pz": (pfo[:, :, 3], f32),
            "E": (pfo[:, :, 7], f32),
        })
    ak.to_parquet(ak.zip(events, depth_limit=1), out_path, compression="zstd", compression_level=19)
    return len(event_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="+", help="old parquet files, or folders of them")
    parser.add_argument("--out", required=True, help="folder for the converted files (same file names)")
    args = parser.parse_args()

    files = []
    for path in args.inputs:
        files += sorted(glob.glob(os.path.join(path, "*.parquet"))) if os.path.isdir(path) else [path]
    os.makedirs(args.out, exist_ok=True)
    for path in files:
        name = os.path.basename(path)
        out_path = os.path.join(args.out, name)
        if os.path.exists(out_path):
            continue
        n_events = convert(path, out_path + ".tmp")
        os.replace(out_path + ".tmp", out_path)
        print(f"{path} -> {out_path} ({n_events} events)")


if __name__ == "__main__":
    main()
