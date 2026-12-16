#!/usr/bin/env python3
"""
Anomaloid Encyclopedia Server
=============================
Lightweight zero-dependency HTTP server for the Anomaloid Field Guide &
3D Point-Cloud Encounter Lab.

Default port: 8090.

Endpoints:
  GET  /                        -> web/index.html
  GET  /data/clips/<id>.json    -> 10 Hz point-cloud encounter clip
  GET  /api/encyclopedia        -> full species + encounters JSON
  POST /api/species             -> create a new Anomaloid species entry
  POST /api/encounters          -> log a new wild Anomaloid encounter
  PATCH /api/encounters/<id>    -> reclassify or annotate an encounter
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
DATA_DIR = os.path.join(BASE_DIR, "data")
ENCYCLOPEDIA_PATH = os.path.join(DATA_DIR, "encyclopedia.json")


def load_encyclopedia():
    if not os.path.isfile(ENCYCLOPEDIA_PATH):
        return {"generated_at": "", "total_encounters": 0, "species": [], "encounters": []}
    with open(ENCYCLOPEDIA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_encyclopedia(data):
    data["total_encounters"] = len(data.get("encounters", []))
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(ENCYCLOPEDIA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or f"species-{int(datetime.now().timestamp())}"


class AnomaloidHandler(SimpleHTTPRequestHandler):
    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/encyclopedia":
            self._send_json(load_encyclopedia())
            return

        if path == "/" or path == "/index.html":
            return self._serve_file(os.path.join(WEB_DIR, "index.html"), "text/html; charset=utf-8")

        if path.startswith("/data/"):
            rel = path[len("/data/"):].lstrip("/")
            target = os.path.normpath(os.path.join(DATA_DIR, rel))
            if target.startswith(DATA_DIR) and os.path.isfile(target):
                if target.endswith(".bag"):
                    return self._serve_file(target, "application/octet-stream")
                return self._serve_file(target, "application/json; charset=utf-8")
            self.send_error(404, "Clip or data file not found")
            return

        rel_web = path.lstrip("/")
        target_web = os.path.normpath(os.path.join(WEB_DIR, rel_web))
        if target_web.startswith(WEB_DIR) and os.path.isfile(target_web):
            ctype = self.guess_type(target_web)
            return self._serve_file(target_web, ctype)

        self.send_error(404, "Not Found")

    def _serve_file(self, filepath, content_type):
        with open(filepath, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as e:
            self._send_json({"error": f"Invalid JSON: {e}"}, status=400)
            return

        if path == "/api/species":
            name = (body.get("name") or "").strip()
            if not name:
                self._send_json({"error": "Species name is required"}, status=400)
                return
            data = load_encyclopedia()
            sid = slugify(name)
            if any(s["id"] == sid for s in data["species"]):
                sid = f"{sid}-{len(data['species']) + 1}"
            next_code = f"FILE-ANM-{len(data['species']) + 1:02d}"
            entry = {
                "id": sid,
                "dossier_code": (body.get("dossier_code") or next_code).strip(),
                "confidence_level": (body.get("confidence_level") or "PROVISIONAL (Field Report)").strip(),
                "name": name,
                "scientific_name": (body.get("scientific_name") or f"Anomaloides {sid.replace('-', ' ')}").strip(),
                "tagline": (body.get("tagline") or "Field-logged Anomaloid specimen.").strip(),
                "size_class": body.get("size_class", "Medium"),
                "speed_class": body.get("speed_class", "Slow"),
                "behavior_class": body.get("behavior_class", "Stays"),
                "threat_level": body.get("threat_level", "MEDIUM"),
                "accent_color": body.get("accent_color", "#38bdf8"),
                "description": (body.get("description") or "").strip(),
                "behavior_hypothesis": (body.get("behavior_hypothesis") or "").strip(),
                "origin_hypothesis": (body.get("origin_hypothesis") or "").strip(),
                "threat_assessment": (body.get("threat_assessment") or "").strip(),
                "field_notes": (body.get("field_notes") or "").strip(),
            }
            data["species"].append(entry)
            save_encyclopedia(data)
            self._send_json({"success": True, "species": entry}, status=201)
            return

        if path == "/api/encounters":
            title = (body.get("title") or "").strip()
            species_id = (body.get("species_id") or "").strip()
            if not title or not species_id:
                self._send_json({"error": "title and species_id are required"}, status=400)
                return
            data = load_encyclopedia()
            next_num = len(data["encounters"]) + 1
            enc_id = f"ENC-{next_num:03d}"
            while any(e["id"] == enc_id for e in data["encounters"]):
                next_num += 1
                enc_id = f"ENC-{next_num:03d}"

            entry = {
                "id": enc_id,
                "title": title,
                "species_id": species_id,
                "sector": (body.get("sector") or "Field Sector").strip(),
                "trigger_type": body.get("trigger_type", "Sudden Brake"),
                "severity": body.get("severity", "HIGH"),
                "duration_s": float(body.get("duration_s", 0.0)),
                "clip_duration_s": 0.0,
                "stop_duration_s": float(body.get("stop_duration_s", 0.0)),
                "v_before_kmh": float(body.get("v_before_kmh", 0.0)),
                "v_after_kmh": float(body.get("v_after_kmh", 0.0)),
                "min_acc_ms2": float(body.get("min_acc_ms2", -2.5)),
                "size_class": body.get("size_class", "Medium"),
                "speed_class": body.get("speed_class", "Slow"),
                "behavior_class": body.get("behavior_class", "Stays"),
                "metrics": {
                    "sightings": 0,
                    "dwell_s": float(body.get("stop_duration_s", 0.0)),
                    "avg_lx": float(body.get("avg_lx", 1.5)),
                    "avg_wy": float(body.get("avg_wy", 1.5)),
                    "avg_hz": float(body.get("avg_hz", 1.5)),
                    "max_pts": 0,
                    "min_dist_m": float(body.get("min_dist_m", 5.0)),
                    "world_speed_kmh": float(body.get("world_speed_kmh", 0.0)),
                    "delta_x": 0.0,
                    "delta_y": 0.0,
                    "stop_dur": float(body.get("stop_duration_s", 0.0)),
                },
                "clip_path": None,
                "bag_path": None,
                "clip_frame_count": 0,
                "field_notes": (body.get("field_notes") or "").strip(),
            }
            data["encounters"].insert(0, entry)
            save_encyclopedia(data)
            self._send_json({"success": True, "encounter": entry}, status=201)
            return

        self.send_error(404, "Endpoint not found")

    def do_PATCH(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if not path.startswith("/api/encounters/"):
            self.send_error(404, "Endpoint not found")
            return

        enc_id = path[len("/api/encounters/"):].strip("/")
        try:
            body = self._read_json_body()
        except Exception as e:
            self._send_json({"error": f"Invalid JSON: {e}"}, status=400)
            return

        data = load_encyclopedia()
        target = next((e for e in data["encounters"] if e["id"] == enc_id), None)
        if not target:
            self._send_json({"error": f"Encounter {enc_id} not found"}, status=404)
            return

        for field in ("species_id", "title", "size_class", "speed_class", "behavior_class", "severity", "field_notes"):
            if field in body and body[field] is not None:
                target[field] = body[field]

        save_encyclopedia(data)
        self._send_json({"success": True, "encounter": target}, status=200)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
    server = HTTPServer(("127.0.0.1", port), AnomaloidHandler)
    print(f"[Anomaloids] Encyclopedia & Point-Cloud Lab running at http://127.0.0.1:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Anomaloids] Server stopped.")


if __name__ == "__main__":
    main()
