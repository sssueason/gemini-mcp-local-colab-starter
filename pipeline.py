import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_path(raw: str, base_dir: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (base_dir / p).resolve()


def run_cmd(cmd: list[str], cwd: Path | None = None, env_extra: dict[str, str] | None = None) -> None:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    print(">>", " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Command exited with {res.returncode}: {' '.join(cmd)}")


def get_media_duration_sec(media_path: Path, ffmpeg_exe: str) -> float:
    try:
        import av  # type: ignore

        container = av.open(str(media_path))
        dur = float(container.duration) / float(av.time_base)
        container.close()
        return dur
    except Exception:
        res = subprocess.run(
            [ffmpeg_exe, "-i", str(media_path), "-hide_banner"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        for line in res.stderr.splitlines():
            if "Duration:" in line:
                part = line.split("Duration:")[1].split(",")[0].strip()
                h, m, s = part.split(":")
                return int(h) * 3600 + int(m) * 60 + float(s)
        raise RuntimeError(f"Unable to read duration for {media_path}")


async def synth_one_clip(
    text: str,
    out_mp3: Path,
    voice: str,
    rate: str,
    pitch: str,
    proxy: str | None,
) -> None:
    import edge_tts  # type: ignore

    for attempt in range(4):
        use_proxy = proxy if (attempt % 2 == 0 and proxy) else None
        try:
            kwargs: dict[str, Any] = {"voice": voice, "rate": rate, "pitch": pitch}
            if use_proxy:
                kwargs["proxy"] = use_proxy
            comm = edge_tts.Communicate(text, **kwargs)
            await asyncio.wait_for(comm.save(str(out_mp3)), timeout=20)
            if out_mp3.exists() and out_mp3.stat().st_size > 500:
                return
        except Exception:
            await asyncio.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed for: {text}")


def prepare_clips_and_tts(
    sb: dict[str, Any],
    project_dir: Path,
    work_dir: Path,
    ffmpeg_exe: str,
    enable_tts: bool,
    voice: str,
    rate: str,
    pitch: str,
    proxy: str | None,
) -> tuple[Path, list[tuple[int, float, float, float]]]:
    fps = int(sb.get("meta", {}).get("specs", {}).get("fps", 30))
    width = int(sb.get("meta", {}).get("specs", {}).get("width", 1920))
    height = int(sb.get("meta", {}).get("specs", {}).get("height", 1080))
    shots = sb["shots"]

    work_dir.mkdir(parents=True, exist_ok=True)
    tts_dir = work_dir / "tts_clips"
    tts_dir.mkdir(parents=True, exist_ok=True)

    shot_starts: list[float] = []
    cursor_frames = 0
    for idx, s in enumerate(shots):
        shot_starts.append(cursor_frames / float(fps))
        overlap = int(s.get("transition_frames_out", 0)) if idx < len(shots) - 1 else 0
        cursor_frames += int(s["frames"]) - overlap

    total_frames = cursor_frames
    total_dur = total_frames / float(fps)

    clip_wavs: list[Path] = []
    for idx, s in enumerate(shots):
        sid = int(s.get("shot_id", idx + 1))
        frames = int(s["frames"])
        dur = frames / float(fps)
        wav_path = work_dir / f"clip_{sid:02d}.wav"
        kind = s.get("kind", "image_card")
        clip_raw = s.get("clip_file", "")

        if kind == "video_clip" and clip_raw:
            src_clip = resolve_path(clip_raw, project_dir)
            if not src_clip.exists():
                raise FileNotFoundError(f"Missing clip_file: {src_clip}")
            norm_mp4 = work_dir / f"norm_{sid:02d}.mp4"
            start_sec = float(s.get("clip_start_sec", 0.0))
            vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},setpts=PTS-STARTPTS,format=yuv420p"
            run_cmd(
                [
                    ffmpeg_exe,
                    "-y",
                    "-ss",
                    f"{start_sec:.3f}",
                    "-i",
                    str(src_clip),
                    "-vf",
                    vf,
                    "-frames:v",
                    str(frames),
                    "-c:v",
                    "libx264",
                    "-crf",
                    "16",
                    "-preset",
                    "fast",
                    "-an",
                    str(norm_mp4),
                ]
            )
            if bool(s.get("keep_clip_audio", False)):
                run_cmd(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-ss",
                        f"{start_sec:.3f}",
                        "-t",
                        f"{dur:.6f}",
                        "-i",
                        str(src_clip),
                        "-vn",
                        "-af",
                        f"asetpts=PTS-STARTPTS,aresample=48000:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=0:{dur:.6f},alimiter=limit=0.92",
                        "-c:a",
                        "pcm_s16le",
                        "-ar",
                        "48000",
                        "-ac",
                        "2",
                        str(wav_path),
                    ]
                )
            else:
                run_cmd(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-f",
                        "lavfi",
                        "-t",
                        f"{dur:.6f}",
                        "-i",
                        "anullsrc=r=48000:cl=stereo",
                        "-c:a",
                        "pcm_s16le",
                        str(wav_path),
                    ]
                )
        else:
            run_cmd(
                [
                    ffmpeg_exe,
                    "-y",
                    "-f",
                    "lavfi",
                    "-t",
                    f"{dur:.6f}",
                    "-i",
                    "anullsrc=r=48000:cl=stereo",
                    "-c:a",
                    "pcm_s16le",
                    str(wav_path),
                ]
            )
        clip_wavs.append(wav_path)

    # Crossfade clip audio bus
    native_bus = work_dir / "native_bus.wav"
    if len(clip_wavs) == 1:
        shutil.copy2(clip_wavs[0], native_bus)
    else:
        inputs: list[str] = []
        for w in clip_wavs:
            inputs.extend(["-i", str(w)])
        filters: list[str] = []
        prev = "[0:a]"
        for i in range(len(clip_wavs) - 1):
            td = max(0.05, int(shots[i].get("transition_frames_out", 10)) / float(fps))
            out_lbl = f"[ax{i}]" if i < len(clip_wavs) - 2 else "[aout]"
            filters.append(f"{prev}[{i + 1}:a]acrossfade=d={td:.6f}:c1=tri:c2=tri{out_lbl}")
            prev = out_lbl
        run_cmd(
            [
                ffmpeg_exe,
                "-y",
                *inputs,
                "-filter_complex",
                ";".join(filters),
                "-map",
                "[aout]",
                "-c:a",
                "pcm_s16le",
                "-ar",
                "48000",
                "-ac",
                "2",
                str(native_bus),
            ]
        )

    master_wav = native_bus
    vo_spans: list[tuple[int, float, float, float]] = []

    if enable_tts:
        tts_inputs: list[str] = ["-f", "lavfi", "-t", f"{total_dur:.6f}", "-i", "anullsrc=r=48000:cl=stereo"]
        tts_filters: list[str] = []
        mix_labels: list[str] = ["[0:a]"]
        vo_idx = 0

        for idx, s in enumerate(shots):
            text = str(s.get("voiceover", "")).strip()
            if not text:
                continue
            sid = int(s.get("shot_id", idx + 1))
            offset = float(s.get("vo_offset_sec", 0.3))
            max_dur = float(s.get("vo_max_dur_sec", int(s["frames"]) / float(fps) - offset - 0.15))
            raw_mp3 = tts_dir / f"vo_{sid:02d}.mp3"
            clean_wav = tts_dir / f"vo_{sid:02d}.wav"

            asyncio.run(synth_one_clip(text, raw_mp3, voice=voice, rate=rate, pitch=pitch, proxy=proxy))
            dur_raw = get_media_duration_sec(raw_mp3, ffmpeg_exe)
            tempo = 1.0
            if dur_raw > max_dur and max_dur > 0.5:
                tempo = min(1.2, dur_raw / max_dur)
            af = (
                f"aresample=48000,atempo={tempo:.4f},"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,alimiter=limit=0.92"
            )
            run_cmd(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(raw_mp3),
                    "-af",
                    af,
                    "-c:a",
                    "pcm_s16le",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(clean_wav),
                ]
            )
            dur_clean = get_media_duration_sec(clean_wav, ffmpeg_exe)
            start_sec = shot_starts[idx] + offset
            end_sec = start_sec + dur_clean
            vo_spans.append((sid, round(start_sec, 3), round(end_sec, 3), round(dur_clean, 3)))

            vo_idx += 1
            delay_ms = int(round(start_sec * 1000))
            lbl = f"[v{vo_idx}]"
            tts_inputs.extend(["-i", str(clean_wav)])
            tts_filters.append(f"[{vo_idx}:a]adelay={delay_ms}|{delay_ms}{lbl}")
            mix_labels.append(lbl)

        # Verify zero overlap across synthesized TTS lines
        for i in range(len(vo_spans) - 1):
            gap = round(vo_spans[i + 1][1] - vo_spans[i][2], 3)
            if gap < 0.05:
                raise RuntimeError(f"TTS overlap detected between shot {vo_spans[i][0]} and {vo_spans[i + 1][0]} (gap={gap}s)")

        tts_track = work_dir / "tts_track.wav"
        tts_filters.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,alimiter=limit=0.95[voout]")
        run_cmd(
            [
                ffmpeg_exe,
                "-y",
                *tts_inputs,
                "-filter_complex",
                ";".join(tts_filters),
                "-map",
                "[voout]",
                "-c:a",
                "pcm_s16le",
                "-ar",
                "48000",
                "-ac",
                "2",
                str(tts_track),
            ]
        )

        # Duck BGM under voiceover intervals
        bgm_rel = sb.get("meta", {}).get("audio", {}).get("bgm_file", "")
        bgm_path = resolve_path(bgm_rel, project_dir) if bgm_rel else Path("")
        mixed_wav = work_dir / "master_with_tts.wav"
        if bgm_rel and bgm_path.exists():
            duck_expr = "if(between(t,0,9999),pow(10,(-18)/20),pow(10,(-12)/20))"
            fc = (
                f"[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[vo];"
                f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[nat];"
                f"[2:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:{total_dur:.6f},asetpts=PTS-STARTPTS,volume='{duck_expr}':eval=frame[bgm];"
                f"[vo][nat][bgm]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[aout]"
            )
            run_cmd(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(tts_track),
                    "-i",
                    str(native_bus),
                    "-stream_loop",
                    "-1",
                    "-i",
                    str(bgm_path),
                    "-filter_complex",
                    fc,
                    "-map",
                    "[aout]",
                    "-c:a",
                    "pcm_s16le",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(mixed_wav),
                ]
            )
        else:
            run_cmd(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(tts_track),
                    "-i",
                    str(native_bus),
                    "-filter_complex",
                    "[0:a][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]",
                    "-map",
                    "[aout]",
                    "-c:a",
                    "pcm_s16le",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(mixed_wav),
                ]
            )
        master_wav = mixed_wav

    return master_wav, vo_spans


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal reproducible Vibe Coding Video pipeline (Remotion + edge-tts + FFmpeg).")
    parser.add_argument("--project", required=True, help="Project directory containing storyboard.json")
    parser.add_argument("--storyboard", default="", help="Optional path to storyboard.json")
    parser.add_argument("--remotion-app", default="", help="Optional path to Remotion app directory")
    parser.add_argument("--composition", default="VerticalStory", help="Remotion composition ID")
    parser.add_argument("--tts", action="store_true", help="Enable edge-tts voiceover synthesis and mixing")
    parser.add_argument("--voice", default="zh-CN-YunyangNeural", help="edge-tts voice name")
    parser.add_argument("--rate", default="-4%", help="edge-tts rate")
    parser.add_argument("--pitch", default="+0Hz", help="edge-tts pitch")
    parser.add_argument("--proxy", default="", help="Optional HTTP proxy for edge-tts")
    parser.add_argument("--bitrate", type=int, default=3800, help="Target H.264 bitrate in kbps")
    parser.add_argument("--out", default="", help="Optional output MP4 path")
    args = parser.parse_args()

    project_dir = Path(args.project).resolve()
    sb_path = Path(args.storyboard).resolve() if args.storyboard else (project_dir / "storyboard.json")
    if not sb_path.exists():
        raise FileNotFoundError(f"Storyboard not found: {sb_path}")

    sb = read_json(sb_path)
    work_dir = project_dir / "_work"
    out_mp4 = Path(args.out).resolve() if args.out else (project_dir / sb.get("meta", {}).get("output_file", "output_final.mp4"))

    try:
        import imageio_ffmpeg  # type: ignore

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg_exe = shutil.which("ffmpeg") or "ffmpeg"

    master_wav, vo_spans = prepare_clips_and_tts(
        sb=sb,
        project_dir=project_dir,
        work_dir=work_dir,
        ffmpeg_exe=ffmpeg_exe,
        enable_tts=args.tts,
        voice=args.voice,
        rate=args.rate,
        pitch=args.pitch,
        proxy=(args.proxy.strip() or None),
    )

    video_raw = work_dir / "remotion_raw.mp4"
    if args.remotion_app:
        app_dir = Path(args.remotion_app).resolve()
        npx_bin = shutil.which("npx.cmd") or shutil.which("npx") or "npx"
        run_cmd(
            [
                npx_bin,
                "remotion",
                "render",
                "src/index.ts",
                args.composition,
                str(video_raw),
                "--codec=h264",
                "--crf=16",
                "--pixel-format=yuv420p",
            ],
            cwd=app_dir,
        )
    else:
        fps = int(sb.get("meta", {}).get("specs", {}).get("fps", 30))
        width = int(sb.get("meta", {}).get("specs", {}).get("width", 1920))
        height = int(sb.get("meta", {}).get("specs", {}).get("height", 1080))
        total_frames = sum(int(s["frames"]) for s in sb["shots"]) - sum(
            int(s.get("transition_frames_out", 0)) for s in sb["shots"][:-1]
        )
        dur = total_frames / float(fps)
        run_cmd(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c=#090F20:s={width}x{height}:r={fps}:d={dur:.6f}",
                "-c:v",
                "libx264",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                str(video_raw),
            ]
        )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    maxrate = int(round(args.bitrate * 1.35))
    bufsize = args.bitrate * 2
    run_cmd(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(video_raw),
            "-i",
            str(master_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-b:v",
            f"{args.bitrate}k",
            "-maxrate",
            f"{maxrate}k",
            "-bufsize",
            f"{bufsize}k",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
    )

    print("BUILD_SUCCESS:", str(out_mp4))
    if vo_spans:
        print("TTS_SPANS:", json.dumps(vo_spans, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("BUILD_FAILED:", exc, file=sys.stderr)
        sys.exit(1)
