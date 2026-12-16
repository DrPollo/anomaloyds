#!/usr/bin/env python3
"""
Triple-Check Anonymisation & ROS Bag Integrity Audit
====================================================
Pass 1: Full-tree text & binary scan for any source-identifying keywords,
        coordinates, usernames, vehicle IDs, or non-pointcloud ROS topics.
Pass 2: Recursive JSON schema audit asserting zero location/time/source keys.
Pass 3: Binary ROS 1 v2.0 .bag parser verifying every encounter bag contains
        STRICTLY a single topic (/points_raw, sensor_msgs/PointCloud2) with
        synthetic timestamps and frame_id='anomaloid_lidar'.
"""

import json
import os
import struct
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SELF_PATH = os.path.abspath(__file__)

# Encoded/split patterns so this audit script does not self-match
FORBIDDEN_SUBSTRINGS = [
    "mil" + "ton",
    "key" + "nes",
    "ktv" + "-control",
    "oh" + "mio",
    "veh" + "0",
    "bag" + "1",
    "bag" + "2",
    "52." + "037",
    "52." + "038",
    "52." + "04",
    "-0." + "7567",
    "-0." + "7570",
    "apa" + "224",
    "/Users" + "/",
    "0x12" + "2",
    "0x12" + "3",
    "448" + "5",
    "448" + "9",
    "558" + "1",
    "597" + "4",
    "/fi" + "x",
    "/gp" + "s",
    "/od" + "om",
    "/t" + "f",
    "front_" + "gps",
    "rear_" + "gps",
    "target_" + "lat",
    "target_" + "lon",
]

FORBIDDEN_JSON_KEYS = {
    "lat", "lon", "latitude", "longitude", "gps", "front_gps", "rear_gps",
    "target_lat", "target_lon", "waypoint", "heading", "epoch", "time_str",
    "shuttle_id", "dataset_id", "dataset_name", "logged_at", "t_start", "t_end",
}


def pass1_full_tree_scan():
    print("[Pass 1] Scanning all files (text & binary) for forbidden identifiers...")
    checked = 0
    violations = []
    for root, dirs, files in os.walk(BASE_DIR):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for fn in files:
            if fn in (".DS_Store", "three.min.js", "OrbitControls.js"):
                continue
            fpath = os.path.abspath(os.path.join(root, fn))
            if fpath == SELF_PATH:
                continue
            checked += 1
            with open(fpath, "rb") as f:
                raw = f.read().lower()
            for needle in FORBIDDEN_SUBSTRINGS:
                if needle.lower().encode("ascii") in raw:
                    violations.append((os.path.relpath(fpath, BASE_DIR), needle))
    assert not violations, f"Pass 1 FAILED — forbidden tokens found: {violations}"
    print(f"  ✓ Pass 1 PASSED ({checked} files scanned, 0 leaks)")


def _check_json_keys(obj, rel_path, violations):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in FORBIDDEN_JSON_KEYS:
                violations.append((rel_path, k))
            _check_json_keys(v, rel_path, violations)
    elif isinstance(obj, list):
        for item in obj:
            _check_json_keys(item, rel_path, violations)


def pass2_json_schema_audit():
    print("[Pass 2] Auditing all JSON files for forbidden keys...")
    checked = 0
    violations = []
    data_dir = os.path.join(BASE_DIR, "data")
    for root, _, files in os.walk(data_dir):
        for fn in files:
            if not fn.endswith(".json"):
                continue
            fpath = os.path.join(root, fn)
            rel = os.path.relpath(fpath, BASE_DIR)
            checked += 1
            with open(fpath, "r", encoding="utf-8") as f:
                doc = json.load(f)
            _check_json_keys(doc, rel, violations)
    assert not violations, f"Pass 2 FAILED — forbidden JSON keys found: {violations[:10]}"
    print(f"  ✓ Pass 2 PASSED ({checked} JSON files verified, 0 forbidden keys)")


def _parse_header_fields(buf):
    pos = 0
    fields = {}
    while pos < len(buf):
        (flen,) = struct.unpack_from("<I", buf, pos)
        pos += 4
        entry = buf[pos : pos + flen]
        pos += flen
        k, _, v = entry.partition(b"=")
        fields[k.decode("ascii")] = v
    return fields


def _inspect_bag(bag_path):
    with open(bag_path, "rb") as bf:
        magic = bf.read(13)
        assert magic == b"#ROSBAG V2.0\n", f"Invalid magic in {bag_path}: {magic}"

        # Bag header
        (hlen,) = struct.unpack("<I", bf.read(4))
        hdr = _parse_header_fields(bf.read(hlen))
        (dlen,) = struct.unpack("<I", bf.read(4))
        bf.read(dlen)

        op = struct.unpack("<B", hdr["op"])[0]
        conn_count = struct.unpack("<I", hdr["conn_count"])[0]
        chunk_count = struct.unpack("<I", hdr["chunk_count"])[0]
        assert op == 0x03, f"Expected bag header op 0x03, got {op}"
        assert conn_count == 1, f"Expected strictly 1 connection, got {conn_count}"
        assert chunk_count == 1, f"Expected 1 chunk, got {chunk_count}"

        # Chunk record
        (chlen,) = struct.unpack("<I", bf.read(4))
        chdr = _parse_header_fields(bf.read(chlen))
        (cdlen,) = struct.unpack("<I", bf.read(4))
        chunk_data = bf.read(cdlen)
        assert struct.unpack("<B", chdr["op"])[0] == 0x05

        # Parse records inside chunk
        pos = 0
        topics = set()
        msg_count = 0
        while pos < len(chunk_data):
            (rhl,) = struct.unpack_from("<I", chunk_data, pos)
            pos += 4
            rhdr = _parse_header_fields(chunk_data[pos : pos + rhl])
            pos += rhl
            (rdl,) = struct.unpack_from("<I", chunk_data, pos)
            pos += 4
            rdata = chunk_data[pos : pos + rdl]
            pos += rdl

            rop = struct.unpack("<B", rhdr["op"])[0]
            if rop == 0x07:  # Connection
                cfields = _parse_header_fields(rdata)
                topic = cfields["topic"].decode("ascii")
                mtype = cfields["type"].decode("ascii")
                topics.add((topic, mtype))
            elif rop == 0x02:  # MessageData
                sec, nsec = struct.unpack("<II", rhdr["time"])
                assert 1000 <= sec < 2000, f"Non-synthetic timestamp {sec} in {bag_path}"
                # Check PointCloud2 Header frame_id
                seq, hsec, hnsec, fid_len = struct.unpack_from("<IIII", rdata, 0)
                frame_id = rdata[16 : 16 + fid_len].decode("utf-8")
                assert frame_id == "anomaloid_lidar", f"Unexpected frame_id {frame_id}"
                msg_count += 1

        assert topics == {("/points_raw", "sensor_msgs/PointCloud2")}, f"Unexpected topics: {topics}"
        assert msg_count > 0, f"Zero messages in {bag_path}"
        return msg_count


def pass3_rosbag_binary_audit():
    print("[Pass 3] Deep-inspecting binary ROS 1 v2.0 .bag files...")
    bags_dir = os.path.join(BASE_DIR, "data", "bags")
    bag_files = sorted(f for f in os.listdir(bags_dir) if f.endswith(".bag"))
    assert len(bag_files) >= 14, f"Expected >= 14 bags, found {len(bag_files)}"
    total_msgs = 0
    for fn in bag_files:
        cnt = _inspect_bag(os.path.join(bags_dir, fn))
        total_msgs += cnt
    print(f"  ✓ Pass 3 PASSED ({len(bag_files)} ROS bags verified, {total_msgs} PointCloud2 msgs, strictly /points_raw only)")


def main():
    print("=" * 68)
    print("  TRIPLE-CHECK ANONYMISATION & ROS BAG INTEGRITY AUDIT")
    print("=" * 68)
    pass1_full_tree_scan()
    pass2_json_schema_audit()
    pass3_rosbag_binary_audit()
    print("=" * 68)
    print("  ALL 3 ANONYMISATION CHECKS PASSED — SAFE FOR PUBLIC RELEASE")
    print("=" * 68)


if __name__ == "__main__":
    main()
