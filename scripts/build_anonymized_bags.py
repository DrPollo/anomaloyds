#!/usr/bin/env python3
"""
Anonymised Point-Cloud ROS 1 (.bag v2.0) Reconstructor & Data Scrubber
======================================================================
1. Strips all potentially re-identifying metadata from data/encyclopedia.json
   and data/clips/*.json (GPS lat/lon, waypoints, compass headings, real
   timestamps, original dataset/city/bag names, and raw recording offsets).
2. Reconstructs minimal, fully anonymised ROS 1 v2.0 .bag files under
   data/bags/ENC-XXX.bag containing ONLY a single topic:
     /points_raw  (sensor_msgs/PointCloud2, frame_id='anomaloid_lidar')
   with synthetic timestamps starting at t = 1000.0s (10 Hz).
   Zero location, zero GPS, zero TF, zero odometry, zero vehicle/CAN topics.
"""

import json
import os
import struct

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
CLIPS_DIR = os.path.join(DATA_DIR, "clips")
BAGS_DIR = os.path.join(DATA_DIR, "bags")
ENCYCLOPEDIA_PATH = os.path.join(DATA_DIR, "encyclopedia.json")

# Standard ROS 1 sensor_msgs/PointCloud2 MD5 & message definition
PC2_MD5 = "1158d486dd51d683ce2f1be655c3c181"
PC2_MSG_DEF = (
    "Header header\n"
    "uint32 height\n"
    "uint32 width\n"
    "PointField[] fields\n"
    "bool is_bigendian\n"
    "uint32 point_step\n"
    "uint32 row_step\n"
    "uint8[] data\n"
    "bool is_dense\n"
    "================================================================================\n"
    "MSG: std_msgs/Header\n"
    "uint32 seq\n"
    "time stamp\n"
    "string frame_id\n"
    "================================================================================\n"
    "MSG: sensor_msgs/PointField\n"
    "uint8 INT8=1\n"
    "uint8 UINT8=2\n"
    "uint8 INT16=3\n"
    "uint8 UINT16=4\n"
    "uint8 INT32=5\n"
    "uint8 UINT32=6\n"
    "uint8 FLOAT32=7\n"
    "uint8 FLOAT64=8\n"
    "string name\n"
    "uint32 offset\n"
    "uint8 datatype\n"
    "uint32 count\n"
)


def _pack_header_fields(fields):
    """Pack a dict of {str: bytes} into ROS bag record header format."""
    parts = []
    for k, v in fields.items():
        entry = k.encode("ascii") + b"=" + v
        parts.append(struct.pack("<I", len(entry)) + entry)
    return b"".join(parts)


def _pack_record(header_fields, data_bytes):
    hdr = _pack_header_fields(header_fields)
    return struct.pack("<I", len(hdr)) + hdr + struct.pack("<I", len(data_bytes)) + data_bytes


def _ros_string(s):
    b = s.encode("utf-8")
    return struct.pack("<I", len(b)) + b


def _serialize_pointcloud2(seq, sec, nsec, frame_id, pts_flat):
    """Serialize [x, y, z, intensity, ...] into ROS 1 sensor_msgs/PointCloud2 binary payload."""
    num_pts = len(pts_flat) // 4
    out = bytearray()

    # std_msgs/Header
    out.extend(struct.pack("<III", seq, sec, nsec))
    out.extend(_ros_string(frame_id))

    # height=1, width=num_pts
    out.extend(struct.pack("<II", 1, num_pts))

    # PointField[] fields (4 float32 fields: x, y, z, intensity)
    out.extend(struct.pack("<I", 4))
    for name, offset in (("x", 0), ("y", 4), ("z", 8), ("intensity", 12)):
        out.extend(_ros_string(name))
        out.extend(struct.pack("<IBI", offset, 7, 1))  # datatype 7 = FLOAT32

    point_step = 16
    row_step = num_pts * point_step
    out.extend(struct.pack("<BII", 0, point_step, row_step))  # is_bigendian=False

    # uint8[] data
    out.extend(struct.pack("<I", row_step))
    for i in range(num_pts):
        out.extend(struct.pack(
            "<ffff",
            float(pts_flat[i * 4]),
            float(pts_flat[i * 4 + 1]),
            float(pts_flat[i * 4 + 2]),
            float(pts_flat[i * 4 + 3]),
        ))

    # bool is_dense = True
    out.extend(struct.pack("<B", 1))
    return bytes(out)


def write_pointcloud_only_rosbag(bag_path, clip_frames, topic="/points_raw", frame_id="anomaloid_lidar"):
    """
    Write a valid ROS 1 v2.0 .bag file containing ONLY sensor_msgs/PointCloud2
    messages on /points_raw with synthetic timestamps starting at 1000.0s.
    """
    conn_id = 0
    base_sec = 1000

    # Build uncompressed chunk payload containing 1 Connection record + N MessageData records
    chunk_buf = bytearray()

    # Connection record inside chunk
    conn_data = _pack_header_fields({
        "topic": topic.encode("ascii"),
        "type": b"sensor_msgs/PointCloud2",
        "md5sum": PC2_MD5.encode("ascii"),
        "message_definition": PC2_MSG_DEF.encode("ascii"),
    })
    conn_rec = _pack_record({
        "op": struct.pack("<B", 0x07),
        "conn": struct.pack("<I", conn_id),
        "topic": topic.encode("ascii"),
    }, conn_data)
    chunk_buf.extend(conn_rec)

    index_entries = []
    start_time = (base_sec, 0)
    end_time = (base_sec, 0)

    for seq, fr in enumerate(clip_frames):
        t_synth = base_sec + seq * 0.1
        sec = int(t_synth)
        nsec = int(round((t_synth - sec) * 1e9))
        if seq == 0:
            start_time = (sec, nsec)
        end_time = (sec, nsec)

        msg_offset = len(chunk_buf)
        msg_payload = _serialize_pointcloud2(seq, sec, nsec, frame_id, fr.get("pts", []))
        msg_rec = _pack_record({
            "op": struct.pack("<B", 0x02),
            "conn": struct.pack("<I", conn_id),
            "time": struct.pack("<II", sec, nsec),
        }, msg_payload)
        chunk_buf.extend(msg_rec)
        index_entries.append((sec, nsec, msg_offset))

    with open(bag_path, "wb") as bf:
        # 1. ROSBAG V2.0 Magic
        bf.write(b"#ROSBAG V2.0\n")

        # 2. Bag Header (padded to 4096 bytes)
        bag_header_pos = bf.tell()
        dummy_hdr = _pack_header_fields({
            "op": struct.pack("<B", 0x03),
            "index_pos": struct.pack("<Q", 0),
            "conn_count": struct.pack("<I", 1),
            "chunk_count": struct.pack("<I", 1),
        })
        pad_len = max(0, 4096 - len(dummy_hdr))
        bf.write(struct.pack("<I", len(dummy_hdr)) + dummy_hdr + struct.pack("<I", pad_len) + (b" " * pad_len))

        # 3. Single Chunk record (compression='none')
        chunk_pos = bf.tell()
        chunk_rec = _pack_record({
            "op": struct.pack("<B", 0x05),
            "compression": b"none",
            "size": struct.pack("<I", len(chunk_buf)),
        }, bytes(chunk_buf))
        bf.write(chunk_rec)

        # 4. Index Data record for this chunk
        idx_data = b"".join(struct.pack("<III", s, ns, off) for s, ns, off in index_entries)
        idx_rec = _pack_record({
            "op": struct.pack("<B", 0x04),
            "ver": struct.pack("<I", 1),
            "conn": struct.pack("<I", conn_id),
            "count": struct.pack("<I", len(index_entries)),
        }, idx_data)
        bf.write(idx_rec)

        # 5. Footer: Connection record + Chunk Info record
        index_pos = bf.tell()
        bf.write(conn_rec)

        chunk_info_data = struct.pack("<II", conn_id, len(index_entries))
        chunk_info_rec = _pack_record({
            "op": struct.pack("<B", 0x06),
            "ver": struct.pack("<I", 1),
            "chunk_pos": struct.pack("<Q", chunk_pos),
            "start_time": struct.pack("<II", start_time[0], start_time[1]),
            "end_time": struct.pack("<II", end_time[0], end_time[1]),
            "count": struct.pack("<I", 1),
        }, chunk_info_data)
        bf.write(chunk_info_rec)

        # 6. Patch Bag Header with actual index_pos
        bf.seek(bag_header_pos)
        real_hdr = _pack_header_fields({
            "op": struct.pack("<B", 0x03),
            "index_pos": struct.pack("<Q", index_pos),
            "conn_count": struct.pack("<I", 1),
            "chunk_count": struct.pack("<I", 1),
        })
        pad_len = max(0, 4096 - len(real_hdr))
        bf.write(struct.pack("<I", len(real_hdr)) + real_hdr + struct.pack("<I", pad_len) + (b" " * pad_len))


def anonymise_all():
    os.makedirs(BAGS_DIR, exist_ok=True)

    with open(ENCYCLOPEDIA_PATH, "r", encoding="utf-8") as f:
        enc_data = json.load(f)

    # Scrub top-level metadata
    enc_data["generated_at"] = "Archive Edition I"
    if "dossier_overview" in enc_data:
        enc_data["dossier_overview"]["case_prefix"] = "ANM"
        enc_data["dossier_overview"]["methodology_note"] = (
            "All hypotheses are provisional and derived solely from anonymised 10 Hz LiDAR point-cloud "
            "segments. All geographic coordinates, timestamps, and source identifiers have been stripped."
        )

    species_names = {s["id"]: s["name"] for s in enc_data.get("species", [])}

    clean_encounters = []
    for idx, enc in enumerate(enc_data.get("encounters", []), start=1):
        enc_id = enc["id"]
        sp_id = enc["species_id"]
        sp_name = species_names.get(sp_id, "Unclassified Anomaloid")
        sector = enc.get("sector") or ("Sector Alpha" if idx == 1 else "Sector Beta")

        clip_rel = enc.get("clip_path")
        bag_rel = None
        clip_dur = 0.0

        if clip_rel:
            clip_abs = os.path.join(BASE_DIR, clip_rel)
            if os.path.isfile(clip_abs):
                with open(clip_abs, "r", encoding="utf-8") as cf:
                    raw_clip = json.load(cf)

                raw_frames = raw_clip.get("frames", [])
                t0 = raw_frames[0]["t"] if raw_frames else 0.0
                ev_start_rel = round(max(0.0, raw_clip.get("t_event_start", t0) - t0), 2)
                ev_end_rel = round(max(ev_start_rel + 0.5, raw_clip.get("t_event_end", t0) - t0), 2)

                anon_frames = []
                for f_i, fr in enumerate(raw_frames):
                    anon_frames.append({
                        "frame_idx": f_i,
                        "t": round(f_i * 0.1, 2),
                        "rel_t": round(fr.get("rel_t", 0.0), 2),
                        "speed_kmh": round(fr.get("speed_kmh", 0.0), 1),
                        "acc_ms2": round(fr.get("acc_ms2", 0.0), 2),
                        "anomaloid": fr.get("anomaloid"),
                        "pts": fr.get("pts", []),
                    })

                clip_dur = round(len(anon_frames) * 0.1, 1)

                # Overwrite clip JSON with fully anonymised clip (no lat, lon, heading, dataset, real t)
                anon_clip = {
                    "encounter_id": enc_id,
                    "sector": sector,
                    "t_event_start": ev_start_rel,
                    "t_event_end": ev_end_rel,
                    "frames": anon_frames,
                }
                with open(clip_abs, "w", encoding="utf-8") as cf:
                    json.dump(anon_clip, cf, separators=(",", ":"))

                # Reconstruct pointcloud-only ROS 1 .bag file!
                bag_rel = f"data/bags/{enc_id}.bag"
                bag_abs = os.path.join(BASE_DIR, bag_rel)
                write_pointcloud_only_rosbag(bag_abs, anon_frames)
                print(f"  ✓ Built anonymised ROS bag {bag_rel} ({len(anon_frames)} PointCloud2 frames, /points_raw only)")

        clean_encounters.append({
            "id": enc_id,
            "title": f"{sp_name} — Observation {idx:02d}",
            "species_id": sp_id,
            "sector": sector,
            "trigger_type": enc.get("trigger_type", "Sudden Brake"),
            "severity": enc.get("severity", "MEDIUM"),
            "duration_s": round(enc.get("duration_s", 0.0), 1),
            "clip_duration_s": clip_dur,
            "stop_duration_s": round(enc.get("stop_duration_s", 0.0), 1),
            "v_before_kmh": round(enc.get("v_before_kmh", 0.0), 1),
            "v_after_kmh": round(enc.get("v_after_kmh", 0.0), 1),
            "min_acc_ms2": round(enc.get("min_acc_ms2", 0.0), 2),
            "size_class": enc.get("size_class", "Medium"),
            "speed_class": enc.get("speed_class", "Slow"),
            "behavior_class": enc.get("behavior_class", "Stays"),
            "metrics": enc.get("metrics", {}),
            "clip_path": clip_rel,
            "bag_path": bag_rel,
            "clip_frame_count": enc.get("clip_frame_count", 0),
            "field_notes": enc.get("field_notes", ""),
        })

    enc_data["encounters"] = clean_encounters
    enc_data["total_encounters"] = len(clean_encounters)

    with open(ENCYCLOPEDIA_PATH, "w", encoding="utf-8") as ef:
        json.dump(enc_data, ef, indent=2)

    print(f"\nAnonymised encyclopedia.json ({len(clean_encounters)} encounters) & built {len(clean_encounters)} pointcloud-only ROS bags.")


if __name__ == "__main__":
    anonymise_all()
