#!/usr/bin/env python3
"""
Anomaloid Hunter & Point-Cloud Clip Extractor
=============================================
Scans autonomous shuttle telemetry + 10 Hz LiDAR point-cloud datasets for:
  1. Sudden braking events (deceleration <= -1.2 m/s^2)
  2. Too-long / unplanned stops (speed < 0.5 km/h for >= 2.5 s)
  3. Point-cloud "Anomaloids" in the forward corridor causing those stops/brakes

Classifies each encounter by physical traits (Size, World Speed, Behavior)
into the Anomaloid Encyclopedia species taxonomy, and exports individual
10 Hz 3D point-cloud video clips to data/clips/<encounter_id>.json.
"""

import argparse
import json
import math
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
CLIPS_DIR = os.path.join(DATA_DIR, "clips")

# High-level Encyclopedia Dossier Brief (fragmented-evidence investigative tone)
DOSSIER_OVERVIEW = {
    "classification": "FIELD RESEARCH DOSSIER // PROVISIONAL TAXONOMY",
    "case_prefix": "ANM",
    "title": "The Anomaloid Phenomenon — Unclassified Point-Cloud Intrusions",
    "summary": (
        "Across autonomous shuttle deployments, telemetry repeatedly records abrupt braking maneuvers and "
        "prolonged standstills where the vehicle's perception stack cannot assign a stable, known class to "
        "what entered its path. All that survives in the record are fragmented 10 Hz LiDAR returns—shifting "
        "silhouettes of points that linger, bolt away, or dissolve between scans. Until physical corroboration "
        "is possible, this dossier catalogs these recurring signatures as Anomaloids: provisional taxa defined "
        "solely by their geometry, velocity, and behavioral footprint in the wild."
    ),
    "methodology_note": (
        "All hypotheses are provisional and derived solely from anonymised 10 Hz LiDAR point-cloud "
        "segments. All geographic coordinates, timestamps, and source identifiers have been stripped."
    ),
}

# Base species catalog for the Anomaloid Encyclopedia
SPECIES_CATALOG = [
    {
        "id": "colossus-lurker",
        "dossier_code": "FILE-ANM-01",
        "confidence_level": "CORROBORATED (Dense Multi-Frame Returns)",
        "name": "Colossus Lurker",
        "scientific_name": "Anomaloides gigas tardus",
        "tagline": "Massive, slow or motionless point-cloud formations that hold the shuttle hostage.",
        "size_class": "Big",
        "speed_class": "Slow / Stationary",
        "behavior_class": "Stays",
        "threat_level": "HIGH",
        "accent_color": "#ff4d6d",
        "description": (
            "Large, dense clouds (2–5+ m wide, 80–220+ LiDAR returns) that materialize directly inside or "
            "along the margin of the forward corridor. Moving at near-zero velocity, they exhibit stubborn "
            "persistence—holding position across dozens of consecutive scans while the shuttle remains locked "
            "at a full standstill for up to half a minute."
        ),
        "behavior_hypothesis": (
            "Exhibits territorial dwell behavior: once established inside the 5–12 m safety envelope, the "
            "formation rarely yields to the shuttle's approach. Its broad lateral footprint saturates the "
            "forward clearance check, forcing a deadlock until the mass slowly drifts out of alignment or "
            "clears the lane on its own schedule."
        ),
        "origin_hypothesis": (
            "Primary hypothesis points to partially occluded heavy vehicles, stalled delivery vans, or dense "
            "roadside foliage canopies whose irregular return geometry defeats standard vehicle classifiers. "
            "A secondary hypothesis notes that stacked multipath reflections near wet walls or glass facades "
            "can coalesce into a similarly motionless, wall-like silhouette."
        ),
        "threat_assessment": (
            "HIGH OPERATIONAL DISRUPTION. Low collision risk once halted, but severe impact on route "
            "availability and trailing traffic due to prolonged unplanned standstills (5.7 s to 27.0 s observed) "
            "and sharp initial braking (-4.16 to -6.86 m/s²). Recommend sustained-dwell confirmation and "
            "controlled lateral creep or operator handoff."
        ),
        "field_notes": "Consistently produces the highest point density in the catalog; appears as an immovable wall of returns.",
    },
    {
        "id": "apex-dasher",
        "dossier_code": "FILE-ANM-02",
        "confidence_level": "CORROBORATED (High-Velocity Tracks)",
        "name": "Apex Dasher",
        "scientific_name": "Anomaloides velox currus",
        "tagline": "Large, fast-as-a-car clouds that sweep across or bolt ahead of the shuttle.",
        "size_class": "Big",
        "speed_class": "Fast (Car Speed)",
        "behavior_class": "Flees Away / Crosses",
        "threat_level": "HIGH",
        "accent_color": "#c77dff",
        "description": (
            "Substantial, elongated point clouds (3–5.5 m span) travelling at automotive speeds (13–46 km/h). "
            "In recorded encounters, they either slice laterally across the corridor or surge forward away "
            "from the shuttle's nose, triggering sharp mid-speed braking before disappearing down-road."
        ),
        "behavior_hypothesis": (
            "Follows an intercept-and-flee profile. Rather than lingering, the cloud enters the perception "
            "envelope at high relative speed, forces an immediate defensive deceleration, and rapidly "
            "evacuates the corridor—often leaving empty road behind within 3–4 seconds."
        ),
        "origin_hypothesis": (
            "Most likely represents fast-moving road users (overtaking vehicles, buses, or vans) captured at "
            "oblique LiDAR incidence angles where only one flank returns points—distorting the cluster's "
            "aspect ratio into an unclassifiable ribbon. Trailing spray or exhaust plumes may further stretch "
            "the observed bounding box."
        ),
        "threat_assessment": (
            "HIGH KINEMATIC RISK. High closing and crossing velocities leave narrow reaction margins, "
            "triggering harsh decelerations (up to -4.86 m/s²) at cruising speeds. Recommend predictive "
            "velocity-vector tracking to distinguish departing/fleeing clouds from true collision courses."
        ),
        "field_notes": "World-frame velocity cleanly separates this specimen from static roadside structures.",
    },
    {
        "id": "micro-bolter",
        "dossier_code": "FILE-ANM-03",
        "confidence_level": "PROVISIONAL (Sparse / Fragmented Returns)",
        "name": "Micro-Bolter",
        "scientific_name": "Anomaloides parvus fugax",
        "tagline": "Small, agile clouds that skim the corridor edge, slam the brakes, and dart away.",
        "size_class": "Small",
        "speed_class": "Slow / Medium",
        "behavior_class": "Flees Away",
        "threat_level": "MEDIUM",
        "accent_color": "#00e5ff",
        "description": (
            "Compact, tightly grouped clusters (< 1.2 m footprint, 10–25 returns) that graze the lateral "
            "boundary of the forward corridor. Despite their modest physical scale, their sudden appearance "
            "close to the shuttle has provoked the most violent braking spikes in the archive (-7.16 m/s²)."
        ),
        "behavior_hypothesis": (
            "Exhibits classic edge-skimming and flight behavior: brief, erratic lateral entry followed by "
            "rapid retreat outside the ±2.4 m corridor. Because the cluster sits near the minimum point "
            "threshold, it frequently flickers between scans before vanishing."
        ),
        "origin_hypothesis": (
            "Fragmented evidence supports several competing origins: pedestrians stepping briefly off curbs, "
            "cyclists passing close to the wing, small urban fauna, or wind-blown signage/debris entering "
            "the beam plane. Sparse point counts prevent definitive anatomical confirmation."
        ),
        "threat_assessment": (
            "MEDIUM COLLISION RISK / HIGH PASSENGER JERK RISK. Triggers disproportionate emergency braking "
            "(-7.16 m/s² observed in ENC-011) that poses a standing-passenger fall hazard. Recommend temporal "
            "hysteresis and lateral-margin velocity gating before committing to full emergency deceleration."
        ),
        "field_notes": "Small cross-section causes severe single-frame classification jitter without temporal tracking.",
    },
    {
        "id": "pebble-lingerer",
        "dossier_code": "FILE-ANM-04",
        "confidence_level": "PROVISIONAL (Low-Z Sparse Cluster)",
        "name": "Pebble Lingerer",
        "scientific_name": "Anomaloides parvus manens",
        "tagline": "Low, compact clouds that hover ahead in the lane and stall resumption.",
        "size_class": "Small / Medium",
        "speed_class": "Slow",
        "behavior_class": "Stays",
        "threat_level": "MEDIUM",
        "accent_color": "#ffb703",
        "description": (
            "Low-profile, modest clusters (0.6–1.6 m wide, < 0.8 m tall, ~9–15 returns) hovering ahead in "
            "the lane at slow walking-pace drift (2–6 km/h). Though faint in the point cloud, their "
            "persistent occupation of the forward lane keeps the shuttle cautious or halted."
        ),
        "behavior_hypothesis": (
            "Demonstrates passive persistence: neither bolting away nor growing in size, it drifts slowly "
            "along the lane centerline, maintaining just enough coherent returns above the ground-plane "
            "cutoff (z > 0.25 m) to sustain a stop-hold state."
        ),
        "origin_hypothesis": (
            "Low elevation profile suggests ground-level intrusions—unmapped bollards, dropped cargo, "
            "curbstone anomalies during slight pitch oscillations, or small animals crossing slowly. "
            "Inadequate vertical scan resolution at 20+ m range leaves the true silhouette unresolved."
        ),
        "threat_assessment": (
            "MEDIUM OPERATIONAL RISK. Produces moderate braking (-2.00 m/s²) followed by cautious holds "
            "(4.4 s observed). Unresolved low-height objects carry underbody clearance risk and cannot be "
            "safely ignored without multi-frame elevation verification."
        ),
        "field_notes": "Frequently sits near the 20–28 m range limit where vertical LiDAR beam spacing widens.",
    },
    {
        "id": "phantom-wisp",
        "dossier_code": "FILE-ANM-05",
        "confidence_level": "INCONCLUSIVE (Zero / Ephemeral Mass)",
        "name": "Phantom Wisp",
        "scientific_name": "Anomaloides spectrum evanescens",
        "tagline": "Ghostly or fleeting micro-clouds that vanish the moment the shuttle slams its brakes.",
        "size_class": "Phantom",
        "speed_class": "Instantaneous",
        "behavior_class": "Vanishes (Phantom)",
        "threat_level": "CRITICAL",
        "accent_color": "#00f5d4",
        "description": (
            "The most enigmatic category in the archive. Telemetry corroborates an abrupt emergency brake "
            "(up to -5.84 m/s²) or sudden standstill, yet retrospective inspection of the forward LiDAR "
            "corridor reveals either completely empty space or a sub-second whisper of 4–14 scattered points "
            "that evaporates before the shuttle comes to rest."
        ),
        "behavior_hypothesis": (
            "Appears instantaneously and leaves no persistent spatial trace. Either the triggering entity "
            "exists below the 10 Hz temporal sampling resolution, dissipates upon vehicle deceleration, or "
            "originates from a non-LiDAR perception channel (such as ultrasonic/radar or CAN danger-zone "
            "faults) without leaving a corresponding point-cloud signature."
        ),
        "origin_hypothesis": (
            "Working theories remain unconfirmed and divided: (1) airborne particulates—exhaust plumes, "
            "steam, mist, or insects passing millimeters from the sensor lens; (2) transient optical "
            "cross-talk or sun-glint artifacts; (3) upstream auxiliary proximity-sensor false "
            "positives uncorroborated by the main LiDAR scan. No physical object has yet been verified."
        ),
        "threat_assessment": (
            "CRITICAL UNPREDICTABILITY. Because there is no persistent obstacle to track or anticipate, "
            "phantom slams occur without warning—creating acute rear-end collision exposure and passenger "
            "injury risk. Requires immediate cross-sensor corroboration (LiDAR + Radar + auxiliary logs) and "
            "mandatory incident archival."
        ),
        "field_notes": "Telemetry confirms the stop occurred; the point cloud offers no witness. Priority case for investigation.",
    },
]


def cluster_corridor(pts):
    """Find 3D connected-component clusters in the forward perception corridor."""
    if not pts or len(pts) < 4:
        return []
    n = len(pts) // 4
    grid = {}
    for i in range(n):
        x, y, z, inten = pts[i * 4], pts[i * 4 + 1], pts[i * 4 + 2], pts[i * 4 + 3]
        if 0.25 < z < 3.6 and -4.0 < x < 36.0 and abs(y) < 12.0:
            if abs(x) < 2.4 and abs(y) < 1.15:
                continue
            key = (int(math.floor(x / 1.0)), int(math.floor(y / 1.0)))
            grid.setdefault(key, []).append((x, y, z, inten))

    visited = set()
    clusters = []
    for k in grid:
        if k in visited:
            continue
        q = [k]
        visited.add(k)
        cpts = []
        while q:
            cx, cy = q.pop(0)
            cpts.extend(grid[(cx, cy)])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nk = (cx + dx, cy + dy)
                    if nk in grid and nk not in visited:
                        visited.add(nk)
                        q.append(nk)
        if len(cpts) >= 4:
            xs = [p[0] for p in cpts]
            ys = [p[1] for p in cpts]
            zs = [p[2] for p in cpts]
            cx = sum(xs) / len(xs)
            cy = sum(ys) / len(ys)
            cz = sum(zs) / len(zs)
            lx = max(0.35, max(xs) - min(xs))
            wy = max(0.35, max(ys) - min(ys))
            hz = max(0.35, max(zs) - min(zs))
            if 0.8 < cx < 32.0 and abs(cy) < 3.2:
                clusters.append({
                    "cx": round(cx, 2),
                    "cy": round(cy, 2),
                    "cz": round(cz, 2),
                    "lx": round(lx, 2),
                    "wy": round(wy, 2),
                    "hz": round(hz, 2),
                    "n": len(cpts),
                    "dist": round(math.hypot(cx, cy), 2),
                })

    clusters.sort(key=lambda c: c["dist"])
    return clusters


def trim_points_for_clip(pts, max_pts=2200):
    """Filter point cloud to a clean 36m radius around the shuttle and round to 2 decimals for compact JSON clips."""
    if not pts or len(pts) < 4:
        return []
    n = len(pts) // 4
    kept = []
    for i in range(n):
        x, y, z, inten = pts[i * 4], pts[i * 4 + 1], pts[i * 4 + 2], pts[i * 4 + 3]
        if -15.0 <= x <= 38.0 and -22.0 <= y <= 22.0 and -0.5 <= z <= 4.5:
            kept.append((x, y, z, inten))
    if len(kept) > max_pts:
        step = len(kept) / max_pts
        kept = [kept[int(i * step)] for i in range(max_pts)]
    flat = []
    for x, y, z, inten in kept:
        flat.extend([round(x, 2), round(y, 2), round(z, 2), int(inten)])
    return flat


def detect_flagged_events(frames):
    """Detect sudden braking events and prolonged stops, merging overlapping brake->stop incidents."""
    # 1. Sudden Brakes (0.5s window)
    raw_brakes = []
    for i in range(5, len(frames)):
        dt = frames[i]["t"] - frames[i - 5]["t"]
        if dt <= 0:
            continue
        acc = (frames[i]["speed_ms"] - frames[i - 5]["speed_ms"]) / dt
        if acc <= -1.2 and frames[i - 5]["speed_kmh"] >= 3.0:
            raw_brakes.append((i, frames[i]["t"], frames[i - 5]["speed_kmh"], frames[i]["speed_kmh"], acc))

    brakes = []
    for i, t, vb, va, acc in raw_brakes:
        if not brakes or t - brakes[-1]["t_end"] > 2.2:
            brakes.append({
                "kind": "Sudden Brake",
                "i_start": i - 5,
                "i_peak": i,
                "i_end": i,
                "t_start": frames[i - 5]["t"],
                "t_end": t,
                "v_before": vb,
                "v_after": va,
                "min_acc": acc,
                "stop_dur": 0.0,
            })
        else:
            ev = brakes[-1]
            ev["i_end"] = i
            ev["t_end"] = t
            ev["v_after"] = min(ev["v_after"], va)
            if acc < ev["min_acc"]:
                ev["min_acc"] = acc
                ev["i_peak"] = i

    # Filter out very minor speed wobbles (< 2.0 km/h total drop and > -1.4 m/s^2)
    brakes = [b for b in brakes if (b["v_before"] - b["v_after"] >= 2.5) or (b["min_acc"] <= -1.6)]

    # 2. Too-Long Stops (speed < 0.5 km/h for >= 2.5s)
    stops = []
    in_stop = False
    s_start = 0
    for i, fr in enumerate(frames):
        if fr["speed_kmh"] < 0.5:
            if not in_stop:
                in_stop = True
                s_start = i
        else:
            if in_stop:
                dur = frames[i - 1]["t"] - frames[s_start]["t"]
                if dur >= 2.5:
                    stops.append((s_start, i - 1, frames[s_start]["t"], frames[i - 1]["t"], dur))
                in_stop = False
    if in_stop:
        dur = frames[-1]["t"] - frames[s_start]["t"]
        if dur >= 2.5:
            stops.append((s_start, len(frames) - 1, frames[s_start]["t"], frames[-1]["t"], dur))

    # 3. Merge stops into preceding brakes if within 1.8s
    merged = list(brakes)
    for s_idx, e_idx, ts, te, dur in stops:
        attached = False
        for ev in merged:
            if -1.0 <= ts - ev["t_end"] <= 2.0:
                ev["kind"] = "Brake + Long Stop"
                ev["i_end"] = max(ev["i_end"], e_idx)
                ev["t_end"] = max(ev["t_end"], te)
                ev["stop_dur"] = round(dur, 1)
                ev["v_after"] = 0.0
                attached = True
                break
        if not attached:
            merged.append({
                "kind": "Long Stop",
                "i_start": s_idx,
                "i_peak": s_idx,
                "i_end": e_idx,
                "t_start": ts,
                "t_end": te,
                "v_before": frames[s_idx]["speed_kmh"],
                "v_after": 0.0,
                "min_acc": 0.0,
                "stop_dur": round(dur, 1),
            })

    merged.sort(key=lambda e: e["t_start"])
    return merged


def classify_anomaloid(metrics):
    """Map measured point-cloud Anomaloid metrics to species_id + traits."""
    sightings = metrics["sightings"]
    max_dim = max(metrics["avg_lx"], metrics["avg_wy"])
    area = metrics["avg_lx"] * metrics["avg_wy"]
    world_kmh = metrics["world_speed_kmh"]
    stop_dur = metrics["stop_dur"]
    dx = metrics["delta_x"]
    dy = metrics["delta_y"]
    dwell_s = metrics["dwell_s"]

    # 1. Phantom Wisp (no solid corridor cluster or < 0.7s flash)
    if sightings < 5 or dwell_s < 0.8:
        return {
            "species_id": "phantom-wisp",
            "size_class": "Phantom",
            "speed_class": "Instantaneous",
            "behavior_class": "Vanishes (Phantom)",
        }

    is_big = (max_dim >= 2.1) or (area >= 2.8) or (metrics["max_pts"] >= 65)

    # 2. Big Anomaloids
    if is_big:
        if stop_dur >= 5.0 or world_kmh < 12.0:
            return {
                "species_id": "colossus-lurker",
                "size_class": "Big",
                "speed_class": "Stationary" if (world_kmh < 2.5 or stop_dur >= 10.0) else "Slow",
                "behavior_class": "Stays" if stop_dur >= 3.0 or abs(dy) < 2.0 else "Crosses Slowly",
            }
        else:
            behavior = "Flees Away" if dx > 2.0 else ("Crosses" if abs(dy) >= 2.0 else "Sweeps Past")
            return {
                "species_id": "apex-dasher",
                "size_class": "Big",
                "speed_class": "Fast (Car Speed)",
                "behavior_class": behavior,
            }

    # 3. Small / Medium Anomaloids
    if stop_dur >= 3.0 or (world_kmh < 6.0 and dwell_s >= 4.0 and abs(dy) < 2.5):
        return {
            "species_id": "pebble-lingerer",
            "size_class": "Small",
            "speed_class": "Slow",
            "behavior_class": "Stays",
        }
    else:
        return {
            "species_id": "micro-bolter",
            "size_class": "Small",
            "speed_class": "Slow" if world_kmh < 8.0 else "Fast",
            "behavior_class": "Flees Away",
        }


def run_extraction(datasets):
    os.makedirs(CLIPS_DIR, exist_ok=True)
    encounters = []
    enc_counter = 1

    for ds in datasets:
        print(f"\nScanning {ds['sector']}...")
        with open(ds["data_path"], "r", encoding="utf-8") as f:
            telem = json.load(f)
        with open(ds["pc_path"], "r", encoding="utf-8") as f:
            pcs = json.load(f)

        frames = telem.get("frames", [])
        events = detect_flagged_events(frames)
        print(f"  Flagged {len(events)} sudden brake / long stop events.")

        for ev in events:
            clip_start = max(0, ev["i_start"] - 25)
            clip_end = min(len(frames) - 1, ev["i_end"] + 25)
            if clip_end - clip_start > 119:
                clip_end = clip_start + 119

            clip_frames = []
            sightings = []
            t0 = frames[clip_start]["t"]

            for local_i, fi in enumerate(range(clip_start, clip_end + 1)):
                fr = frames[fi]
                raw_pts = pcs[min(fi, len(pcs) - 1)]["pts"]
                clusters = cluster_corridor(raw_pts)
                primary = clusters[0] if clusters else None

                prev_fi = max(0, fi - 5)
                dt_acc = fr["t"] - frames[prev_fi]["t"]
                acc = (fr["speed_ms"] - frames[prev_fi]["speed_ms"]) / dt_acc if dt_acc > 0 else 0.0

                if primary and (ev["i_start"] - 10 <= fi <= min(ev["i_end"] + 10, clip_end)):
                    sightings.append((fi, fr["t"], fr["speed_ms"], primary))

                # Strictly anonymised frame: relative time & local LiDAR point cloud only
                clip_frames.append({
                    "frame_idx": local_i,
                    "t": round(local_i * 0.1, 2),
                    "rel_t": round(fr["t"] - frames[ev["i_start"]]["t"], 2),
                    "speed_kmh": round(fr["speed_kmh"], 1),
                    "acc_ms2": round(acc, 2),
                    "anomaloid": primary,
                    "pts": trim_points_for_clip(raw_pts, max_pts=2000),
                })

            if sightings:
                first_s = sightings[0]
                last_s = sightings[-1]
                dwell_s = max(0.1, last_s[1] - first_s[1])
                avg_ego = sum(s[2] for s in sightings) / len(sightings)
                delta_x = last_s[3]["cx"] - first_s[3]["cx"]
                delta_y = last_s[3]["cy"] - first_s[3]["cy"]
                rel_vx = delta_x / dwell_s
                rel_vy = delta_y / dwell_s
                world_speed_ms = math.hypot(rel_vx + avg_ego, rel_vy)
                avg_lx = sum(s[3]["lx"] for s in sightings) / len(sightings)
                avg_wy = sum(s[3]["wy"] for s in sightings) / len(sightings)
                avg_hz = sum(s[3]["hz"] for s in sightings) / len(sightings)
                max_pts = max(s[3]["n"] for s in sightings)
                min_dist = min(s[3]["dist"] for s in sightings)
            else:
                dwell_s = delta_x = delta_y = world_speed_ms = 0.0
                avg_lx = avg_wy = avg_hz = 0.0
                max_pts = 0
                min_dist = 0.0

            metrics = {
                "sightings": len(sightings),
                "dwell_s": round(dwell_s, 1),
                "avg_lx": round(avg_lx, 2),
                "avg_wy": round(avg_wy, 2),
                "avg_hz": round(avg_hz, 2),
                "max_pts": max_pts,
                "min_dist_m": round(min_dist, 1),
                "world_speed_kmh": round(world_speed_ms * 3.6, 1),
                "delta_x": round(delta_x, 2),
                "delta_y": round(delta_y, 2),
                "stop_dur": ev["stop_dur"],
            }

            cls = classify_anomaloid(metrics)
            enc_id = f"ENC-{enc_counter:03d}"
            obs_num = enc_counter
            enc_counter += 1

            if ev["min_acc"] <= -4.5 or ev["stop_dur"] >= 10.0:
                severity = "CRITICAL"
            elif ev["min_acc"] <= -2.2 or ev["stop_dur"] >= 4.0:
                severity = "HIGH"
            else:
                severity = "MEDIUM"

            clip_rel_path = f"data/clips/{enc_id}.json"
            clip_payload = {
                "encounter_id": enc_id,
                "sector": ds["sector"],
                "t_event_start": round(max(0.0, ev["t_start"] - t0), 2),
                "t_event_end": round(max(0.5, ev["t_end"] - t0), 2),
                "frames": clip_frames,
            }
            with open(os.path.join(BASE_DIR, clip_rel_path), "w", encoding="utf-8") as cf:
                json.dump(clip_payload, cf, separators=(",", ":"))

            species_name = next((s["name"] for s in SPECIES_CATALOG if s["id"] == cls["species_id"]), "Unknown Anomaloid")
            title = f"{species_name} — Observation {obs_num:02d}"

            encounter_record = {
                "id": enc_id,
                "title": title,
                "species_id": cls["species_id"],
                "sector": ds["sector"],
                "trigger_type": ev["kind"],
                "severity": severity,
                "duration_s": round(ev["t_end"] - ev["t_start"], 1),
                "clip_duration_s": round(len(clip_frames) * 0.1, 1),
                "stop_duration_s": ev["stop_dur"],
                "v_before_kmh": round(ev["v_before"], 1),
                "v_after_kmh": round(ev["v_after"], 1),
                "min_acc_ms2": round(ev["min_acc"], 2),
                "size_class": cls["size_class"],
                "speed_class": cls["speed_class"],
                "behavior_class": cls["behavior_class"],
                "metrics": metrics,
                "clip_path": clip_rel_path,
                "bag_path": f"data/bags/{enc_id}.bag",
                "clip_frame_count": len(clip_frames),
                "field_notes": (
                    f"Triggered {ev['kind'].lower()} ({ev['v_before']:.1f} → {ev['v_after']:.1f} km/h, "
                    f"peak decel {ev['min_acc']:.2f} m/s²"
                    + (f", stopped {ev['stop_dur']:.1f}s" if ev["stop_dur"] > 0 else "")
                    + f"). Cloud measured {metrics['avg_lx']:.1f}×{metrics['avg_wy']:.1f}×{metrics['avg_hz']:.1f} m "
                    f"at ~{metrics['world_speed_kmh']:.1f} km/h ({metrics['max_pts']} peak pts)."
                ),
            }
            encounters.append(encounter_record)
            print(f"  ✓ Extracted {enc_id}: {title} [{cls['species_id']}] ({len(clip_frames)} frames)")

    encyclopedia = {
        "generated_at": "Archive Edition I",
        "dossier_overview": DOSSIER_OVERVIEW,
        "total_encounters": len(encounters),
        "species": SPECIES_CATALOG,
        "encounters": encounters,
    }

    out_path = os.path.join(DATA_DIR, "encyclopedia.json")
    with open(out_path, "w", encoding="utf-8") as ef:
        json.dump(encyclopedia, ef, indent=2)

    print(f"\nSaved Anomaloid Encyclopedia ({len(SPECIES_CATALOG)} species, {len(encounters)} encounters) -> {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract anonymised Anomaloid clips from local telemetry JSONs.")
    parser.add_argument("--data", required=True, help="Path to telemetry JSON file")
    parser.add_argument("--pointclouds", required=True, help="Path to pointclouds JSON file")
    parser.add_argument("--sector", default="Sector Alpha", help="Anonymous sector label")
    args = parser.parse_args()
    run_extraction([{"sector": args.sector, "data_path": args.data, "pc_path": args.pointclouds}])
