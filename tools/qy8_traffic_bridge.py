#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CARWINGS `it-m_gw10/` HTTP traffic bridge for Clarion QY8xxx head units.

Implements:
- `application/x-carwings-nz` zlib + CRC32 + `resume_id:` wire codec matching
  `developerfromjokela/opencarwings` (`tculink/carwings_proto/databuffer.py`).
- QY8 `TR` (`0x0611 REQLRS` / `0x0612 BLKLRS`) binary response encoder and
  reference parser matching `NK2:Telema.exe` (`G218ENNI.120`) at `0x000b23b8`
  (payload ring buffer cap `0x20000` bytes at `0x000b804c`).
- Pluggable Portugal live traffic providers:
  - `synthetic`: deterministic Lisbon/Porto test incidents (offline/emulator).
  - `lisbon-open`: public `dados.gov.pt` / Lisbon `Condicionamentos de Trânsito`
    CSV feed (HTTP 200, no auth).
  - `tomtom`: optional TomTom Traffic v5 Incidents REST API (requires user key
    via `--tomtom-key` or `TOMTOM_API_KEY`).
- HTTP server on `POST /WARCondelivbas/it-m_gw10/` handling `AP` and `TR`,
  optional `--upstream` proxy for `CP`/`DJ`/`PI`/`GLS`, plus `GET /health` and
  `GET /incidents.json`.

Note: Waze Live Map GeoRSS returned HTTP 403 (bot-gated) in Q3.2 and is
intentionally not implemented or bypassed.
"""

from __future__ import annotations

import argparse
import binascii
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
import struct
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from xml.dom import minidom
import zlib

CONTENT_TYPE = "application/x-carwings-nz"
GATEWAY_PATH = "/WARCondelivbas/it-m_gw10/"
DEFAULT_RESUME_ID = b"\x01" * 20
CMD_REQLRS = 0x0611
CMD_BLKLRS = 0x0612
MAX_TRF_PAYLOAD = 0x20000  # 131,072-byte ring buffer in Telema.exe 0x000b804c
DEFAULT_LISBON_CSV_URL = (
    "https://coiapp2.cm-lisboa.pt/file/datahub/"
    "950792bf-6f72-4bb2-b725-652c1619175a"
)
DEFAULT_PORTUGAL_BBOX = (-9.6, 36.9, -6.1, 42.2)  # lon_min, lat_min, lon_max, lat_max


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TrafficIncident:
    incident_id: str
    source: str
    severity: int  # 0=unknown, 1=minor, 2=moderate, 3=major, 4=closure
    category: str
    road: str
    description: str
    lat: float
    lon: float
    updated_at: str


# ---------------------------------------------------------------------------
# CARWINGS wire codec (matching opencarwings databuffer.py)
# ---------------------------------------------------------------------------

def crc32_carwings(data: bytes) -> bytes:
    return struct.pack(">I", binascii.crc32(data) & 0xFFFFFFFF)


def decompress_body(body: bytes) -> bytes:
    """Decompress a raw CARWINGS request body (no `resume_id:` prefix)."""
    if len(body) < 12:
        raise ValueError(f"CARWINGS body too short: {len(body)} bytes")
    decomp_size, comp_size = struct.unpack_from(">II", body, 0)
    if len(body) < 12 + comp_size:
        raise ValueError(
            f"Truncated CARWINGS body: need {12 + comp_size}, got {len(body)}"
        )
    payload_end = 8 + comp_size
    expected_crc = body[payload_end:payload_end + 4]
    actual_crc = crc32_carwings(body[:payload_end])
    if actual_crc != expected_crc:
        raise ValueError(
            f"CRC32 mismatch: expected {expected_crc.hex()}, got {actual_crc.hex()}"
        )
    comp_data = body[8:payload_end]
    decomp_data = zlib.decompress(comp_data)
    if len(decomp_data) != decomp_size:
        raise ValueError(
            f"Decompressed size mismatch: expected {decomp_size}, got {len(decomp_data)}"
        )
    return decomp_data


def compress_carwings(binary_data: bytes, resume_id: bytes = DEFAULT_RESUME_ID) -> bytes:
    """Compress a CARWINGS response packet with `resume_id:` + 20-byte ID."""
    if len(resume_id) != 20:
        raise ValueError(f"resume_id must be 20 bytes, got {len(resume_id)}")
    comp_data = zlib.compress(binary_data, 6)
    inner = struct.pack(">II", len(binary_data), len(comp_data)) + comp_data
    inner += crc32_carwings(inner)
    return b"resume_id:" + resume_id + inner


def strip_resume_id(body: bytes) -> tuple[bytes, bytes]:
    """Strip `resume_id:` + 20-byte ID prefix from a response packet."""
    if not body.startswith(b"resume_id:") or len(body) < 30:
        raise ValueError("Missing or truncated resume_id: prefix")
    return body[10:30], body[30:]


def _read_name_and_u16_size(data: bytes, start: int) -> tuple[str, int, int]:
    """Request-side header entry: ASCII name + b'\\x00\\x00\\x00' + u16be size."""
    idx = data.find(b"\x00\x00\x00", start)
    if idx < 0 or idx + 5 > len(data):
        raise ValueError("Malformed CARWINGS request file entry")
    name = data[start:idx].decode("ascii")
    size = struct.unpack_from(">H", data, idx + 3)[0]
    return name, size, idx + 5


def parse_request_files(data: bytes) -> list[dict]:
    """Parse an uncompressed CARWINGS request file packet (`u16be` sizes)."""
    if len(data) < 8:
        raise ValueError("File packet too short")
    file_count, body_size = struct.unpack_from(">II", data, 0)
    body = data[8:]
    if len(body) != body_size:
        raise ValueError(f"Body size mismatch: expected {body_size}, got {len(body)}")
    off = 0
    meta: list[tuple[str, int]] = []
    for _ in range(file_count):
        name, size, off = _read_name_and_u16_size(body, off)
        meta.append((name, size))
    files = []
    for name, size in meta:
        if off + size > len(body):
            raise ValueError(f"Truncated payload for {name}")
        files.append({"name": name, "size": size, "content": body[off:off + size]})
        off += size
    return files


def construct_request_packet(files: list[tuple[str, bytes]]) -> bytes:
    """Build a request-style file packet (`name + \\x00\\x00\\x00 + u16be`)."""
    table = bytearray()
    payload = bytearray()
    for name, content in files:
        if len(content) > 0xFFFF:
            raise ValueError(f"Request file {name} exceeds u16 size limit")
        table += name.encode("ascii") + b"\x00\x00\x00" + struct.pack(">H", len(content))
        payload += content
    body = bytes(table + payload)
    return struct.pack(">II", len(files), len(body)) + body


def construct_response_packet(files: list[tuple[str, bytes]]) -> bytes:
    """Build a response-style file packet (`name + \\x00 + u32be`)."""
    table = bytearray()
    payload = bytearray()
    for name, content in files:
        table += name.encode("ascii") + b"\x00" + struct.pack(">I", len(content))
        payload += content
    body = bytes(table + payload)
    return struct.pack(">II", len(files), len(body)) + body


def parse_response_files(data: bytes) -> list[dict]:
    """Parse an uncompressed CARWINGS response file packet (`u32be` sizes)."""
    if len(data) < 8:
        raise ValueError("Response packet too short")
    file_count, body_size = struct.unpack_from(">II", data, 0)
    body = data[8:]
    if len(body) != body_size:
        raise ValueError(f"Body size mismatch: expected {body_size}, got {len(body)}")
    off = 0
    meta: list[tuple[str, int]] = []
    for _ in range(file_count):
        nul = body.find(b"\x00", off)
        if nul < 0 or nul + 5 > len(body):
            raise ValueError("Malformed CARWINGS response file entry")
        name = body[off:nul].decode("ascii")
        size = struct.unpack_from(">I", body, nul + 1)[0]
        meta.append((name, size))
        off = nul + 5
    files = []
    for name, size in meta:
        if off + size > len(body):
            raise ValueError(f"Truncated response payload for {name}")
        files.append({"name": name, "size": size, "content": body[off:off + size]})
        off += size
    return files


def create_xml_bytes(root: ET.Element) -> bytes:
    rough = ET.tostring(root, encoding="utf-8")
    pretty = minidom.parseString(rough).toprettyxml(indent="")
    xml_decl = '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
    return (xml_decl + pretty.split("\n", 1)[1]).encode("utf-8")


def parse_carwings_xml(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes.decode("utf-8"))
    out: dict = {
        "version": root.get("version"),
        "app_name": None,
        "cmd_id": None,
        "authentication": None,
        "coords": None,
    }
    aut = root.find("aut_inf")
    if aut is not None:
        out["authentication"] = dict(aut.attrib)
    srv = root.find("srv_inf")
    if srv is not None:
        app = srv.find("app")
        if app is not None:
            out["app_name"] = app.get("name")
            req = app.find("req_data")
            if req is not None:
                out["cmd_id"] = req.get("id")
    bs = root.find("bs_inf")
    if bs is not None:
        vcl = bs.find("vcl")
        if vcl is not None:
            crd = vcl.find("crd")
            if crd is not None:
                out["coords"] = dict(crd.attrib)
    return out


# ---------------------------------------------------------------------------
# QY8 TR (0x0611 REQLRS / 0x0612 BLKLRS) binary codec (Telema.exe 0x000b23b8)
# ---------------------------------------------------------------------------

def encode_trf_response(
    cmd_id: int,
    payload: bytes,
    *,
    prefix: bytes = b"\x00" * 7,
    skip_entries: list[bytes] | None = None,
    flag0: int = 0,
    flag1: int = 0,
    val2: int = 0,
    byte_c: int = 0,
    byte_d: int = 0,
    byte_e: int = 0,
) -> bytes:
    """Encode a `0x0611`/`0x0612` binary block matching `Telema.exe` `0x000b23b8`."""
    if cmd_id not in (CMD_REQLRS, CMD_BLKLRS):
        raise ValueError(f"Unsupported TR command ID: 0x{cmd_id:04x}")
    if len(prefix) != 7:
        raise ValueError(f"TR header prefix must be 7 bytes, got {len(prefix)}")
    if len(payload) > MAX_TRF_PAYLOAD:
        raise ValueError(
            f"TR payload {len(payload)} exceeds Telema ring buffer {MAX_TRF_PAYLOAD}"
        )
    skips = skip_entries or []
    for entry in skips:
        if len(entry) != 4:
            raise ValueError("Each skip entry must be exactly 4 bytes")
    buf = bytearray()
    buf += prefix
    buf += struct.pack(">H", len(skips))
    for entry in skips:
        buf += entry
    buf += struct.pack(">HBBIIBB", cmd_id, flag0, flag1, len(payload), val2, byte_c, byte_d)
    if cmd_id == CMD_REQLRS:
        buf += struct.pack(">B", byte_e)
    buf += payload
    return bytes(buf)


def decode_trf_response(data: bytes) -> dict:
    """Reference parser faithfully matching `Telema.exe` `0x000b23b8`."""
    if len(data) < 9:
        raise ValueError(f"TR frame too short: {len(data)} bytes")
    prefix = data[:7]
    skip_count = struct.unpack_from(">H", data, 7)[0]
    pos = 9 + skip_count * 4
    min_hdr = 14
    if len(data) < pos + min_hdr:
        raise ValueError(f"TR frame truncated before command header at offset {pos}")
    cmd_id, flag0, flag1, payload_len, val2, byte_c, byte_d = struct.unpack_from(
        ">HBBIIBB", data, pos
    )
    pos += 14
    byte_e = None
    if cmd_id == CMD_REQLRS:
        if len(data) < pos + 1:
            raise ValueError("TR 0x0611 frame missing byte_e")
        byte_e = data[pos]
        pos += 1
    elif cmd_id != CMD_BLKLRS:
        raise ValueError(f"Unexpected TR command ID: 0x{cmd_id:04x}")
    if payload_len > MAX_TRF_PAYLOAD:
        raise ValueError(
            f"TR payload_len {payload_len} exceeds Telema ring buffer {MAX_TRF_PAYLOAD}"
        )
    if len(data) < pos + payload_len:
        raise ValueError(
            f"TR payload truncated: expected {payload_len}, got {len(data) - pos}"
        )
    return {
        "prefix": prefix,
        "skip_count": skip_count,
        "cmd_id": cmd_id,
        "flag0": flag0,
        "flag1": flag1,
        "payload_len": payload_len,
        "val2": val2,
        "byte_c": byte_c,
        "byte_d": byte_d,
        "byte_e": byte_e,
        "payload": data[pos:pos + payload_len],
    }


def serialize_incidents_payload(incidents: list[TrafficIncident]) -> bytes:
    """Serialize normalized incidents into a compact UTF-8 JSON staging payload.

    NOTE: Exact inner Zenrin/VICS/TMC binary encoding consumed by
    `CWS_Trf_recvProc` (`0x000b804c`) is marked UNKNOWN in Q3.2 pending live
    capture from a real head unit or `leaf-hu-emulator master` (`tcu-netdev`).
    This bridge encodes a deterministic, size-bounded payload carrying all
    normalized incidents so the `0x0611`/`0x0612` framing is ready end-to-end.
    """
    doc = {
        "schema": "qy8-tr-staging-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(incidents),
        "incidents": [asdict(i) for i in incidents],
    }
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_TRF_PAYLOAD:
        # Trim oldest/lowest-severity tail cleanly rather than overflowing ring buffer
        trimmed = list(incidents)
        while trimmed and len(raw) > MAX_TRF_PAYLOAD:
            trimmed.pop()
            doc["count"] = len(trimmed)
            doc["incidents"] = [asdict(i) for i in trimmed]
            raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return raw


# ---------------------------------------------------------------------------
# Pluggable Portugal traffic providers
# ---------------------------------------------------------------------------

def get_synthetic_incidents() -> list[TrafficIncident]:
    now = datetime.now(timezone.utc).isoformat()
    return [
        TrafficIncident(
            incident_id="syn-pt-001",
            source="synthetic",
            severity=3,
            category="congestion",
            road="IC19",
            description="Slow traffic eastbound near Cacém (synthetic test)",
            lat=38.7689,
            lon=-9.3008,
            updated_at=now,
        ),
        TrafficIncident(
            incident_id="syn-pt-002",
            source="synthetic",
            severity=2,
            category="roadworks",
            road="Ponte 25 de Abril (A2)",
            description="Right lane closure northbound (synthetic test)",
            lat=38.6897,
            lon=-9.1771,
            updated_at=now,
        ),
        TrafficIncident(
            incident_id="syn-pt-003",
            source="synthetic",
            severity=2,
            category="incident",
            road="VCI (A20)",
            description="Queueing near Nó do Freixo, Porto (synthetic test)",
            lat=41.1489,
            lon=-8.5734,
            updated_at=now,
        ),
    ]


def _pick_col(row: dict[str, str], candidates: tuple[str, ...]) -> str:
    lower = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for cand in candidates:
        if cand in lower and lower[cand]:
            return lower[cand]
    return ""


def _extract_geojson_latlon(raw_pos: str) -> tuple[float, float]:
    if not raw_pos:
        return 38.7223, -9.1393
    try:
        geom = json.loads(raw_pos)
    except (ValueError, TypeError):
        return 38.7223, -9.1393

    def first_pair(obj) -> tuple[float, float] | None:
        if isinstance(obj, dict):
            if "coordinates" in obj:
                return first_pair(obj["coordinates"])
            if "geometries" in obj and obj["geometries"]:
                return first_pair(obj["geometries"][0])
        elif isinstance(obj, list) and obj:
            if (
                len(obj) >= 2
                and isinstance(obj[0], (int, float))
                and isinstance(obj[1], (int, float))
            ):
                return float(obj[1]), float(obj[0])  # GeoJSON is [lon, lat]
            return first_pair(obj[0])
        return None

    pair = first_pair(geom)
    return pair if pair is not None else (38.7223, -9.1393)


def parse_lisbon_csv(text: str, limit: int = 200) -> list[TrafficIncident]:
    """Parse Lisbon open-data `Condicionamentos de Trânsito` CSV text."""
    now = datetime.now(timezone.utc).isoformat()
    sample = text[:2048]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    out: list[TrafficIncident] = []
    for idx, row in enumerate(reader):
        if len(out) >= limit:
            break
        road = _pick_col(
            row,
            ("morada", "local", "via", "arruamento", "street", "road", "nome"),
        )
        motivo = _pick_col(
            row,
            ("motivo", "descricao", "descrição", "observacoes", "observações", "description", "tipo"),
        )
        restricao = _pick_col(row, ("restricao_circulacao", "impacto"))
        desc = f"{motivo} ({restricao})" if motivo and restricao else (motivo or restricao)
        inc_id = (
            _pick_col(row, ("entity_id", "id", "objectid", "codigo", "código"))
            or f"cml-{idx + 1}"
        )
        lat_s = _pick_col(row, ("lat", "latitude", "y"))
        lon_s = _pick_col(row, ("lon", "lng", "longitude", "x"))
        if lat_s and lon_s:
            try:
                lat = float(lat_s.replace(",", "."))
                lon = float(lon_s.replace(",", "."))
            except ValueError:
                lat, lon = 38.7223, -9.1393
        else:
            lat, lon = _extract_geojson_latlon(_pick_col(row, ("position", "geojson")))
        if not road and not desc:
            continue
        desc_l = desc.lower()
        severity = 4 if "corte" in desc_l or "encerr" in desc_l else 2
        out.append(
            TrafficIncident(
                incident_id=inc_id,
                source="lisbon-open",
                severity=severity,
                category="roadworks",
                road=road or "Lisboa",
                description=desc or "Condicionamento de trânsito",
                lat=lat,
                lon=lon,
                updated_at=now,
            )
        )
    return out


def fetch_lisbon_open(url: str = DEFAULT_LISBON_CSV_URL, timeout: float = 15.0) -> list[TrafficIncident]:
    req = urllib.request.Request(url, headers={"User-Agent": "OSM2Leaf-QY8-Bridge/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return parse_lisbon_csv(text)


def parse_tomtom_json(data: dict) -> list[TrafficIncident]:
    """Parse TomTom Traffic Incidents v5 JSON response."""
    now = datetime.now(timezone.utc).isoformat()
    out: list[TrafficIncident] = []
    for idx, feat in enumerate(data.get("incidents", [])):
        props = feat.get("properties", {})
        geom = feat.get("geometry", {})
        coords = geom.get("coordinates") or []
        lon, lat = 0.0, 0.0
        if geom.get("type") == "Point" and len(coords) >= 2:
            lon, lat = float(coords[0]), float(coords[1])
        elif geom.get("type") == "LineString" and coords and len(coords[0]) >= 2:
            lon, lat = float(coords[0][0]), float(coords[0][1])
        events = props.get("events") or []
        desc = events[0].get("description", "") if events else ""
        road_nums = props.get("roadNumbers") or []
        road = ", ".join(road_nums) if road_nums else props.get("from", "Portugal")
        mag = int(props.get("magnitudeOfDelay", 0) or 0)
        severity = max(0, min(4, mag))
        inc_id = str(props.get("id", f"tt-{idx + 1}"))
        out.append(
            TrafficIncident(
                incident_id=inc_id,
                source="tomtom",
                severity=severity,
                category=str(props.get("iconCategory", "incident")),
                road=str(road),
                description=str(desc or "Traffic incident"),
                lat=lat,
                lon=lon,
                updated_at=now,
            )
        )
    return out


def fetch_tomtom(
    api_key: str,
    bbox: tuple[float, float, float, float] = DEFAULT_PORTUGAL_BBOX,
    timeout: float = 15.0,
) -> list[TrafficIncident]:
    if not api_key:
        raise ValueError("TomTom API key required (--tomtom-key or TOMTOM_API_KEY)")
    lon_min, lat_min, lon_max, lat_max = bbox
    params = urllib.parse.urlencode({
        "key": api_key,
        "bbox": f"{lon_min},{lat_min},{lon_max},{lat_max}",
        "fields": "{incidents{type,geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,events{description},from,roadNumbers}}}",
        "language": "pt-PT",
    })
    url = f"https://api.tomtom.com/traffic/services/5/incidentDetails?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "OSM2Leaf-QY8-Bridge/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return parse_tomtom_json(payload)


def load_incidents(
    provider: str,
    *,
    tomtom_key: str = "",
    lisbon_url: str = DEFAULT_LISBON_CSV_URL,
) -> list[TrafficIncident]:
    if provider == "synthetic":
        return get_synthetic_incidents()
    if provider == "lisbon-open":
        return fetch_lisbon_open(lisbon_url)
    if provider == "tomtom":
        return fetch_tomtom(tomtom_key)
    raise ValueError(f"Unknown provider: {provider}")


# ---------------------------------------------------------------------------
# Protocol handlers (`AP` and `TR`)
# ---------------------------------------------------------------------------

def handle_ap_request() -> bytes:
    root = ET.Element("carwings", version="2.2")
    ET.SubElement(root, "aut_inf", {"sts": "ok"})
    srv = ET.SubElement(root, "srv_inf")
    app = ET.SubElement(srv, "app", {"name": "AP"})
    ET.SubElement(app, "send_data", {"id_type": "file", "id": "AUTHRESULT.001"})
    op = ET.SubElement(root, "op_inf")
    ET.SubElement(op, "timing", {"req": "normal"})
    ET.SubElement(
        op,
        "tinf_cnd",
        {
            "auto_cm": "1",
            "cm_intrvl": "300",
            "probe": "0",
            "vics": "1",
            "dynmc_cal": "1",
            "sts_inf": "0",
        },
    )
    auth_result = bytes.fromhex("000000000000000000010f01")
    files = [
        ("response.xml", create_xml_bytes(root)),
        ("AUTHRESULT.001", auth_result),
    ]
    return compress_carwings(construct_response_packet(files))


def handle_tr_request(
    parsed_xml: dict,
    incidents: list[TrafficIncident],
    *,
    cmd_id: int | None = None,
) -> bytes:
    if cmd_id is None:
        raw_id = (parsed_xml.get("cmd_id") or "").upper()
        cmd_id = CMD_BLKLRS if "BLKLRS" in raw_id or "612" in raw_id else CMD_REQLRS
    tag = "REQLRS" if cmd_id == CMD_REQLRS else "BLKLRS"
    fname = f"{cmd_id:03x}{tag}.DAT"
    trf_payload = serialize_incidents_payload(incidents)
    trf_frame = encode_trf_response(cmd_id, trf_payload, byte_c=1, byte_d=len(incidents) & 0xFF)
    root = ET.Element("carwings", version="2.2")
    ET.SubElement(root, "aut_inf", {"sts": "ok"})
    srv = ET.SubElement(root, "srv_inf")
    app = ET.SubElement(srv, "app", {"name": "TR"})
    ET.SubElement(app, "send_data", {"id_type": "file", "id": fname})
    op = ET.SubElement(root, "op_inf")
    ET.SubElement(op, "timing", {"req": "normal"})
    files = [
        ("response.xml", create_xml_bytes(root)),
        (fname, trf_frame),
    ]
    return compress_carwings(construct_response_packet(files))


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

class BridgeState:
    def __init__(
        self,
        provider: str,
        tomtom_key: str = "",
        upstream: str = "",
        lisbon_url: str = DEFAULT_LISBON_CSV_URL,
    ) -> None:
        self.provider = provider
        self.tomtom_key = tomtom_key
        self.upstream = upstream.rstrip("/")
        self.lisbon_url = lisbon_url
        self._lock = threading.Lock()
        self.requests_seen = 0
        self.last_incidents: list[TrafficIncident] = (
            get_synthetic_incidents() if provider == "synthetic" else []
        )

    def refresh_incidents(self) -> list[TrafficIncident]:
        try:
            items = load_incidents(
                self.provider,
                tomtom_key=self.tomtom_key,
                lisbon_url=self.lisbon_url,
            )
            with self._lock:
                self.last_incidents = items
            return items
        except (urllib.error.URLError, ValueError, OSError):
            with self._lock:
                return list(self.last_incidents)


def make_handler(state: BridgeState):
    class CarwingsBridgeHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write(f"[qy8-bridge] {fmt % args}\n")

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                body = json.dumps({
                    "ok": True,
                    "provider": state.provider,
                    "incidents": len(state.last_incidents),
                    "requests_seen": state.requests_seen,
                }).encode("utf-8")
                self._send(200, body, "application/json")
                return
            if self.path == "/incidents.json":
                items = state.refresh_incidents()
                body = json.dumps(
                    [asdict(i) for i in items], ensure_ascii=False, indent=2
                ).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
                return
            self._send(404, b"not found\n", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if not self.path.startswith(GATEWAY_PATH):
                self._send(404, b"unknown path\n", "text/plain")
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b""
            if not raw:
                self._send(400, b"empty body\n", "text/plain")
                return
            try:
                unpacked = decompress_body(raw)
                files = parse_request_files(unpacked)
                if not files or not files[0]["name"].lower().endswith(".xml"):
                    raise ValueError("First file must be XML")
                xml_info = parse_carwings_xml(files[0]["content"])
            except Exception as exc:
                self._send(400, f"bad request: {exc}\n".encode("utf-8"), "text/plain")
                return

            with state._lock:
                state.requests_seen += 1
            app_name = (xml_info.get("app_name") or "").upper()
            if app_name == "AP":
                self._send(200, handle_ap_request(), CONTENT_TYPE)
                return
            if app_name == "TR":
                items = state.refresh_incidents()
                self._send(200, handle_tr_request(xml_info, items), CONTENT_TYPE)
                return
            if state.upstream:
                url = state.upstream + self.path
                req = urllib.request.Request(
                    url,
                    data=raw,
                    headers={
                        "Content-Type": self.headers.get("Content-Type", CONTENT_TYPE),
                        "User-Agent": self.headers.get("User-Agent", "NISSAN CARWINGS"),
                    },
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=20.0) as resp:
                        self._send(resp.status, resp.read(), resp.headers.get("Content-Type", CONTENT_TYPE))
                except urllib.error.HTTPError as exc:
                    self._send(exc.code, exc.read(), "text/plain")
                return
            self._send(501, f"app {app_name!r} not configured (set --upstream)\n".encode("utf-8"), "text/plain")

    return CarwingsBridgeHandler


# ---------------------------------------------------------------------------
# Self-test suite
# ---------------------------------------------------------------------------

def run_selftest() -> int:
    passed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"FAIL {name}: {detail}")
        passed += 1

    def expect_raises(name: str, fn) -> None:
        nonlocal passed
        try:
            fn()
        except Exception:
            passed += 1
            return
        raise AssertionError(f"FAIL {name}: expected exception")

    # 1-2: Request codec round-trip (compress without resume_id)
    req_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<carwings version="2.2"><srv_inf><app name="TR">'
        b'<req_data id="611REQLRS.DAT"/></app></srv_inf></carwings>'
    )
    req_pkt = construct_request_packet([("request.xml", req_xml), ("611REQLRS.DAT", b"\x01\x06\x00\x00")])
    req_comp = zlib.compress(req_pkt, 6)
    req_wire = struct.pack(">II", len(req_pkt), len(req_comp)) + req_comp
    req_wire += crc32_carwings(req_wire)
    req_back = parse_request_files(decompress_body(req_wire))
    check("req_count", len(req_back) == 2)
    check("req_xml_roundtrip", req_back[0]["content"] == req_xml)

    # 3-4: CRC negative control & truncated body negative control
    bad_crc = bytearray(req_wire)
    bad_crc[-1] ^= 0xFF
    expect_raises("neg_bad_crc", lambda: decompress_body(bytes(bad_crc)))
    expect_raises("neg_truncated", lambda: decompress_body(req_wire[:8]))

    # 5-6: Response codec round-trip with resume_id
    resp_pkt = construct_response_packet([("response.xml", b"<ok/>"), ("DATA.BIN", b"ABCD")])
    resp_wire = compress_carwings(resp_pkt)
    rid, inner = strip_resume_id(resp_wire)
    check("resume_id_len", len(rid) == 20 and rid == DEFAULT_RESUME_ID)
    resp_files = parse_response_files(decompress_body(inner))
    check("resp_files_roundtrip", len(resp_files) == 2 and resp_files[1]["content"] == b"ABCD")

    # 7-9: TR 0x0611 / 0x0612 binary framing + skip entries
    sample_payload = serialize_incidents_payload(get_synthetic_incidents())
    frame_611 = encode_trf_response(CMD_REQLRS, sample_payload, skip_entries=[b"\x11\x22\x33\x44"], byte_e=7)
    dec_611 = decode_trf_response(frame_611)
    check("tr_611_roundtrip", dec_611["cmd_id"] == CMD_REQLRS and dec_611["skip_count"] == 1 and dec_611["byte_e"] == 7 and dec_611["payload"] == sample_payload)
    frame_612 = encode_trf_response(CMD_BLKLRS, b"XYZ")
    dec_612 = decode_trf_response(frame_612)
    check("tr_612_roundtrip", dec_612["cmd_id"] == CMD_BLKLRS and dec_612["byte_e"] is None and dec_612["payload"] == b"XYZ")
    expect_raises("neg_tr_oversize", lambda: encode_trf_response(CMD_REQLRS, b"A" * (MAX_TRF_PAYLOAD + 1)))

    # 10-12: Negative TR controls
    expect_raises("neg_tr_bad_cmd", lambda: encode_trf_response(0x0999, b""))
    expect_raises("neg_tr_truncated", lambda: decode_trf_response(frame_611[:-5]))
    expect_raises("neg_resume_id_missing", lambda: strip_resume_id(b"nope"))

    # 13-14: Provider parsers
    csv_sample = "id;arruamento;descricao;latitude;longitude\n42;Av. da Liberdade;Corte de via;38,72;-9,14\n"
    cml = parse_lisbon_csv(csv_sample)
    check("lisbon_csv_parse", len(cml) == 1 and cml[0].severity == 4 and abs(cml[0].lat - 38.72) < 1e-4)
    tt_sample = {
        "incidents": [{
            "geometry": {"type": "LineString", "coordinates": [[-9.15, 38.73], [-9.14, 38.74]]},
            "properties": {"id": "tt-9", "iconCategory": 6, "magnitudeOfDelay": 3, "roadNumbers": ["A1"], "events": [{"description": "Trânsito lento"}]},
        }]
    }
    tt = parse_tomtom_json(tt_sample)
    check("tomtom_json_parse", len(tt) == 1 and tt[0].road == "A1" and tt[0].severity == 3)

    # 15-16: Live loopback HTTP server test (AP + TR + /health)
    state = BridgeState("synthetic")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        ap_xml = b'<?xml version="1.0" encoding="UTF-8"?><carwings version="2.2"><srv_inf><app name="AP"/></srv_inf></carwings>'
        ap_pkt = construct_request_packet([("request.xml", ap_xml)])
        ap_comp = zlib.compress(ap_pkt, 6)
        ap_wire = struct.pack(">II", len(ap_pkt), len(ap_comp)) + ap_comp
        ap_wire += crc32_carwings(ap_wire)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{GATEWAY_PATH}",
            data=ap_wire,
            headers={"Content-Type": CONTENT_TYPE, "User-Agent": "NISSAN CARWINGS QY8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            ap_resp_body = resp.read()
        _, ap_inner = strip_resume_id(ap_resp_body)
        ap_files = parse_response_files(decompress_body(ap_inner))
        check("http_ap_ok", ap_files[1]["name"] == "AUTHRESULT.001" and len(ap_files[1]["content"]) == 12)

        req_tr = urllib.request.Request(
            f"http://127.0.0.1:{port}{GATEWAY_PATH}",
            data=req_wire,
            headers={"Content-Type": CONTENT_TYPE, "User-Agent": "NISSAN CARWINGS QY8"},
            method="POST",
        )
        with urllib.request.urlopen(req_tr, timeout=5) as resp:
            tr_resp_body = resp.read()
        _, tr_inner = strip_resume_id(tr_resp_body)
        tr_files = parse_response_files(decompress_body(tr_inner))
        tr_dec = decode_trf_response(tr_files[1]["content"])
        tr_json = json.loads(tr_dec["payload"].decode("utf-8"))
        check("http_tr_ok", tr_dec["cmd_id"] == CMD_REQLRS and tr_json["count"] == 3)

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        check("http_health", health["ok"] is True and health["requests_seen"] == 2)
    finally:
        httpd.shutdown()
        httpd.server_close()

    print(f"qy8_traffic_bridge selftest: {passed}/{passed} PASS")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="QY8 CARWINGS it-m_gw10 traffic bridge")
    parser.add_argument("--selftest", action="store_true", help="Run built-in unit & HTTP loopback tests")
    sub = parser.add_subparsers(dest="cmd")

    p_fetch = sub.add_parser("fetch", help="Fetch and print normalized traffic incidents")
    p_fetch.add_argument("--provider", choices=("synthetic", "lisbon-open", "tomtom"), default="synthetic")
    p_fetch.add_argument("--tomtom-key", default=os.environ.get("TOMTOM_API_KEY", ""))
    p_fetch.add_argument("--lisbon-url", default=DEFAULT_LISBON_CSV_URL)

    p_serve = sub.add_parser("serve", help="Run local HTTP CARWINGS it-m_gw10/ traffic bridge")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8080)
    p_serve.add_argument("--provider", choices=("synthetic", "lisbon-open", "tomtom"), default="synthetic")
    p_serve.add_argument("--tomtom-key", default=os.environ.get("TOMTOM_API_KEY", ""))
    p_serve.add_argument("--lisbon-url", default=DEFAULT_LISBON_CSV_URL)
    p_serve.add_argument("--upstream", default="", help="Optional OpenCARWINGS base URL for non-AP/TR apps")

    args = parser.parse_args(argv)
    if args.selftest:
        return run_selftest()
    if args.cmd == "fetch":
        items = load_incidents(args.provider, tomtom_key=args.tomtom_key, lisbon_url=args.lisbon_url)
        print(json.dumps([asdict(i) for i in items], ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "serve":
        state = BridgeState(
            args.provider,
            tomtom_key=args.tomtom_key,
            upstream=args.upstream,
            lisbon_url=args.lisbon_url,
        )
        httpd = ThreadingHTTPServer((args.host, args.port), make_handler(state))
        print(f"Serving QY8 traffic bridge on http://{args.host}:{args.port}{GATEWAY_PATH} (provider={args.provider})")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            httpd.server_close()
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
