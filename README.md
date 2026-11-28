# Gemini Web/App Local Execution & Colab Workflow (Minimal Reproducible Repo)

A minimal, sanitized, reproducible pipeline for connecting cloud assistants (such as Gemini Web and Gemini App) to local execution/file tools, synthesizing non-overlapping voiceovers (`edge-tts`), inserting/normalizing video clips, and encoding final MP4 outputs via `FFmpeg` (with optional Remotion rendering).

## Features

- **Zero-overlap TTS timeline guard**: Computes each shot start time from frame counts and transition overlaps, checks actual synthesized audio durations, and fails fast if adjacent voiceover segments overlap.
- **Clip normalization & 3-bus audio mixing**: Normalizes inserted video clips (`scale`/`crop`/`fps`/`yuv420p`) and mixes voiceover, clip audio, and background music with volume ducking and peak limiting.
- **Sanitized & self-contained**: No private endpoints, credentials, personal data, or third-party private repository dependencies.

## Quick Start

```bash
python pipeline.py --project . --storyboard storyboard.example.json --tts --voice zh-CN-YunyangNeural
```

## Directory Layout

- `pipeline.py` — Standalone pipeline script (clip preparation, TTS synthesis, overlap check, optional Remotion render, and FFmpeg finalization).
- `storyboard.example.json` — Sample 6-shot storyboard covering cloud-to-local MCP access, security boundaries, tool call dispatch, Colab execution/error loop/shutdown, and summary.
