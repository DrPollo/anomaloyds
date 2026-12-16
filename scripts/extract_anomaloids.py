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

# High-level Encyclopedia Dossier Brief (X-Files / X-COM investigative narrative)
DOSSIER_OVERVIEW = {
    "classification": "SPECIAL ARCHIVE // UNEXPLAINED AUTONOMOUS ENCOUNTERS",
    "case_prefix": "ANM",
    "title": "The Anomaloid Phenomenon — Entities That Halt Autonomous Vehicles",
    "summary": (
        "Something is stopping autonomous vehicles on open roads. Across independent runs, machines built to "
        "read the world with precision are suddenly freezing in their tracks—halted by forms that no standard "
        "catalog recognizes. No eyewitnesses remain at the scene, and no clear photograph has ever been "
        "recovered. All that survives are ghostly constellations of points suspended in the dark: silhouettes "
        "that loom motionless, dart across the path, or dissolve into thin air moments after the encounter. "
        "This compendium documents these elusive entities—designated Anomaloids—piecing together their shapes, "
        "habits, and origins from the fragments they leave behind in the wild."
    ),
    "methodology_note": (
        "Every dossier in this archive is reconstructed from fragmented, camera-blind encounters. Treat all "
        "behavioral and origin assessments as active field hypotheses until a specimen is corroborated directly."
    ),
}

# Base species catalog for the Anomaloid Encyclopedia
SPECIES_CATALOG = [
    {
        "id": "colossus-lurker",
        "dossier_code": "FILE-ANM-01",
        "confidence_level": "CORROBORATED (Repeated Sightings)",
        "name": "Colossus Lurker",
        "scientific_name": "Anomaloides gigas tardus",
        "tagline": "Immovable, towering silhouettes that step into the path and refuse to yield.",
        "size_class": "Big",
        "speed_class": "Slow / Stationary",
        "behavior_class": "Stays",
        "threat_level": "HIGH",
        "accent_color": "#ff4d6d",
        "description": (
            "Massive, heavy formations that materialize directly across the roadway or along its shadowed "
            "margins. Unlike fleeting apparitions, the Colossus Lurker holds its ground—standing almost "
            "completely motionless like a silent wall, locking autonomous vehicles into eerie, prolonged "
            "standoffs before slowly yielding the lane."
        ),
        "behavior_hypothesis": (
            "Displays unmistakable territorial stillness. Once positioned in front of an approaching vehicle, "
            "the entity makes no attempt to flee or clear the corridor. Investigators hypothesize a passive "
            "blockade instinct—or an entity so massive and unhurried that the presence of an autonomous "
            "vehicle simply does not register as a threat."
        ),
        "origin_hypothesis": (
            "Working theories remain divided. Conventional analysts point to partially obscured heavy shapes, "
            "overhanging roadside masses, or dense reflective surfaces distorted beyond recognition. Others "
            "note how cleanly its wall-like silhouette persists in the dark, raising the question of whether "
            "certain environmental reflections can coalesce into phantom monoliths."
        ),
        "threat_assessment": (
            "HIGH CONTAINMENT DISRUPTION. Rarely aggressive once the vehicle has yielded, yet capable of "
            "paralyzing an entire route in prolonged, unexplained standoffs. Field protocol calls for "
            "sustained observation, cautious perimeter assessment, and manual clearance if the entity refuses "
            "to disperse."
        ),
        "field_notes": "The densest and most stubborn presence in the archive; it stands like a monolith until it chooses to move.",
    },
    {
        "id": "apex-dasher",
        "dossier_code": "FILE-ANM-02",
        "confidence_level": "CORROBORATED (High-Speed Tracks)",
        "name": "Apex Dasher",
        "scientific_name": "Anomaloides velox currus",
        "tagline": "Vast, fast-moving silhouettes that slice across the road and bolt into the dark.",
        "size_class": "Big",
        "speed_class": "Fast (Car Speed)",
        "behavior_class": "Flees Away / Crosses",
        "threat_level": "HIGH",
        "accent_color": "#c77dff",
        "description": (
            "Sweeping, car-sized or larger silhouettes that move with startling velocity. In documented "
            "encounters, an Apex Dasher either cuts diagonally across the vehicle's path or surges forward "
            "ahead of it—forcing an immediate defensive halt before vanishing down the corridor in seconds."
        ),
        "behavior_hypothesis": (
            "Operates on an intercept-and-flee pattern. Rather than lingering to confront the vehicle, it "
            "breaches the forward zone at high speed, triggers an instant disruption, and escapes rapidly "
            "into the distance—leaving empty road behind by the time the encounter is logged."
        ),
        "origin_hypothesis": (
            "Primary field theory suggests fast-moving road presences caught at sharp, oblique angles where "
            "only a single sheared flank is visible, stretching their silhouette into an unrecognizable "
            "ribbon. Trailing mist or wake disturbances may further disguise their true outline, though "
            "several crossings remain stubbornly unexplained."
        ),
        "threat_assessment": (
            "HIGH INTERCEPTION RISK. Its speed leaves almost no margin for hesitation, provoking abrupt "
            "mid-journey disruptions. Containment research focuses on trajectory prediction—learning to tell "
            "a fleeing entity apart from one closing on a collision course."
        ),
        "field_notes": "Too fast to study at leisure; only its stretched wake and rapid flight betray its passage.",
    },
    {
        "id": "micro-bolter",
        "dossier_code": "FILE-ANM-03",
        "confidence_level": "PROVISIONAL (Fragmented Traces)",
        "name": "Micro-Bolter",
        "scientific_name": "Anomaloides parvus fugax",
        "tagline": "Small, darting figures that haunt the roadside edge and vanish the moment they are noticed.",
        "size_class": "Small",
        "speed_class": "Slow / Medium",
        "behavior_class": "Flees Away",
        "threat_level": "MEDIUM",
        "accent_color": "#00e5ff",
        "description": (
            "Compact, elusive shapes that hover near the margins of the roadway. Though small in stature, "
            "their sudden darting movement across the edge of the vehicle's path has triggered some of the "
            "most abrupt, jarring halts recorded in the archive—always followed by an immediate retreat."
        ),
        "behavior_hypothesis": (
            "Exhibits classic skittish flight behavior: a brief, darting intrusion into the vehicle's "
            "threshold followed by rapid withdrawal back beyond the roadside boundary. Its compact form "
            "flickers in and out of observation as if actively evading sustained lock."
        ),
        "origin_hypothesis": (
            "Because the surviving traces are so sparse, multiple competing hypotheses remain open: sudden "
            "roadside intruders stepping from cover, agile urban creatures crossing at dusk, or wind-driven "
            "objects tumbling into the lane. No single explanation accounts for every sighting."
        ),
        "threat_assessment": (
            "MODERATE CONTACT RISK / HIGH DISRUPTION SEVERITY. Disproportionately startling to autonomous "
            "guidance, provoking violent sudden halts that rattle occupants. Recommended response: verify "
            "persistence and lateral flight before committing to a full emergency lockdown."
        ),
        "field_notes": "Small enough to slip between observations, yet bold enough to stop a vehicle cold.",
    },
    {
        "id": "pebble-lingerer",
        "dossier_code": "FILE-ANM-04",
        "confidence_level": "PROVISIONAL (Low-Profile Traces)",
        "name": "Pebble Lingerer",
        "scientific_name": "Anomaloides parvus manens",
        "tagline": "Low, patient forms that drift quietly down the lane and refuse to give way.",
        "size_class": "Small / Medium",
        "speed_class": "Slow",
        "behavior_class": "Stays",
        "threat_level": "MEDIUM",
        "accent_color": "#ffb703",
        "description": (
            "Low-slung, modest formations hovering close to the pavement ahead of the vehicle. Moving at "
            "an unhurried, drifting pace, they neither bolt nor grow—yet their quiet, stubborn occupation "
            "of the lane keeps autonomous vehicles halted in cautious suspense."
        ),
        "behavior_hypothesis": (
            "Suggests passive, unhurried persistence. Rather than reacting to the approaching machine, the "
            "entity drifts slowly along the centerline, maintaining just enough presence above the road "
            "surface to hold the vehicle at bay."
        ),
        "origin_hypothesis": (
            "Its low silhouette points toward ground-level mysteries: unmapped street fixtures, abandoned "
            "objects, wandering small fauna, or subtle terrain distortions rising out of the pavement at "
            "range. Distance obscures every fine detail, leaving only a hovering low cloud."
        ),
        "threat_assessment": (
            "MODERATE PERSISTENCE RISK. Forces cautious halts and reluctant delays. Because a low, "
            "unidentified mass directly ahead cannot be safely dismissed as harmless, vehicles must hold "
            "until the entity clears the path."
        ),
        "field_notes": "Unhurried and faint, as if quietly testing how long the machine is willing to wait.",
    },
    {
        "id": "phantom-wisp",
        "dossier_code": "FILE-ANM-05",
        "confidence_level": "INCONCLUSIVE (No Solid Witness)",
        "name": "Phantom Wisp",
        "scientific_name": "Anomaloides spectrum evanescens",
        "tagline": "An invisible presence that halts vehicles in open space and evaporates without a trace.",
        "size_class": "Phantom",
        "speed_class": "Instantaneous",
        "behavior_class": "Vanishes (Phantom)",
        "threat_level": "CRITICAL",
        "accent_color": "#00f5d4",
        "description": (
            "The most unsettling file in the entire compendium. An autonomous vehicle suddenly freezes in "
            "open roadway as though confronted by an unseen barrier—yet when investigators inspect the "
            "recorded void ahead, there is either nothing there at all, or a ghostly shimmer of scattered "
            "points that dissolves before the vehicle even comes to rest."
        ),
        "behavior_hypothesis": (
            "Appears instantaneously and leaves no lasting spatial trace. Investigators suspect either an "
            "ephemeral phenomenon that dissipates the moment the vehicle reacts, or an elusive presence "
            "passing so swiftly between moments of observation that it never solidifies into a trackable form."
        ),
        "origin_hypothesis": (
            "Theories remain fiercely debated and wholly unconfirmed: drifting plumes of mist, exhaust, or "
            "dust catching the light; phantom optical mirages; or unexplained anomalies that trigger a "
            "vehicle's defensive instincts without ever leaving a solid physical witness behind."
        ),
        "threat_assessment": (
            "CRITICAL UNPREDICTABILITY. Unlike solid Anomaloids, the Phantom Wisp offers zero warning and "
            "zero visible silhouette to anticipate—creating sudden, inexplicable halts in live traffic. "
            "Designated highest priority for ongoing investigation and archival review."
        ),
        "field_notes": "The encounter is undeniable—the vehicle stopped. Yet the darkness ahead offers no witness.",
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
