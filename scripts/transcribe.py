#!/usr/bin/env python3
"""Local timestamped transcription with faster-whisper, chunked by N minutes.

Runs fully offline on CPU once the model is in the Hugging Face cache
(~/.cache/huggingface/hub); a missing model is downloaded there once.
Any audio or video format that ffmpeg can read works (mp4, mov, webm, mkv,
mp3, m4a, wav, ogg/opus voice messages, ...).

If the model runs out of memory (on load or while transcribing), it falls back
to a smaller one: large-v3 -> medium -> small -> base -> tiny.

Output (in --out, default: <video folder>/<video stem>_analysis/):
  transcript.txt   [hh:mm:ss] text  (absolute video time)
  transcript.srt
  transcript.json  segments with absolute start/end
  chunks/chunk_NNN.json  per-chunk cache, lets a rerun resume
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

HF_HUB = Path.home() / ".cache" / "huggingface" / "hub"
# Typical Whisper hallucinations on silence / chunk edges (ru/uk/en).
HALLUCINATION = re.compile(
    r"субтитр|Корректор [А-ЯA-Z]\.|Продолжение следует|DimaTorzok|Amara\.org"
    r"|Subtitles by|^\W*[А-ЯЁA-Z]\.\s?[А-ЯЁA-Z][а-яёa-z]+\W*$", re.I)
FALLBACK = {"large-v3": "medium", "medium": "small", "small": "base", "base": "tiny"}


def log(msg):
    # ASCII-only console output: cp1251 console breaks on Cyrillic.
    sys.stdout.write(msg.encode("ascii", "replace").decode() + "\n")
    sys.stdout.flush()


def hms(sec):
    sec = int(round(sec))
    return f"{sec // 3600:02}:{sec % 3600 // 60:02}:{sec % 60:02}"


def srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def duration(media):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(media)],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def model_cached(name):
    return (HF_HUB / f"models--Systran--faster-whisper-{name}").is_dir()


def load_model(name, threads):
    from faster_whisper import WhisperModel
    while True:
        if model_cached(name):
            os.environ["HF_HUB_OFFLINE"] = "1"  # use cache, no network, no re-download
        else:
            os.environ.pop("HF_HUB_OFFLINE", None)
            log(f"Model '{name}' not in global cache yet, downloading once to {HF_HUB}")
        try:
            log(f"Loading model '{name}' (cpu, int8)...")
            return name, WhisperModel(name, device="cpu", compute_type="int8",
                                      cpu_threads=threads)
        except (RuntimeError, MemoryError) as e:
            nxt = FALLBACK.get(name)
            if not nxt:
                raise
            log(f"Model '{name}' failed ({str(e)[:80]}), falling back to '{nxt}'")
            name = nxt


def extract_chunk(media, start, length, wav):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
         "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
        check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("media", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--model", default="small")
    p.add_argument("--language", default=None, help="ru / en / uk ... (auto if omitted)")
    p.add_argument("--chunk-min", type=float, default=5.0)
    p.add_argument("--beam", type=int, default=1)
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--fresh", action="store_true", help="ignore cached chunks")
    a = p.parse_args()

    media = a.media.resolve()
    if not media.is_file():
        sys.exit(f"File not found: {media}")
    out = (a.out or media.parent / f"{media.stem}_analysis").resolve()
    chunks_dir = out / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    total = duration(media)
    step = a.chunk_min * 60
    n = max(1, int(-(-total // step)))
    log(f"Video: {hms(total)}, {n} chunk(s) x {a.chunk_min:g} min, out: {out}")

    model_name, model = None, None
    language = a.language
    segments = []
    t0 = time.time()
    for i in range(n):
        start = i * step
        length = min(step, total - start)
        cache = chunks_dir / f"chunk_{i + 1:03}.json"
        if cache.exists() and not a.fresh:
            data = json.loads(cache.read_text(encoding="utf-8"))
            segments += data["segments"]
            language = language or data.get("language")
            log(f"[{i + 1}/{n}] {hms(start)}-{hms(start + length)} cached")
            continue
        if model is None:
            model_name, model = load_model(a.model, a.threads)
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "chunk.wav"
            extract_chunk(media, start, length, wav)
            while True:
                try:
                    it, info = model.transcribe(str(wav), language=language, beam_size=a.beam,
                                                vad_filter=True, condition_on_previous_text=False)
                    segs = [{"start": round(s.start + start, 2),
                             "end": round(min(s.end, length) + start, 2),
                             "text": s.text.strip()} for s in it
                            if s.text.strip() and s.start < length - 0.3
                            and not HALLUCINATION.search(s.text)]
                    break
                except (RuntimeError, MemoryError) as e:
                    # Out of memory while transcribing (not only on load): retry with a smaller model.
                    nxt = FALLBACK.get(model_name)
                    if not nxt:
                        raise
                    log(f"Model '{model_name}' failed on chunk {i + 1} ({str(e)[:80]}), retrying with '{nxt}'")
                    model = None
                    model_name, model = load_model(nxt, a.threads)
        language = language or info.language  # lock language after first chunk
        cache.write_text(json.dumps({"start": start, "language": info.language,
                                     "model": model_name, "segments": segs},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
        segments += segs
        done = i + 1
        el = time.time() - t0
        log(f"[{done}/{n}] {hms(start)}-{hms(start + length)} done, "
            f"{len(segs)} segments, {int(done / n * 100)}%, elapsed {hms(el)}")

    txt = "\n".join(f"[{hms(s['start'])}] {s['text']}" for s in segments)
    (out / "transcript.txt").write_text(txt + "\n", encoding="utf-8")
    srt = "\n\n".join(f"{k}\n{srt_time(s['start'])} --> {srt_time(s['end'])}\n{s['text']}"
                      for k, s in enumerate(segments, 1))
    (out / "transcript.srt").write_text(srt + "\n", encoding="utf-8-sig")
    (out / "transcript.json").write_text(json.dumps(
        {"source": str(media), "duration": total, "language": language,
         "model": model_name or "cached", "chunk_min": a.chunk_min,
         "segments": segments}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"DONE language={language} segments={len(segments)}")
    log(f"TXT={out / 'transcript.txt'}")
    log(f"SRT={out / 'transcript.srt'}")
    log(f"JSON={out / 'transcript.json'}")


if __name__ == "__main__":
    main()
