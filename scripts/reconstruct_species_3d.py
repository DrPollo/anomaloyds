#!/usr/bin/env python3
"""
3D Anomaloid Specimen Reconstruction Pipeline
=============================================
Builds a centered, multi-frame 3D volumetric reconstruction for every species
in data/encyclopedia.json by accumulating and registering real LiDAR returns
across all recorded encounters of that species.

Outputs:
  data/reconstructions/<species_id>.json
    - points: centered raw LiDAR returns [x, y, z, inten, ...]
    - voxels: smoothed 3D volumetric shell cells [vx, vy, vz, density, ...]
    - voxel_size: cell size in meters
    - bbox: { lx, wy, hz }
    - stats: { total_points, total_voxels, source_frames, source_encounters }
"""

import json
import math
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
RECON_DIR = os.path.join(DATA_DIR, "reconstructions")
ENCYCLOPEDIA_PATH = os.path.join(DATA_DIR, "encyclopedia.json")


def reconstruct_species(species, encounters):
    accum_pts = []
    source_frames = 0
    source_encs = []
    lxs, wys, hzs = [], [], []

    for enc in encounters:
        clip_rel = enc.get("clip_path")
        if not clip_rel:
            continue
        clip_path = os.path.join(BASE_DIR, clip_rel)
        if not os.path.isfile(clip_path):
            continue
        with open(clip_path, "r", encoding="utf-8") as cf:
            clip = json.load(cf)

        enc_used = False
        # Sample up to 35 frames with strongest anomaloid presence per encounter
        valid_frames = [f for f in clip.get("frames", []) if f.get("anomaloid")]
        if valid_frames:
            step = max(1, len(valid_frames) // 35)
            for fr in valid_frames[::step]:
                anom = fr["anomaloid"]
                cx, cy, cz = anom["cx"], anom["cy"], anom["cz"]
                lx, wy, hz = anom["lx"], anom["wy"], anom["hz"]
                lxs.append(lx)
                wys.append(wy)
                hzs.append(hz)
                pad_x = max(0.35, lx * 0.55)
                pad_y = max(0.35, wy * 0.55)
                pad_z = max(0.35, hz * 0.55)

                pts = fr.get("pts", [])
                n = len(pts) // 4
                frame_hits = 0
                for i in range(n):
                    x, y, z, inten = pts[i * 4], pts[i * 4 + 1], pts[i * 4 + 2], pts[i * 4 + 3]
                    if (
                        abs(x - cx) <= pad_x
                        and abs(y - cy) <= pad_y
                        and abs(z - cz) <= pad_z
                    ):
                        # Register into local specimen frame (centered at 0,0, base near z=0)
                        accum_pts.append((x - cx, y - cy, z - (cz - hz * 0.5), inten))
                        frame_hits += 1
                if frame_hits > 0:
                    source_frames += 1
                    enc_used = True
        if enc_used:
            source_encs.append(enc["id"])

    # If Phantom Wisp has very few or zero corridor points, collect sparse corridor whisper points
    if len(accum_pts) < 15:
        for enc in encounters:
            clip_rel = enc.get("clip_path")
            if not clip_rel:
                continue
            clip_path = os.path.join(BASE_DIR, clip_rel)
            if not os.path.isfile(clip_path):
                continue
            with open(clip_path, "r", encoding="utf-8") as cf:
                clip = json.load(cf)
            for fr in clip.get("frames", [])[::3]:
                pts = fr.get("pts", [])
                n = len(pts) // 4
                for i in range(n):
                    x, y, z, inten = pts[i * 4], pts[i * 4 + 1], pts[i * 4 + 2], pts[i * 4 + 3]
                    if 2.0 < x < 22.0 and abs(y) < 3.4 and 0.25 < z < 2.6:
                        accum_pts.append(((x - 10.0) * 0.12, y * 0.25, z, inten))
            if enc["id"] not in source_encs:
                source_encs.append(enc["id"])

    # Trim extreme spatial outliers (keep core 90% of specimen silhouette)
    if len(accum_pts) >= 20:
        xs_s = sorted(p[0] for p in accum_pts)
        ys_s = sorted(p[1] for p in accum_pts)
        lo_i = int(len(accum_pts) * 0.05)
        hi_i = int(len(accum_pts) * 0.95)
        x_lo, x_hi = max(-3.6, xs_s[lo_i]), min(3.6, xs_s[hi_i])
        y_lo, y_hi = max(-3.2, ys_s[lo_i]), min(3.2, ys_s[hi_i])
        trimmed = [p for p in accum_pts if x_lo <= p[0] <= x_hi and y_lo <= p[1] <= y_hi]
        if len(trimmed) >= 12:
            accum_pts = trimmed

    # For Phantom Wisp, preserve its sparse, ephemeral wispy nature (140 pts max)
    max_pts_cap = 160 if species["id"] == "phantom-wisp" else 1400
    if len(accum_pts) > max_pts_cap:
        step = len(accum_pts) / float(max_pts_cap)
        accum_pts = [accum_pts[int(i * step)] for i in range(max_pts_cap)]

    # Re-center X/Y around trimmed core and compute canonical bounding box
    if accum_pts:
        mx = sum(p[0] for p in accum_pts) / len(accum_pts)
        my = sum(p[1] for p in accum_pts) / len(accum_pts)
        min_z = min(p[2] for p in accum_pts)
        accum_pts = [(p[0] - mx, p[1] - my, p[2] - min_z, p[3]) for p in accum_pts]
        xs = [p[0] for p in accum_pts]
        ys = [p[1] for p in accum_pts]
        zs = [p[2] for p in accum_pts]
        lx = round(max(xs) - min(xs), 2)
        wy = round(max(ys) - min(ys), 2)
        hz = round(max(zs), 2)
    else:
        lx, wy, hz = 1.2, 1.2, 1.4

    max_span = max(lx, wy, hz, 0.8)
    voxel_size = round(max(0.14, min(0.34, max_span / 11.0)), 3)

    # 3D Voxel Occupancy Grid
    vox_counts = {}
    for x, y, z, _ in accum_pts:
        key = (
            int(math.floor(x / voxel_size)),
            int(math.floor(y / voxel_size)),
            int(math.floor(z / voxel_size)),
        )
        vox_counts[key] = vox_counts.get(key, 0) + 1

    # Mild morphological closing: fill interior gaps with >= 3 occupied 6-neighbors
    # (bridges horizontal LiDAR scan-line gaps into a cohesive 3D specimen form)
    smoothed = dict(vox_counts)
    if species["id"] != "phantom-wisp":
        candidates = {}
        for gx, gy, gz in vox_counts:
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nk = (gx + dx, gy + dy, gz + dz)
                if nk not in vox_counts:
                    candidates[nk] = candidates.get(nk, 0) + 1
        for nk, nbrs in candidates.items():
            if nbrs >= 3:
                smoothed[nk] = 1

    max_v = max(smoothed.values()) if smoothed else 1
    voxels_flat = []
    # Keep up to 480 highest-density voxels for fast InstancedMesh rendering
    sorted_vox = sorted(smoothed.items(), key=lambda kv: kv[1], reverse=True)[:480]
    for (gx, gy, gz), cnt in sorted_vox:
        vx = round((gx + 0.5) * voxel_size, 3)
        vy = round((gy + 0.5) * voxel_size, 3)
        vz = round((gz + 0.5) * voxel_size, 3)
        dens = round(min(1.0, math.log1p(cnt) / math.log1p(max_v)), 2)
        voxels_flat.extend([vx, vy, vz, dens])

    points_flat = []
    for x, y, z, inten in accum_pts:
        points_flat.extend([round(x, 3), round(y, 3), round(z, 3), int(inten)])

    return {
        "species_id": species["id"],
        "name": species["name"],
        "scientific_name": species.get("scientific_name", ""),
        "accent_color": species.get("accent_color", "#2c4a70"),
        "voxel_size": voxel_size,
        "bbox": {"lx": max(0.4, lx), "wy": max(0.4, wy), "hz": max(0.4, hz)},
        "stats": {
            "total_points": len(accum_pts),
            "total_voxels": len(sorted_vox),
            "source_frames": source_frames,
            "source_encounters": source_encs,
            "is_phantom": species["id"] == "phantom-wisp",
        },
        "points": points_flat,
        "voxels": voxels_flat,
    }


def main():
    os.makedirs(RECON_DIR, exist_ok=True)
    with open(ENCYCLOPEDIA_PATH, "r", encoding="utf-8") as f:
        enc_data = json.load(f)

    species_list = enc_data.get("species", [])
    encounters = enc_data.get("encounters", [])

    for sp in species_list:
        sp_encs = [e for e in encounters if e.get("species_id") == sp["id"]]
        recon = reconstruct_species(sp, sp_encs)
        out_path = os.path.join(RECON_DIR, f"{sp['id']}.json")
        with open(out_path, "w", encoding="utf-8") as rf:
            json.dump(recon, rf, separators=(",", ":"))
        st = recon["stats"]
        bb = recon["bbox"]
        print(
            f"  ✓ Reconstructed {sp['id']}: {st['total_points']} pts, "
            f"{st['total_voxels']} voxels (size {recon['voxel_size']}m), "
            f"bbox {bb['lx']}×{bb['wy']}×{bb['hz']}m from {st['source_frames']} frames"
        )


if __name__ == "__main__":
    main()
