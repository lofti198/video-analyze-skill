#!/usr/bin/env python3
"""Cut frames at given timestamps and write a markdown report.

moments.json format (list):
  [{"time": "00:03:12", "title": "short title", "note": "why it matters"}, ...]
"time" accepts hh:mm:ss, mm:ss or seconds.

Output: <out>/shots/NN_hh-mm-ss.jpg and <out>/report.md
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def to_sec(t):
    if isinstance(t, (int, float)):
        return float(t)
    parts = [float(x) for x in str(t).strip().split(":")]
    sec = 0.0
    for x in parts:
        sec = sec * 60 + x
    return sec


def hms(sec):
    sec = int(round(sec))
    return f"{sec // 3600:02}:{sec % 3600 // 60:02}:{sec % 60:02}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("media", type=Path)
    p.add_argument("moments", type=Path, help="moments.json")
    p.add_argument("--out", type=Path)
    p.add_argument("--width", type=int, default=1600, help="max frame width")
    a = p.parse_args()

    media = a.media.resolve()
    out = (a.out or media.parent / f"{media.stem}_analysis").resolve()
    shots = out / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    moments = json.loads(a.moments.read_text(encoding="utf-8"))

    lines = [f"# {media.name}", ""]
    for i, m in enumerate(moments, 1):
        sec = to_sec(m["time"])
        name = f"{i:02}_{hms(sec).replace(':', '-')}.jpg"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{sec:.3f}", "-i", str(media),
             "-frames:v", "1", "-vf", f"scale='min({a.width},iw)':-2", "-q:v", "2",
             str(shots / name)], check=True)
        print(f"[{i}/{len(moments)}] {hms(sec)} -> shots/{name}", flush=True)
        lines += [f"## {i}. [{hms(sec)}] {m.get('title', '')}", "",
                  f"![{hms(sec)}](shots/{name})", ""]
        if m.get("note"):
            lines += [m["note"], ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"REPORT={out / 'report.md'}")


if __name__ == "__main__":
    main()
