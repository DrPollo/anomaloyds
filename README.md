# The Anomaloid Encyclopedia

A provisional field compendium, 3D point-cloud reconstruction archive, and anonymised ROS 1 bag dataset of **"Anomaloids"** — unclassified LiDAR point-cloud intrusions that trigger abrupt braking or prolonged standstills in autonomous shuttles.

## Privacy & Full Anonymisation

This public repository contains **zero original source recordings** and **zero re-identifying metadata**:
- **PointCloud-Only ROS 1 Bags (`data/bags/ENC-001.bag` .. `ENC-014.bag`)**: Reconstructed ROS 1 v2.0 bags containing **strictly a single topic**: `/points_raw` (`sensor_msgs/PointCloud2`, `frame_id: anomaloid_lidar`) with synthetic timestamps starting at `1000.0 s` (10 Hz). Zero location, odometry, transform, vehicle-bus, or diagnostic topics.
- **Anonymised Clips & Encyclopedia (`data/encyclopedia.json`, `data/clips/`, `data/reconstructions/`)**: All geographic coordinates, waypoints, compass headings, real timestamps, and source deployment identifiers have been stripped.
- **Automated Audit (`scripts/audit_anonymisation.py`)**: Triple-checks every file (including binary ROS bag records) for leaked identifiers, forbidden JSON keys, or non-pointcloud topics.

## Features

1. **Illustrated Encyclopedia & Field Dossiers (`web/`)**:
   - Editorial compendium layout with sticky Table of Contents, **Specimen Plates** preview gallery, and Roman-numeral **Entries I–V** (*Colossus Lurker*, *Apex Dasher*, *Micro-Bolter*, *Pebble Lingerer*, *Phantom Wisp*).
   - Each entry documents observed point-cloud signature, **Behavioral Hypothesis**, **Proposed Origin**, **Risk & Operational Guidance**, and **Archivist's Note**.
2. **Rotatable 3D Specimen Reconstructions (`data/reconstructions/`)**:
   - Multi-frame accumulated LiDAR reconstructions with sculpted volumetric voxel shells, raw empirical points, wireframe envelopes, and zoom-locked 360° turntable rotation.
3. **Documented Field Encounters & Inline 3D Observation Plates**:
   - Each encounter includes telemetry metrics, field notes, an inline zoom-locked 3D point-cloud clip player with `.webm` export, and a direct download link for its anonymised pointcloud-only `.bag` file.

## Quick Start

```bash
# Run the triple-check anonymisation audit
python3 scripts/audit_anonymisation.py

# Launch the Encyclopedia server (default port 8090)
python3 server.py
```

Then open [http://127.0.0.1:8090/](http://127.0.0.1:8090/) in your browser.
