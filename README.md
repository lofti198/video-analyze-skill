# video-analyze

An agent skill for Claude Code, Codex and other coding agents that understand `SKILL.md`: turn a screencast, call recording or voice message into a timestamped transcript, then cut screenshots of the key moments and build a markdown report.

Everything runs locally on CPU with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and ffmpeg. No API keys, nothing leaves your machine.

## What it does

1. **Transcribes** any file ffmpeg can read (mp4, mov, webm, mkv, mp3, m4a, wav, ogg voice messages):
   - splits long recordings into 5-minute chunks with progress output;
   - caches each chunk, so a crashed run resumes where it stopped;
   - falls back to a smaller Whisper model when memory runs out;
   - filters common Whisper hallucinations on silence;
   - writes `transcript.txt` (`[hh:mm:ss] text`), `transcript.srt`, `transcript.json`.
2. **Picks key moments.** The agent reads the transcript and chooses the N most important moments: task statements, bugs shown on screen, decisions, "look at this" places.
3. **Cuts screenshots** at those moments and writes `report.md` with titles, notes and frames.

Typical use: a client sends a 15-minute screen recording with a task description, you say "analyze the video, 6 screenshots" and get a summary with timestamps plus a report you can paste into a ticket.

## Install

Requirements: Python 3.9+, ffmpeg (with ffprobe) on PATH.

```bash
pip install -r requirements.txt
```

The first run downloads the Whisper model (default `small`, a few hundred MB) into `~/.cache/huggingface/hub`. After that it works offline.

### Claude Code

Clone into your skills folder:

```bash
git clone https://github.com/lofti198/video-analyze-skill ~/.claude/skills/video-analyze
```

Or into a project: `<project>/.claude/skills/video-analyze`.

### Codex

```bash
git clone https://github.com/lofti198/video-analyze-skill ~/.agents/skills/video-analyze
```

### Other agents

Point the agent at `SKILL.md`, or call the scripts directly (below).

## Usage

Ask the agent in plain words:

- "Transcribe C:\recordings\call.mp4 with timestamps"
- "Analyze this screencast and cut 5 screenshots of the key moments"
- "Now 3 more screenshots about the payment form"

### Scripts directly

```bash
# 1. transcript
python scripts/transcribe.py recording.mp4 --language en
# -> recording_analysis/transcript.txt, .srt, .json

# 2. screenshots for the moments you choose
python scripts/screenshots.py recording.mp4 recording_analysis/moments.json
# -> recording_analysis/shots/*.jpg, recording_analysis/report.md
```

`moments.json` format: see [examples/moments.example.json](examples/moments.example.json).

### transcribe.py options

| Option | Default | Meaning |
|---|---|---|
| `--model` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3` |
| `--language` | auto | `en`, `ru`, `uk`, ... |
| `--chunk-min` | `5` | chunk length, minutes |
| `--threads` | `2` | CPU threads |
| `--beam` | `1` | beam size |
| `--out` | `<file>_analysis/` | output folder |
| `--fresh` | off | ignore cached chunks |

On 8 GB RAM machines use `--model base --threads 2` if `small` is too heavy.

## Contact

Questions, ideas, bug reports: Telegram [@alexn8n](https://t.me/alexn8n) or GitHub issues.

## License

MIT
