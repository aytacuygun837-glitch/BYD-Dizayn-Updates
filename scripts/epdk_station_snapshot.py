#!/usr/bin/env python3
"""Fetch and validate an EPDK public-station snapshot before publication."""
import argparse
import datetime as dt
import json
import math
import os
import tempfile
import urllib.request

URL = "https://apigateway.epdk.gov.tr/sarjIstasyonlari/"


def normalize(payload):
    if not isinstance(payload, dict) or payload.get("statusCode") != 200:
        raise ValueError("EPDK did not report a successful response")
    rows = payload.get("data")
    if not isinstance(rows, list) or payload.get("numRows") != len(rows):
        raise ValueError("EPDK station count does not match response")
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or row.get("hizmetSekli") != "HALKA_ACIK":
            continue
        sid = str(row.get("sarjIstasyonuNo") or "").strip()
        try:
            lat, lon = float(row.get("enlem")), float(row.get("boylam"))
        except (TypeError, ValueError):
            continue
        if not sid or sid in seen or not math.isfinite(lat) or not math.isfinite(lon) or not (35.5 <= lat <= 42.5 and 25.5 <= lon <= 45.5):
            continue
        sockets = []
        for socket in row.get("soketler") or []:
            if not isinstance(socket, dict):
                continue
            kind = str(socket.get("soketTuru") or "").upper()
            if kind not in ("DC_CCS", "DC_CHADEMO", "AC_TYPE2"):
                continue
            try:
                power = float(str(socket.get("soketGucu") or "").replace(",", "."))
            except ValueError:
                continue
            if math.isfinite(power) and 0 < power <= 1000:
                sockets.append({"type": kind, "power_kw": power})
        if not sockets:
            continue
        seen.add(sid)
        out.append({"id": sid, "name": str(row.get("sarjIstasyonuAdi") or "").strip(),
                    "operator": str(row.get("marka") or row.get("sarjAgiIsletmecisiUnvan") or "").strip(),
                    "address": str(row.get("adres") or "").strip(), "lat": lat, "lon": lon,
                    "sockets": sockets})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="Existing response JSON for offline testing")
    ap.add_argument("--out", required=True)
    ap.add_argument("--minimum", type=int, default=5000)
    args = ap.parse_args()
    if args.input:
        with open(args.input, encoding="utf-8") as f:
            payload = json.load(f)
    else:
        req = urllib.request.Request(URL, data=b"{}", method="GET", headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "OTOVIA station snapshot/1.0"})
        with urllib.request.urlopen(req, timeout=180) as response:
            payload = json.load(response)
    stations = normalize(payload)
    if len(stations) < args.minimum:
        raise SystemExit("Incomplete station response; old snapshot left unchanged")
    result = {"version": 1, "source": "EPDK", "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(), "retrieved_epoch": int(dt.datetime.now(dt.timezone.utc).timestamp()), "count": len(stations), "stations": stations}
    target = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".epdk-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("Validated public stations:", len(stations))


if __name__ == "__main__":
    main()
