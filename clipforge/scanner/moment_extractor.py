"""Phase 2 Step 4: Hybrid best-moment detector and extractor.

Combines:
1. FFmpeg 16kHz mono audio extraction
2. Librosa RMS + onset-strength audio energy peak detection
3. faster-whisper speech-to-text with word-level timestamps
4. Multi-provider LLM viral-potential scoring (with heuristic fallback)
5. FFmpeg sub-clip cutting + JSON sidecar metadata persistence
"""

from __future__ import annotations

import gc
import json
import logging
import math
import os
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

import librosa
import numpy as np
import requests
from faster_whisper import WhisperModel

from clipforge.ai import AIConfig, UniversalLLMClient, coerce_ai_config, extract_json_payload
from clipforge.campaigns.models import CampaignBrief
from clipforge.campaigns.policy_judge import extract_brief_keywords, find_banned_keyword_matches
from clipforge.config import FreeLLMConfig, MomentsConfig
from clipforge.scanner.chunker import get_video_duration
from clipforge.security import sanitize_title_profanity
from clipforge.security import redact_secrets
from clipforge.scanner.dedup import (
    ClipHistoryEntry,
    infer_chunk_offset_seconds,
    is_duplicate_clip,
    load_extraction_dedup_history,
    record_clips_in_history,
)

logger = logging.getLogger(__name__)

TARGET_SAMPLE_RATE = 16000
HOP_LENGTH = 512
FRAME_LENGTH = 2048


DEFAULT_FREELM_TIMEOUT_SECONDS = 45


@dataclass(frozen=True)
class TranscriptWord:
    """Single word with start/end timestamps from faster-whisper."""

    word: str
    start: float
    end: float
    probability: float


@dataclass(frozen=True)
class TranscriptSegment:
    """Transcribed speech segment containing word-level timestamps."""

    start: float
    end: float
    text: str
    words: list[TranscriptWord] = field(default_factory=list)


@dataclass(frozen=True)
class EnergyPeak:
    """Audio energy peak detected via librosa RMS + onset strength."""

    peak_time: float
    start: float
    end: float
    z_score: float
    audio_score: float


@dataclass(frozen=True)
class MomentCandidate:
    """Candidate short-form clip window ready for LLM/heuristic scoring."""

    candidate_id: str
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    audio_score: float
    speech_score: float
    transcript: str
    words: list[TranscriptWord] = field(default_factory=list)
    peak_time: float | None = None
    energy_spike_score: float | None = None
    monotone_ratio: float | None = None


@dataclass(frozen=True)
class ScoredMoment:
    """Candidate enriched with FreeLLMAPI or heuristic composite score."""

    candidate: MomentCandidate
    llm_score: float | None
    composite_score: float
    scoring_mode: str
    hook_title: str
    reason: str
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ExtractedClip:
    """Cut raw short-form MP4 clip and its sidecar metadata."""

    clip_id: str
    clip_path: Path
    metadata_path: Path
    channel_name: str
    channel_id: str
    video_id: str
    video_title: str
    source_url: str
    chunk_filename: str
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    audio_score: float
    speech_score: float
    llm_score: float | None
    composite_score: float
    scoring_mode: str
    hook_title: str
    reason: str
    tags: list[str]
    language: str
    transcript: str
    words: list[dict[str, Any]]
    created_at: str
    start_sec: float | None = None
    end_sec: float | None = None
    campaign_id: str = ""
    campaign_name: str = ""
    trim_lead_seconds: float = 0.0
    target_duration_seconds: float | None = None
    stream_copied: bool = False


@dataclass(frozen=True)
class CutClipResult:
    """Result of cutting a sub-clip via keyframe-aligned stream copy or re-encode fallback."""

    clip_path: Path
    requested_start_seconds: float
    requested_end_seconds: float
    actual_cut_start_seconds: float
    actual_duration_seconds: float
    trim_lead_seconds: float
    used_stream_copy: bool


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_")
    return cleaned.lower() or "unknown"


def _has_audio_stream(video_path: Path) -> bool:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0 and bool(proc.stdout.strip())


def extract_audio_wav(video_path: Path, wav_path: Path) -> bool:
    """Extract 16kHz mono PCM WAV from video. Returns False if no audio stream exists."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Video chunk not found: {video_path}")
    if not _has_audio_stream(video_path):
        logger.warning("Chunk %s has no audio stream; skipping.", video_path.name)
        return False

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg audio extraction failed for {video_path} (exit {proc.returncode}): "
            f"{proc.stderr.strip()}"
        )
    return wav_path.is_file() and wav_path.stat().st_size > 0


def _compute_energy_curve(y: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """Return (frame_times, combined_z_scores) from RMS energy and onset strength."""
    if y.size == 0:
        return np.array([], dtype=np.float32), np.array([], dtype=np.float32)

    rms = librosa.feature.rms(
        y=y,
        frame_length=FRAME_LENGTH,
        hop_length=HOP_LENGTH,
    )[0]
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP_LENGTH)

    min_len = min(len(rms), len(onset))
    if min_len == 0:
        return np.array([], dtype=np.float32), np.array([], dtype=np.float32)

    rms = rms[:min_len].astype(np.float64)
    onset = onset[:min_len].astype(np.float64)

    smooth_frames = max(1, int(round(1.5 * sr / HOP_LENGTH)))
    if smooth_frames > 1 and min_len >= smooth_frames:
        kernel = np.ones(smooth_frames, dtype=np.float64) / float(smooth_frames)
        rms = np.convolve(rms, kernel, mode="same")
        onset = np.convolve(onset, kernel, mode="same")

    def _zscore(arr: np.ndarray) -> np.ndarray:
        std = float(np.std(arr))
        if std < 1e-9:
            return np.zeros_like(arr)
        return (arr - float(np.mean(arr))) / std

    combined_z = 0.65 * _zscore(rms) + 0.35 * _zscore(onset)
    times = librosa.frames_to_time(np.arange(min_len), sr=sr, hop_length=HOP_LENGTH)
    return times, combined_z


def _z_to_audio_score(z_val: float) -> float:
    return float(max(0.0, min(1.0, 1.0 / (1.0 + math.exp(-0.9 * (z_val - 0.5))))))


def _finite_float(value: Any, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _normalize_moments_bounds(moments_cfg: MomentsConfig) -> MomentsConfig:
    """Clamp timing/threshold bounds to finite, strictly monotonic values."""
    raw_min = _finite_float(getattr(moments_cfg, "min_clip_seconds", 20.0), 20.0)
    min_s = max(1.0, min(600.0, raw_min))
    raw_max = _finite_float(getattr(moments_cfg, "max_clip_seconds", 60.0), 60.0)
    max_s = max(min_s, min(600.0, raw_max))
    raw_target = _finite_float(getattr(moments_cfg, "target_clip_seconds", 45.0), 45.0)
    target_s = max(min_s, min(max_s, raw_target))
    raw_gap = _finite_float(getattr(moments_cfg, "min_gap_seconds", 15.0), 15.0)
    min_gap_s = max(0.0, min(600.0, raw_gap))
    thresh_z = max(-5.0, min(20.0, _finite_float(getattr(moments_cfg, "energy_threshold_z", 1.0), 1.0)))
    min_score = max(0.0, min(1.0, _finite_float(getattr(moments_cfg, "min_score_threshold", 0.5), 0.5)))
    overlap_ratio = max(0.1, min(1.0, _finite_float(getattr(moments_cfg, "dedup_overlap_ratio", 0.5), 0.5)))
    return replace(
        moments_cfg,
        min_clip_seconds=min_s,
        max_clip_seconds=max_s,
        target_clip_seconds=target_s,
        min_gap_seconds=min_gap_s,
        energy_threshold_z=thresh_z,
        min_score_threshold=min_score,
        dedup_overlap_ratio=overlap_ratio,
    )


def _clamp_window(
    start: float,
    end: float,
    chunk_duration: float,
    min_seconds: float,
    max_seconds: float,
) -> tuple[float, float] | None:
    if not (math.isfinite(chunk_duration) and math.isfinite(start) and math.isfinite(end)):
        return None
    if chunk_duration <= 0.0:
        return None
    min_s = max(0.5, _finite_float(min_seconds, 20.0))
    max_s = max(min_s, _finite_float(max_seconds, 60.0))

    start = max(0.0, start)
    end = min(chunk_duration, end)
    if end - start > max_s:
        center = 0.5 * (start + end)
        start = max(0.0, center - 0.5 * max_s)
        end = min(chunk_duration, start + max_s)

    if end - start < min_s:
        needed = min_s - (end - start)
        expand_left = min(start, needed * 0.4)
        start -= expand_left
        needed -= expand_left
        expand_right = min(chunk_duration - end, needed)
        end += expand_right
        needed -= expand_right
        if needed > 0 and start > 0:
            start = max(0.0, start - needed)

    if end - start < min_s - 1e-3:
        return None
    return round(start, 3), round(end, 3)


def detect_audio_energy_peaks(
    wav_path: Path,
    chunk_duration: float,
    moments_cfg: MomentsConfig,
) -> tuple[list[EnergyPeak], np.ndarray, np.ndarray]:
    """Detect non-overlapping audio energy peaks using librosa RMS + onset strength."""
    eff_cfg = _normalize_moments_bounds(moments_cfg)
    y, sr = librosa.load(str(wav_path), sr=TARGET_SAMPLE_RATE, mono=True)
    times, combined_z = _compute_energy_curve(y, int(sr))
    if times.size == 0 or not math.isfinite(chunk_duration) or chunk_duration < eff_cfg.min_clip_seconds - 1e-3:
        return [], times, combined_z

    working_z = np.where(np.isfinite(combined_z), combined_z, -np.inf)
    peaks: list[EnergyPeak] = []
    pre_roll = 0.35 * eff_cfg.target_clip_seconds
    post_roll = 0.65 * eff_cfg.target_clip_seconds

    while True:
        best_idx = int(np.argmax(working_z))
        best_z = float(working_z[best_idx])
        if not math.isfinite(best_z) or best_z < eff_cfg.energy_threshold_z:
            break

        # Always clear the visited peak index so negative/tiny min_gap_seconds can never loop forever.
        working_z[best_idx] = -np.inf

        peak_t = float(times[best_idx])
        clamped = _clamp_window(
            peak_t - pre_roll,
            peak_t + post_roll,
            chunk_duration=chunk_duration,
            min_seconds=eff_cfg.min_clip_seconds,
            max_seconds=eff_cfg.max_clip_seconds,
        )
        if clamped is None:
            continue

        win_start, win_end = clamped
        peaks.append(
            EnergyPeak(
                peak_time=round(peak_t, 3),
                start=win_start,
                end=win_end,
                z_score=round(best_z, 3),
                audio_score=round(_z_to_audio_score(best_z), 4),
            )
        )

        supp_start = max(0.0, win_start - eff_cfg.min_gap_seconds)
        supp_end = min(chunk_duration, win_end + eff_cfg.min_gap_seconds)
        mask = (times >= supp_start) & (times <= supp_end)
        working_z[mask] = -np.inf

    peaks.sort(key=lambda p: p.start)
    return peaks, times, combined_z


def _window_audio_score(
    times: np.ndarray,
    combined_z: np.ndarray,
    start: float,
    end: float,
) -> float:
    if times.size == 0:
        return 0.35
    mask = (times >= start) & (times <= end)
    if not np.any(mask):
        return 0.35
    local_z = combined_z[mask]
    p90 = float(np.percentile(local_z, 90))
    return round(_z_to_audio_score(p90), 4)


def _is_whisper_oom_error(exc: BaseException) -> bool:
    if isinstance(exc, MemoryError):
        return True
    if isinstance(exc, RuntimeError):
        msg = str(exc).lower()
        return any(
            marker in msg
            for marker in (
                "mkl_malloc",
                "allocate",
                "out of memory",
                "oom",
                "cannot allocate",
                "bad allocation",
                "not enough memory",
            )
        )
    return False


def _run_whisper_transcribe(
    *,
    audio_input: np.ndarray,
    model_name: str,
    device: str,
    compute_type: str,
    cpu_threads: int,
    language: str | None,
    whisper_model: Any | None,
) -> tuple[list[Any], Any]:
    model = whisper_model or WhisperModel(
        model_name,
        device=device,
        compute_type=compute_type,
        cpu_threads=cpu_threads,
    )
    segments_iter, info = model.transcribe(
        audio_input,
        language=language,
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )
    return list(segments_iter), info


GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MAX_GROQ_UPLOAD_BYTES = 24 * 1024 * 1024
GROQ_WINDOW_MAX_SECONDS = 1200.0


def _encode_audio_slice_mp3(
    wav_or_media_path: Path,
    out_mp3_path: Path,
    *,
    start_seconds: float = 0.0,
    duration_seconds: float | None = None,
    bitrate: str = "24k",
) -> Path:
    """Encode a 16kHz mono low-bitrate MP3 slice safely under Groq's 25 MB upload limit."""
    out_mp3_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
    ]
    if start_seconds > 0.0:
        cmd.extend(["-ss", f"{start_seconds:.3f}"])
    if duration_seconds is not None and duration_seconds > 0.0:
        cmd.extend(["-t", f"{duration_seconds:.3f}"])
    cmd.extend(
        [
            "-i",
            str(wav_or_media_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-c:a",
            "libmp3lame",
            "-b:a",
            bitrate,
            str(out_mp3_path),
        ]
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_mp3_path.is_file() or out_mp3_path.stat().st_size == 0:
        raise RuntimeError(
            f"ffmpeg MP3 audio slice failed for {wav_or_media_path}: {proc.stderr.strip()}"
        )
    return out_mp3_path


def _parse_groq_verbose_json(
    payload: dict[str, Any],
    time_offset_sec: float = 0.0,
) -> tuple[list[TranscriptSegment], str]:
    """Parse Groq verbose_json transcription response (top-level or nested words) into TranscriptSegments."""
    lang = str(payload.get("language") or "unknown").strip() or "unknown"
    top_words_raw = payload.get("words") if isinstance(payload.get("words"), list) else []
    top_words: list[TranscriptWord] = []
    for w in top_words_raw:
        if not isinstance(w, dict):
            continue
        txt = str(w.get("word") or w.get("text") or "").strip()
        if not txt:
            continue
        w_start = round(float(w.get("start", 0.0)) + time_offset_sec, 3)
        w_end = round(max(w_start + 0.04, float(w.get("end", w_start + 0.1)) + time_offset_sec), 3)
        top_words.append(
            TranscriptWord(
                word=txt,
                start=w_start,
                end=w_end,
                probability=round(float(w.get("probability", 0.95)), 4),
            )
        )

    raw_segments = payload.get("segments") if isinstance(payload.get("segments"), list) else []
    segments: list[TranscriptSegment] = []
    assigned_word_indices: set[int] = set()

    for seg in raw_segments:
        if not isinstance(seg, dict):
            continue
        s_start = round(float(seg.get("start", 0.0)) + time_offset_sec, 3)
        s_end = round(max(s_start + 0.05, float(seg.get("end", s_start + 0.2)) + time_offset_sec), 3)
        seg_text = str(seg.get("text") or "").strip()
        seg_words: list[TranscriptWord] = []

        if isinstance(seg.get("words"), list) and seg["words"]:
            for w in seg["words"]:
                if not isinstance(w, dict):
                    continue
                txt = str(w.get("word") or w.get("text") or "").strip()
                if not txt:
                    continue
                ws = round(float(w.get("start", s_start - time_offset_sec)) + time_offset_sec, 3)
                we = round(max(ws + 0.04, float(w.get("end", ws - time_offset_sec + 0.1)) + time_offset_sec), 3)
                seg_words.append(
                    TranscriptWord(
                        word=txt,
                        start=ws,
                        end=we,
                        probability=round(float(w.get("probability", 0.95)), 4),
                    )
                )
        elif top_words:
            for idx, tw in enumerate(top_words):
                if idx in assigned_word_indices:
                    continue
                if tw.end >= (s_start - 0.15) and tw.start <= (s_end + 0.15):
                    seg_words.append(tw)
                    assigned_word_indices.add(idx)

        if seg_text or seg_words:
            segments.append(
                TranscriptSegment(
                    start=s_start,
                    end=s_end,
                    text=seg_text or " ".join(w.word for w in seg_words),
                    words=seg_words,
                )
            )

    if not segments and top_words:
        segments.append(
            TranscriptSegment(
                start=top_words[0].start,
                end=top_words[-1].end,
                text=" ".join(w.word for w in top_words),
                words=top_words,
            )
        )
    elif top_words and len(assigned_word_indices) < len(top_words):
        leftovers = [tw for idx, tw in enumerate(top_words) if idx not in assigned_word_indices]
        if leftovers:
            segments.append(
                TranscriptSegment(
                    start=leftovers[0].start,
                    end=leftovers[-1].end,
                    text=" ".join(w.word for w in leftovers),
                    words=leftovers,
                )
            )

    segments.sort(key=lambda s: s.start)
    return segments, lang


def transcribe_slice_with_groq(
    wav_path: Path,
    *,
    groq_api_key: str,
    model: str = "whisper-large-v3-turbo",
    language: str | None = None,
    timeout_seconds: int = 120,
    start_seconds: float = 0.0,
    duration_seconds: float | None = None,
    http_post: Any = None,
) -> tuple[list[TranscriptSegment], str]:
    """Compress audio slice to 24kbps MP3 (<25 MB) and transcribe via Groq Whisper API."""
    post_fn = http_post or requests.post
    with tempfile.TemporaryDirectory(prefix="clipforge_groq_") as tmp_dir:
        mp3_path = Path(tmp_dir) / "slice.mp3"
        _encode_audio_slice_mp3(
            wav_path,
            mp3_path,
            start_seconds=start_seconds,
            duration_seconds=duration_seconds,
            bitrate="24k",
        )
        size_bytes = mp3_path.stat().st_size
        if size_bytes > MAX_GROQ_UPLOAD_BYTES:
            # Split oversized slice recursively into 2 halves so every upload stays < 25 MB
            eff_dur = float(duration_seconds or get_video_duration(wav_path))
            if eff_dur <= 60.0:
                raise ValueError(f"MP3 slice ({size_bytes} bytes) exceeds 25 MB Groq limit.")
            half = eff_dur / 2.0
            s1, l1 = transcribe_slice_with_groq(
                wav_path,
                groq_api_key=groq_api_key,
                model=model,
                language=language,
                timeout_seconds=timeout_seconds,
                start_seconds=start_seconds,
                duration_seconds=half,
                http_post=post_fn,
            )
            s2, l2 = transcribe_slice_with_groq(
                wav_path,
                groq_api_key=groq_api_key,
                model=model,
                language=language,
                timeout_seconds=timeout_seconds,
                start_seconds=start_seconds + half,
                duration_seconds=eff_dur - half,
                http_post=post_fn,
            )
            return s1 + s2, (l1 if l1 != "unknown" else l2)

        data_fields: list[tuple[str, str]] = [
            ("model", model),
            ("response_format", "verbose_json"),
            ("timestamp_granularities[]", "word"),
            ("timestamp_granularities[]", "segment"),
        ]
        if language:
            data_fields.append(("language", language))

        with mp3_path.open("rb") as fh:
            resp = post_fn(
                GROQ_TRANSCRIPTION_URL,
                headers={"Authorization": f"Bearer {groq_api_key}"},
                data=data_fields,
                files={"file": (mp3_path.name, fh, "audio/mpeg")},
                timeout=timeout_seconds,
            )
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            raise ValueError("Groq Whisper API returned non-object JSON payload.")
        return _parse_groq_verbose_json(payload, time_offset_sec=start_seconds)


def build_candidate_transcription_windows(
    peaks: Sequence[EnergyPeak],
    chunk_duration: float,
    moments_cfg: MomentsConfig,
    *,
    pad_seconds: float = 5.0,
    min_probe_windows: int = 4,
) -> list[tuple[float, float]]:
    """Build merged candidate audio windows around energy peaks (plus sparse speech probes)."""
    raw_windows: list[tuple[float, float]] = []
    for p in peaks:
        lo = max(0.0, float(p.start) - pad_seconds)
        hi = min(chunk_duration, float(p.end) + pad_seconds)
        if hi > lo + 1.0:
            raw_windows.append((lo, hi))

    probe_span = moments_cfg.target_clip_seconds + (2.0 * pad_seconds)
    if len(raw_windows) < min_probe_windows and chunk_duration > probe_span:
        step = chunk_duration / float(min_probe_windows + 1)
        for idx in range(1, min_probe_windows + 1):
            center = step * idx
            lo = max(0.0, center - 0.5 * probe_span)
            hi = min(chunk_duration, lo + probe_span)
            raw_windows.append((lo, hi))

    if not raw_windows:
        return [(0.0, chunk_duration)] if chunk_duration > 0 else []

    raw_windows.sort()
    merged: list[list[float]] = [[raw_windows[0][0], raw_windows[0][1]]]
    for lo, hi in raw_windows[1:]:
        if lo <= merged[-1][1] + 4.0:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])

    # Split any merged window > GROQ_WINDOW_MAX_SECONDS so each request stays well under 25 MB
    bounded: list[tuple[float, float]] = []
    for lo, hi in merged:
        cur = lo
        while cur < hi - 0.5:
            nxt = min(hi, cur + GROQ_WINDOW_MAX_SECONDS)
            bounded.append((round(cur, 3), round(nxt, 3)))
            cur = nxt
    return bounded


def transcribe_audio_with_words(
    wav_path: Path,
    moments_cfg: MomentsConfig,
    whisper_model: Any | None = None,
    audio_array: np.ndarray | None = None,
) -> tuple[list[TranscriptSegment], str]:
    """Transcribe WAV audio with faster-whisper and return word-timestamped segments."""
    if audio_array is None:
        loaded, _ = librosa.load(str(wav_path), sr=TARGET_SAMPLE_RATE, mono=True)
        audio_input = loaded.astype(np.float32, copy=False)
    else:
        audio_input = audio_array.astype(np.float32, copy=False)

    if audio_input.size == 0:
        return [], "unknown"

    eff_model = (moments_cfg.whisper_model or "base").strip() or "base"
    eff_device = (moments_cfg.whisper_device or "cpu").strip() or "cpu"
    eff_compute = (moments_cfg.whisper_compute_type or "int8").strip() or "int8"
    eff_threads = max(1, int(moments_cfg.whisper_cpu_threads or 2))

    try:
        raw_segments, info = _run_whisper_transcribe(
            audio_input=audio_input,
            model_name=eff_model,
            device=eff_device,
            compute_type=eff_compute,
            cpu_threads=eff_threads,
            language=moments_cfg.whisper_language,
            whisper_model=whisper_model,
        )
    except Exception as exc:
        if whisper_model is None and eff_model.lower() != "tiny" and _is_whisper_oom_error(exc):
            logger.warning(
                "Whisper OOM during '%s' (%s); clearing memory and retrying with 'tiny' (int8).",
                eff_model,
                exc,
            )
            gc.collect()
            raw_segments, info = _run_whisper_transcribe(
                audio_input=audio_input,
                model_name="tiny",
                device="cpu",
                compute_type="int8",
                cpu_threads=eff_threads,
                language=moments_cfg.whisper_language,
                whisper_model=None,
            )
        else:
            raise

    segments: list[TranscriptSegment] = []
    for seg in raw_segments:
        words: list[TranscriptWord] = []
        for w in getattr(seg, "words", None) or []:
            text_w = str(getattr(w, "word", "")).strip()
            if not text_w:
                continue
            words.append(
                TranscriptWord(
                    word=text_w,
                    start=round(float(w.start), 3),
                    end=round(float(w.end), 3),
                    probability=round(float(getattr(w, "probability", 1.0)), 4),
                )
            )
        seg_text = str(getattr(seg, "text", "")).strip()
        if seg_text or words:
            segments.append(
                TranscriptSegment(
                    start=round(float(seg.start), 3),
                    end=round(float(seg.end), 3),
                    text=seg_text,
                    words=words,
                )
            )

    lang = str(getattr(info, "language", None) or "unknown")
    return segments, lang


def transcribe_windows_with_words(
    wav_path: Path,
    windows: Sequence[tuple[float, float]],
    moments_cfg: MomentsConfig,
    *,
    whisper_model: Any | None = None,
    groq_api_key: str | None = None,
    http_post: Any = None,
) -> tuple[list[TranscriptSegment], str]:
    """Transcribe selected windows via Groq whisper-large-v3-turbo (when configured) or local faster-whisper."""
    eff_groq_key = (
        groq_api_key
        if groq_api_key is not None
        else (os.getenv("GROQ_API_KEY", "").strip() or None)
    )
    use_groq = bool(moments_cfg.use_groq_whisper and eff_groq_key and whisper_model is None)

    all_segments: list[TranscriptSegment] = []
    detected_lang = "unknown"
    cached_local_model = whisper_model

    for w_start, w_end in windows:
        dur = max(0.1, float(w_end) - float(w_start))
        if use_groq and eff_groq_key:
            try:
                segs, lang = transcribe_slice_with_groq(
                    wav_path,
                    groq_api_key=eff_groq_key,
                    model=moments_cfg.groq_whisper_model,
                    language=moments_cfg.whisper_language,
                    timeout_seconds=moments_cfg.groq_whisper_timeout_seconds,
                    start_seconds=w_start,
                    duration_seconds=dur,
                    http_post=http_post,
                )
                all_segments.extend(segs)
                if detected_lang == "unknown" and lang != "unknown":
                    detected_lang = lang
                continue
            except Exception as exc:
                logger.warning(
                    "Groq Whisper transcription failed for [%.1fs-%.1fs] (%s); falling back to local faster-whisper.",
                    w_start,
                    w_end,
                    redact_secrets(str(exc), [eff_groq_key]),
                )

        if cached_local_model is None:
            eff_model = (moments_cfg.whisper_model or "base").strip() or "base"
            eff_device = (moments_cfg.whisper_device or "cpu").strip() or "cpu"
            eff_compute = (moments_cfg.whisper_compute_type or "int8").strip() or "int8"
            eff_threads = max(1, int(moments_cfg.whisper_cpu_threads or 2))
            try:
                cached_local_model = WhisperModel(
                    eff_model,
                    device=eff_device,
                    compute_type=eff_compute,
                    cpu_threads=eff_threads,
                )
            except Exception as exc:
                if eff_model.lower() != "tiny" and _is_whisper_oom_error(exc):
                    gc.collect()
                    cached_local_model = WhisperModel(
                        "tiny",
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=eff_threads,
                    )
                else:
                    raise

        slice_arr, _ = librosa.load(
            str(wav_path),
            sr=TARGET_SAMPLE_RATE,
            mono=True,
            offset=float(w_start),
            duration=dur,
        )
        if slice_arr.size == 0:
            continue
        local_segs, lang = transcribe_audio_with_words(
            wav_path=wav_path,
            moments_cfg=moments_cfg,
            whisper_model=cached_local_model,
            audio_array=slice_arr.astype(np.float32, copy=False),
        )
        if detected_lang == "unknown" and lang != "unknown":
            detected_lang = lang
        for seg in local_segs:
            shifted_words = [
                TranscriptWord(
                    word=w.word,
                    start=round(w.start + w_start, 3),
                    end=round(w.end + w_start, 3),
                    probability=w.probability,
                )
                for w in seg.words
            ]
            all_segments.append(
                TranscriptSegment(
                    start=round(seg.start + w_start, 3),
                    end=round(seg.end + w_start, 3),
                    text=seg.text,
                    words=shifted_words,
                )
            )

    all_segments.sort(key=lambda s: s.start)
    return all_segments, detected_lang


def _collect_words_in_window(
    segments: list[TranscriptSegment],
    start: float,
    end: float,
) -> tuple[str, list[TranscriptWord]]:
    words_in_win: list[TranscriptWord] = []
    seg_texts: list[str] = []
    for seg in segments:
        if seg.end < start or seg.start > end:
            continue
        if seg.words:
            picked = [w for w in seg.words if w.end >= start and w.start <= end]
            if picked:
                words_in_win.extend(picked)
        elif seg.text:
            seg_texts.append(seg.text)

    if words_in_win:
        text = " ".join(w.word for w in words_in_win).strip()
    else:
        text = " ".join(seg_texts).strip()
    return text, words_in_win


def _snap_to_transcript_boundaries(
    start: float,
    end: float,
    segments: list[TranscriptSegment],
    chunk_duration: float,
    moments_cfg: MomentsConfig,
    snap_tolerance: float = 3.0,
) -> tuple[float, float] | None:
    new_start = start
    new_end = end

    if segments:
        seg_starts = [s.start for s in segments]
        seg_ends = [s.end for s in segments]
        near_starts = [s for s in seg_starts if abs(s - start) <= snap_tolerance]
        near_ends = [e for e in seg_ends if abs(e - end) <= snap_tolerance]
        if near_starts:
            new_start = min(near_starts, key=lambda s: abs(s - start))
        if near_ends:
            new_end = min(near_ends, key=lambda e: abs(e - end))
        if new_end <= new_start:
            new_start, new_end = start, end

    return _clamp_window(
        new_start,
        new_end,
        chunk_duration=chunk_duration,
        min_seconds=moments_cfg.min_clip_seconds,
        max_seconds=moments_cfg.max_clip_seconds,
    )


def _window_energy_dynamics(
    times: np.ndarray,
    combined_z: np.ndarray,
    start: float,
    end: float,
) -> tuple[float, float]:
    """Return (energy_spike_score, monotone_ratio) in [0.0, 1.0] for [start, end].

    Peak streamer reactions show sharp crest contrast (p95 - p50) and high-z bursts,
    whereas flat game cutscenes or steady background music stay tight around median.
    """
    if times.size == 0 or combined_z.size == 0:
        return 0.0, 0.0
    mask = (times >= start) & (times <= end)
    if not np.any(mask):
        return 0.0, 0.0
    local_z = combined_z[mask]
    p15, p50, p95 = np.percentile(local_z, [15.0, 50.0, 95.0])
    crest = max(0.0, float(p95 - p50))
    dynamic_span = max(0.0, float(p95 - p15))
    burst_frac = float(np.mean(local_z >= 1.2))

    spike_raw = (
        0.55 * min(1.0, crest / 2.0)
        + 0.30 * min(1.0, max(0.0, float(p95)) / 2.5)
        + 0.15 * min(1.0, burst_frac / 0.25)
    )
    energy_spike_score = round(float(max(0.0, min(1.0, spike_raw))), 4)

    flat_frac = float(np.mean(np.abs(local_z - p50) <= 0.35))
    low_span = max(0.0, 1.0 - dynamic_span / 1.4)
    low_peak = max(0.0, 1.0 - max(0.0, float(p95)) / 1.2)
    monotone_raw = 0.45 * flat_frac + 0.35 * low_span + 0.20 * low_peak
    if crest >= 0.85 and p95 >= 1.3:
        monotone_raw *= 0.4
    monotone_ratio = round(float(max(0.0, min(1.0, monotone_raw))), 4)
    return energy_spike_score, monotone_ratio


_REACTION_HOOK_PHRASES: tuple[str, ...] = (
    "oh my god",
    "no way",
    "what the",
    "let's go",
    "lets go",
    "are you serious",
    "what happened",
    "bro ",
    "wait wait",
    "chat ",
    "insane",
    "crazy",
    "clutch",
    "wtf",
    "omg",
    "nah ",
    "yo ",
)


def _transcript_excitement_bonus(transcript: str) -> float:
    """Compute a bounded excitement hook bonus from punctuation, caps, and reaction phrases."""
    text = (transcript or "").strip()
    if not text:
        return 0.0
    exclamations = text.count("!") + text.count("?")
    punct_bonus = min(0.10, 0.03 * exclamations)
    lower = f" {text.lower()} "
    phrase_hits = sum(1 for phrase in _REACTION_HOOK_PHRASES if phrase in lower)
    phrase_bonus = min(0.10, 0.035 * phrase_hits)
    tokens = re.findall(r"[A-Za-z]{2,}", text)
    shout_words = sum(1 for tok in tokens if tok.isupper() and len(tok) >= 2)
    caps_bonus = min(0.06, 0.02 * shout_words)
    return round(float(min(0.20, punct_bonus + phrase_bonus + caps_bonus)), 4)


def _compute_speech_score(
    transcript: str,
    words: list[TranscriptWord],
    duration_seconds: float,
    target_seconds: float,
) -> float:
    if duration_seconds <= 0:
        return 0.0
    word_count = len(words) if words else len(transcript.split())
    if word_count == 0:
        return 0.1

    words_per_sec = word_count / duration_seconds
    density_score = min(1.0, words_per_sec / 2.6)

    # Burst cadence: measure densest 4s spoken run to reward sudden reactions.
    burst_bonus = 0.0
    if len(words) >= 6:
        max_run = 0
        left = 0
        for right, rw in enumerate(words):
            while left < right and (rw.end - words[left].start) > 4.0:
                left += 1
            max_run = max(max_run, right - left + 1)
        if max_run >= 8:
            burst_bonus = min(0.12, 0.02 * (max_run - 7))

    exclamations = transcript.count("!") + transcript.count("?")
    hook_bonus = min(0.25, 0.06 * exclamations) + 0.5 * _transcript_excitement_bonus(transcript)
    length_fit = max(0.0, 1.0 - abs(duration_seconds - target_seconds) / max(target_seconds, 1.0))
    raw = 0.55 * density_score + 0.18 * length_fit + hook_bonus + burst_bonus
    # Penalize sparse, un-punctuated cutscene/dialogue stretches
    if words_per_sec < 1.1 and exclamations == 0 and burst_bonus == 0.0:
        raw *= 0.78
    return round(float(max(0.0, min(1.0, raw))), 4)


def build_moment_candidates(
    peaks: list[EnergyPeak],
    segments: list[TranscriptSegment],
    times: np.ndarray,
    combined_z: np.ndarray,
    chunk_duration: float,
    moments_cfg: MomentsConfig,
) -> list[MomentCandidate]:
    """Merge audio energy peaks with speech-active windows and snap boundaries."""
    eff_cfg = _normalize_moments_bounds(moments_cfg)
    if not math.isfinite(chunk_duration) or chunk_duration < eff_cfg.min_clip_seconds - 1e-3:
        return []

    raw_windows: list[tuple[float, float, float | None, float]] = [
        (p.start, p.end, p.peak_time, p.audio_score) for p in peaks
    ]

    # Supplement with speech-dense windows in regions not covered by audio peaks
    if segments:
        step = max(1.0, eff_cfg.min_clip_seconds, eff_cfg.target_clip_seconds * 0.75)
        cursor = 0.0
        while cursor + eff_cfg.min_clip_seconds <= chunk_duration + 1e-3:
            w_end = min(chunk_duration, cursor + eff_cfg.target_clip_seconds)
            w_start = max(0.0, w_end - eff_cfg.target_clip_seconds)
            overlaps_existing = any(
                min(w_end, ex_end) - max(w_start, ex_start) > 0.35 * max(1e-3, (w_end - w_start))
                for ex_start, ex_end, _, _ in raw_windows
            )
            if not overlaps_existing:
                text, words = _collect_words_in_window(segments, w_start, w_end)
                word_cnt = len(words) if words else len(text.split())
                if word_cnt >= 6:
                    a_score = _window_audio_score(times, combined_z, w_start, w_end)
                    raw_windows.append((w_start, w_end, None, a_score))
            cursor += step

    candidates: list[MomentCandidate] = []
    for start, end, peak_t, a_score in raw_windows:
        snapped = _snap_to_transcript_boundaries(
            start,
            end,
            segments=segments,
            chunk_duration=chunk_duration,
            moments_cfg=eff_cfg,
        )
        if snapped is None:
            continue
        s_start, s_end = snapped
        dur = round(s_end - s_start, 3)
        transcript, words = _collect_words_in_window(segments, s_start, s_end)
        speech_score = _compute_speech_score(
            transcript=transcript,
            words=words,
            duration_seconds=dur,
            target_seconds=moments_cfg.target_clip_seconds,
        )
        # Recompute audio score & reaction dynamics cleanly if window shifted
        refined_a_score = max(a_score, _window_audio_score(times, combined_z, s_start, s_end))
        spike_score, mono_ratio = _window_energy_dynamics(times, combined_z, s_start, s_end)
        candidates.append(
            MomentCandidate(
                candidate_id=f"cand_{len(candidates) + 1:03d}",
                start_seconds=s_start,
                end_seconds=s_end,
                duration_seconds=dur,
                audio_score=refined_a_score,
                speech_score=speech_score,
                transcript=transcript,
                words=words,
                peak_time=peak_t,
                energy_spike_score=spike_score,
                monotone_ratio=mono_ratio,
            )
        )

    # Deduplicate overlapping candidates (keep higher dynamic reaction score)
    candidates.sort(
        key=lambda c: (
            0.40 * c.audio_score
            + 0.25 * float(c.energy_spike_score or 0.0)
            + 0.35 * c.speech_score
            - 0.20 * float(c.monotone_ratio or 0.0)
        ),
        reverse=True,
    )
    kept: list[MomentCandidate] = []
    for cand in candidates:
        overlaps = False
        for existing in kept:
            inter = min(cand.end_seconds, existing.end_seconds) - max(
                cand.start_seconds, existing.start_seconds
            )
            shorter = min(cand.duration_seconds, existing.duration_seconds)
            if inter > 0 and shorter > 0 and (inter / shorter) > 0.45:
                overlaps = True
                break
        if not overlaps:
            kept.append(cand)

    kept.sort(key=lambda c: c.start_seconds)
    return [
        MomentCandidate(
            candidate_id=f"cand_{idx:03d}",
            start_seconds=c.start_seconds,
            end_seconds=c.end_seconds,
            duration_seconds=c.duration_seconds,
            audio_score=c.audio_score,
            speech_score=c.speech_score,
            transcript=c.transcript,
            words=c.words,
            peak_time=c.peak_time,
            energy_spike_score=c.energy_spike_score,
            monotone_ratio=c.monotone_ratio,
        )
        for idx, c in enumerate(kept, start=1)
    ]


def _extract_json_payload(content: str) -> dict[str, Any]:
    return extract_json_payload(content, array_wrapper_key="scores")


def _heuristic_score_candidate(
    cand: MomentCandidate,
    brief_text: str = "",
    banned_keywords: Sequence[str] = (),
) -> ScoredMoment:
    matched_banned = find_banned_keyword_matches(cand.transcript, banned_keywords)
    if matched_banned:
        return ScoredMoment(
            candidate=cand,
            llm_score=0.0,
            composite_score=0.0,
            scoring_mode="campaign_banned_skip",
            hook_title=cand.transcript[:60].strip() or cand.candidate_id,
            reason=f"Skipped: matched banned keyword(s): {', '.join(matched_banned)}",
            tags=["banned_segment"],
        )

    brief_kws = extract_brief_keywords(brief_text) if brief_text else []
    has_dynamics = (
        cand.energy_spike_score is not None or cand.monotone_ratio is not None
    )
    if has_dynamics:
        spike = float(cand.energy_spike_score or 0.0)
        monotone = float(cand.monotone_ratio or 0.0)
        reaction_bonus = _transcript_excitement_bonus(cand.transcript)
        if brief_kws:
            hay = cand.transcript.lower()
            hits = [kw for kw in brief_kws if kw in hay]
            brief_score = min(1.0, len(hits) / max(1.0, min(len(brief_kws), 5) * 0.6))
            raw = (
                0.30 * cand.audio_score
                + 0.18 * spike
                + 0.22 * cand.speech_score
                + 0.30 * brief_score
                + 0.6 * reaction_bonus
                - 0.22 * monotone
            )
            composite = round(float(max(0.0, min(1.0, raw))), 4)
            reason = (
                f"Audio={cand.audio_score:.2f}, spike={spike:.2f}, "
                f"speech={cand.speech_score:.2f}, monotone={monotone:.2f}, "
                f"brief_match={brief_score:.2f} ({len(hits)} keyword hits)"
            )
            tags = ["campaign_brief"] + (
                ["reaction_peak"] if spike >= 0.45 else (["audio_peak"] if cand.peak_time is not None else ["speech_highlight"])
            )
        else:
            raw = (
                0.38 * cand.audio_score
                + 0.27 * spike
                + 0.35 * cand.speech_score
                + 0.7 * reaction_bonus
                - 0.22 * monotone
            )
            composite = round(float(max(0.0, min(1.0, raw))), 4)
            reason = (
                f"Audio={cand.audio_score:.2f}, spike={spike:.2f}, "
                f"speech={cand.speech_score:.2f}, monotone={monotone:.2f}"
            )
            tags = (
                ["reaction_peak"]
                if spike >= 0.45
                else (["audio_peak"] if cand.peak_time is not None else ["speech_highlight"])
            )
    elif brief_kws:
        hay = cand.transcript.lower()
        hits = [kw for kw in brief_kws if kw in hay]
        brief_score = min(1.0, len(hits) / max(1.0, min(len(brief_kws), 5) * 0.6))
        composite = round(0.40 * cand.audio_score + 0.25 * cand.speech_score + 0.35 * brief_score, 4)
        reason = (
            f"Audio energy={cand.audio_score:.2f}, speech_density={cand.speech_score:.2f}, "
            f"brief_match={brief_score:.2f} ({len(hits)} keyword hits)"
        )
        tags = ["campaign_brief"] + (["audio_peak"] if cand.peak_time is not None else ["speech_highlight"])
    else:
        composite = round(0.55 * cand.audio_score + 0.45 * cand.speech_score, 4)
        reason = f"Audio energy={cand.audio_score:.2f}, speech_density={cand.speech_score:.2f}"
        tags = ["audio_peak"] if cand.peak_time is not None else ["speech_highlight"]

    snippet = cand.transcript[:60].strip()
    raw_hook = snippet if snippet else f"High-energy moment ({cand.start_seconds:.0f}s)"
    hook_title = sanitize_title_profanity(raw_hook) or f"High-energy moment ({cand.start_seconds:.0f}s)"
    return ScoredMoment(
        candidate=cand,
        llm_score=None,
        composite_score=composite,
        scoring_mode="heuristic_fallback",
        hook_title=hook_title,
        reason=reason,
        tags=tags,
    )


def score_candidates_with_freellm(
    candidates: list[MomentCandidate],
    freellm_cfg: FreeLLMConfig | None = None,
    video_title: str = "",
    channel_name: str = "",
    campaign: CampaignBrief | None = None,
    brief_text: str | None = None,
    banned_keywords: Sequence[str] | None = None,
    *,
    ai_cfg: AIConfig | None = None,
) -> list[ScoredMoment]:
    """Score candidate windows via the configured AI provider, with heuristic fallback."""
    if not candidates:
        return []

    eff_brief = (
        brief_text.strip()
        if brief_text is not None
        else (campaign.brief_text.strip() if campaign is not None else "")
    )
    eff_banned = tuple(
        banned_keywords
        if banned_keywords is not None
        else (campaign.banned_keywords if campaign is not None else ())
    )

    effective_ai_cfg = coerce_ai_config(ai_cfg=ai_cfg, freellm_cfg=freellm_cfg)
    if effective_ai_cfg is None or not effective_ai_cfg.is_configured:
        logger.info("AI provider not configured; using heuristic audio+speech scoring fallback.")
        return [
            _heuristic_score_candidate(c, brief_text=eff_brief, banned_keywords=eff_banned)
            for c in candidates
        ]

    # Pre-filter banned segments locally so sponsor reads / banned clips never get picked
    banned_by_id: dict[str, list[str]] = {}
    eligible_candidates: list[MomentCandidate] = []
    for cand in candidates:
        hits = find_banned_keyword_matches(cand.transcript, eff_banned)
        if hits:
            banned_by_id[cand.candidate_id] = hits
        else:
            eligible_candidates.append(cand)

    if not eligible_candidates:
        return [
            _heuristic_score_candidate(c, brief_text=eff_brief, banned_keywords=eff_banned)
            for c in candidates
        ]

    candidate_summaries = [
        {
            "candidate_id": c.candidate_id,
            "start_seconds": c.start_seconds,
            "end_seconds": c.end_seconds,
            "duration_seconds": c.duration_seconds,
            "audio_score": c.audio_score,
            "speech_score": c.speech_score,
            "transcript": c.transcript[:1200],
        }
        for c in eligible_candidates
    ]

    if eff_brief or eff_banned:
        system_prompt = (
            "You are a viral short-form video editor (YouTube Shorts, Instagram Reels, TikTok) "
            "selecting clips for a pay-per-view clipping campaign. "
            "Prioritize segments that strongly match the campaign_brief, have a strong hook/payoff, "
            "and strictly skip (score=0.0) any segment that is off-topic or contains banned_keywords "
            "(such as sponsor reads or restricted topics). "
            "Write 100% brand-safe, advertiser-friendly titles and captions with zero profanity, "
            "swear words, or adult/NSFW phrasing. "
            "Return ONLY valid JSON of the form: "
            '{"scores": [{"candidate_id": "cand_001", "score": 0.85, '
            '"hook_title": "short catchy title", "reason": "1 sentence why", "tags": ["hype"]}]}'
        )
    else:
        system_prompt = (
            "You are a viral short-form video editor (YouTube Shorts, Instagram Reels, TikTok). "
            "Score each candidate clip window from 0.0 to 1.0 for standalone viral potential "
            "(strong hook, emotional reaction, humor/shock/hype, clear payoff). "
            "Write 100% brand-safe, advertiser-friendly titles and captions with zero profanity, "
            "swear words, or adult/NSFW phrasing. "
            "Return ONLY valid JSON of the form: "
            '{"scores": [{"candidate_id": "cand_001", "score": 0.85, '
            '"hook_title": "short catchy title", "reason": "1 sentence why", "tags": ["hype"]}]}'
        )
    user_payload: dict[str, Any] = {
        "channel_name": channel_name,
        "video_title": video_title,
        "candidates": candidate_summaries,
    }
    if eff_brief:
        user_payload["campaign_brief"] = eff_brief
    if eff_banned:
        user_payload["banned_keywords"] = list(eff_banned)

    llm_provider_label = "AI"
    use_legacy_freellm_timeout = ai_cfg is None and freellm_cfg is not None
    raw_timeout = int(
        getattr(effective_ai_cfg, "timeout_seconds", None)
        or DEFAULT_FREELM_TIMEOUT_SECONDS
    )
    eff_timeout = (
        max(DEFAULT_FREELM_TIMEOUT_SECONDS, raw_timeout)
        if use_legacy_freellm_timeout
        else min(DEFAULT_FREELM_TIMEOUT_SECONDS, max(10, raw_timeout))
    )
    by_id: dict[str, dict[str, Any]] = {}
    batch_size = 40
    batches = [
        candidate_summaries[i : i + batch_size]
        for i in range(0, len(candidate_summaries), batch_size)
    ]
    all_batches_failed = True
    last_exc: Exception | None = None
    client = UniversalLLMClient(
        effective_ai_cfg,
        max_retries=1,
        retry_backoff_seconds=0.5,
        http_post=requests.post,
    )
    for batch_summaries in batches:
        batch_payload: dict[str, Any] = {
            "channel_name": channel_name,
            "video_title": video_title,
            "candidates": batch_summaries,
        }
        if eff_brief:
            batch_payload["campaign_brief"] = eff_brief
        if eff_banned:
            batch_payload["banned_keywords"] = list(eff_banned)
        try:
            llm_resp = client.chat_json(
                system_prompt=system_prompt,
                user_prompt=json.dumps(batch_payload, ensure_ascii=False),
                temperature=effective_ai_cfg.temperature if effective_ai_cfg.temperature is not None else 0.2,
                timeout_seconds=eff_timeout,
                array_wrapper_key="scores",
                http_post=requests.post,
            )
            llm_provider_label = llm_resp.provider
            parsed = llm_resp.parsed_json or {}
            scores_list = parsed.get("scores", [])
            if isinstance(scores_list, list):
                all_batches_failed = False
                for item in scores_list:
                    if not isinstance(item, dict):
                        continue
                    cid = str(item.get("candidate_id", "")).strip()
                    if cid:
                        by_id[cid] = item
        except Exception as exc:
            last_exc = exc

    if all_batches_failed:
        secrets = effective_ai_cfg.all_known_secrets()
        logger.warning(
            "AI moment scoring failed (%s); falling back to heuristic scoring.",
            redact_secrets(str(last_exc or "empty response"), secrets),
        )
        return [
            _heuristic_score_candidate(c, brief_text=eff_brief, banned_keywords=eff_banned)
            for c in candidates
        ]

    scored: list[ScoredMoment] = []
    for cand in candidates:
        if cand.candidate_id in banned_by_id:
            scored.append(
                _heuristic_score_candidate(cand, brief_text=eff_brief, banned_keywords=eff_banned)
            )
            continue

        item = by_id.get(cand.candidate_id)
        if not item:
            scored.append(
                _heuristic_score_candidate(cand, brief_text=eff_brief, banned_keywords=eff_banned)
            )
            continue

        raw_score_val = _finite_float(item.get("score"), float("nan"))
        if not math.isfinite(raw_score_val):
            scored.append(
                _heuristic_score_candidate(cand, brief_text=eff_brief, banned_keywords=eff_banned)
            )
            continue
        raw_score = raw_score_val
        if raw_score > 1.0:
            raw_score = raw_score / 10.0
        llm_score = round(float(max(0.0, min(1.0, raw_score))), 4)
        composite = round(0.35 * cand.audio_score + 0.15 * cand.speech_score + 0.50 * llm_score, 4)
        hook_title = sanitize_title_profanity(
            str(item.get("hook_title") or cand.transcript[:60] or cand.candidate_id).strip()
        ) or cand.candidate_id
        reason = str(item.get("reason") or f"Scored by {llm_provider_label}").strip()
        raw_tags = item.get("tags")
        if isinstance(raw_tags, str):
            tags = [t.strip() for t in re.split(r"[\s,]+", raw_tags) if t.strip()][:5]
        elif isinstance(raw_tags, (list, tuple)):
            tags = [str(t).strip() for t in raw_tags if str(t).strip()][:5]
        else:
            tags = []
        # Guard against LLM picking a banned keyword in hook_title or transcript
        post_banned = find_banned_keyword_matches(f"{cand.transcript} {hook_title}", eff_banned)
        if post_banned:
            scored.append(
                ScoredMoment(
                    candidate=cand,
                    llm_score=0.0,
                    composite_score=0.0,
                    scoring_mode="campaign_banned_skip",
                    hook_title=hook_title,
                    reason=f"Skipped: matched banned keyword(s): {', '.join(post_banned)}",
                    tags=["banned_segment"],
                )
            )
            continue
        scored.append(
            ScoredMoment(
                candidate=cand,
                llm_score=llm_score,
                composite_score=composite,
                scoring_mode="hybrid_llm",
                hook_title=hook_title,
                reason=reason,
                tags=tags,
            )
        )
    return scored


score_candidates_with_llm = score_candidates_with_freellm


_MP4_COPY_VIDEO_CODECS = frozenset({"h264", "hevc", "h265", "mpeg4", "av1", "vp9"})
_MP4_COPY_AUDIO_CODECS = frozenset({"", "aac", "mp3", "ac3", "eac3", "opus"})


def probe_stream_codecs(video_path: Path) -> tuple[str, str]:
    """Return lowercase (video_codec, audio_codec) using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return "", ""
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return "", ""
    vcodec = ""
    acodec = ""
    for stream in data.get("streams") or []:
        ctype = str(stream.get("codec_type") or "").lower()
        cname = str(stream.get("codec_name") or "").lower()
        if ctype == "video" and not vcodec:
            vcodec = cname
        elif ctype == "audio" and not acodec:
            acodec = cname
    return vcodec, acodec


def probe_nearest_keyframe_before(
    video_path: Path,
    target_seconds: float,
    search_back_seconds: float = 15.0,
) -> float | None:
    """Return the latest video keyframe PTS <= target_seconds within search_back_seconds."""
    if target_seconds <= 0.05:
        return 0.0
    lo = max(0.0, float(target_seconds) - max(1.0, float(search_back_seconds)))
    hi = float(target_seconds) + 0.1
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-read_intervals",
        f"{lo:.3f}%{hi:.3f}",
        "-select_streams",
        "v:0",
        "-show_entries",
        "packet=pts_time,flags",
        "-of",
        "csv=p=0",
        str(video_path),
    ]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        return None
    keyframes: list[float] = []
    for line in proc.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        pts_raw, flags = parts[0], parts[1]
        if "K" not in flags:
            continue
        try:
            pts = float(pts_raw)
        except ValueError:
            continue
        if pts <= float(target_seconds) + 0.05:
            keyframes.append(pts)
    return max(keyframes) if keyframes else None


def cut_clip_with_sync(
    source_video: Path,
    output_path: Path,
    start_seconds: float,
    end_seconds: float,
    *,
    reencode: bool = False,
) -> CutClipResult:
    """Cut [start_seconds, end_seconds] using keyframe-aligned -c copy (with re-encode fallback)."""
    if end_seconds <= start_seconds:
        raise ValueError(f"Invalid clip bounds: start={start_seconds}, end={end_seconds}")

    target_dur = float(end_seconds) - float(start_seconds)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not reencode:
        vcodec, acodec = probe_stream_codecs(source_video)
        can_copy = (not vcodec or vcodec in _MP4_COPY_VIDEO_CODECS) and (
            acodec in _MP4_COPY_AUDIO_CODECS
        )
        if can_copy:
            kf = probe_nearest_keyframe_before(source_video, start_seconds)
            cut_start = (
                kf
                if (kf is not None and 0.0 <= (start_seconds - kf) <= 15.0)
                else start_seconds
            )
            copy_cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{cut_start:.3f}",
                "-to",
                f"{end_seconds:.3f}",
                "-i",
                str(source_video),
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
            proc = subprocess.run(copy_cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
            if proc.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 0:
                try:
                    actual_dur = get_video_duration(output_path)
                except Exception:
                    actual_dur = 0.0
                if actual_dur >= max(0.5, target_dur * 0.5):
                    trim_lead = max(0.0, float(start_seconds) - float(cut_start))
                    dur_excess = max(0.0, actual_dur - target_dur)
                    if kf is None and dur_excess > trim_lead:
                        trim_lead = dur_excess
                    trim_lead = round(min(max(0.0, actual_dur - 0.5), trim_lead), 3)
                    return CutClipResult(
                        clip_path=output_path,
                        requested_start_seconds=round(start_seconds, 3),
                        requested_end_seconds=round(end_seconds, 3),
                        actual_cut_start_seconds=round(cut_start, 3),
                        actual_duration_seconds=round(actual_dur, 3),
                        trim_lead_seconds=trim_lead,
                        used_stream_copy=True,
                    )
            logger.info(
                "Stream copy unavailable or incomplete for %s [%.2f-%.2f]; falling back to re-encode.",
                source_video.name,
                start_seconds,
                end_seconds,
            )

    reenc_path = cut_clip_ffmpeg(
        source_video=source_video,
        output_path=output_path,
        start_seconds=start_seconds,
        end_seconds=end_seconds,
        reencode=True,
    )
    try:
        actual_dur = get_video_duration(reenc_path)
    except Exception:
        actual_dur = target_dur
    return CutClipResult(
        clip_path=reenc_path,
        requested_start_seconds=round(start_seconds, 3),
        requested_end_seconds=round(end_seconds, 3),
        actual_cut_start_seconds=round(start_seconds, 3),
        actual_duration_seconds=round(actual_dur, 3),
        trim_lead_seconds=0.0,
        used_stream_copy=False,
    )


def cut_clip_ffmpeg(
    source_video: Path,
    output_path: Path,
    start_seconds: float,
    end_seconds: float,
    reencode: bool = True,
) -> Path:
    """Cut [start_seconds, end_seconds] from source_video into output_path using FFmpeg."""
    if end_seconds <= start_seconds:
        raise ValueError(f"Invalid clip bounds: start={start_seconds}, end={end_seconds}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start_seconds:.3f}",
        "-to",
        f"{end_seconds:.3f}",
        "-i",
        str(source_video),
    ]
    if reencode:
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "21",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
            ]
        )
    else:
        cmd.extend(["-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart"])
    cmd.append(str(output_path))

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg sub-clip cut failed for {source_video} [{start_seconds:.2f}-{end_seconds:.2f}]: "
            f"{proc.stderr.strip()}"
        )
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg produced empty clip at {output_path}")
    return output_path


def extract_best_moments(
    chunk_path: Path,
    moments_cfg: MomentsConfig,
    freellm_cfg: FreeLLMConfig | None = None,
    channel_name: str = "Local",
    channel_id: str = "local",
    video_id: str | None = None,
    video_title: str = "",
    source_url: str = "",
    output_dir: Path | None = None,
    whisper_model: Any | None = None,
    chunk_offset_seconds: float | None = None,
    drive_client: Any | None = None,
    campaign: CampaignBrief | None = None,
    brief_text: str | None = None,
    banned_keywords: Sequence[str] | None = None,
    ai_cfg: AIConfig | None = None,
    preloaded_history: Sequence[ClipHistoryEntry] | None = None,
    on_clip_extracted: Callable[[ExtractedClip], None] | None = None,
    groq_api_key: str | None = None,
    max_clips: int | None = None,
) -> list[ExtractedClip]:
    """Run the full Phase 2 best-moment detection & extraction pipeline on one chunk."""
    if max_clips is not None:
        try:
            cap_val = int(max_clips)
        except (TypeError, ValueError):
            cap_val = 0
        if cap_val <= 0:
            return []
        max_clips_limit: int | None = min(500, cap_val)
    else:
        max_clips_limit = None

    chunk_path = Path(chunk_path)
    chunk_duration = get_video_duration(chunk_path)
    eff_moments_cfg = _normalize_moments_bounds(moments_cfg)
    if not math.isfinite(chunk_duration) or chunk_duration < eff_moments_cfg.min_clip_seconds - 1e-3:
        logger.info(
            "Skipping chunk %s: duration %.2fs < min_clip_seconds %.2fs.",
            chunk_path.name,
            chunk_duration if math.isfinite(chunk_duration) else 0.0,
            eff_moments_cfg.min_clip_seconds,
        )
        return []

    resolved_video_id = video_id or chunk_path.stem
    resolved_title = video_title or chunk_path.stem
    base_clips_dir = Path(output_dir or eff_moments_cfg.clips_dir)
    dest_dir = base_clips_dir / _slugify(channel_name)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if campaign is not None:
        eff_min = max(1.0, min(600.0, _finite_float(campaign.min_seconds, eff_moments_cfg.min_clip_seconds)))
        eff_max = max(eff_min, min(600.0, _finite_float(campaign.max_seconds, eff_moments_cfg.max_clip_seconds)))
        eff_target = max(eff_min, min(eff_max, eff_moments_cfg.target_clip_seconds))
        eff_moments_cfg = replace(
            eff_moments_cfg,
            min_clip_seconds=eff_min,
            max_clip_seconds=eff_max,
            target_clip_seconds=eff_target,
        )

    resolved_offset = (
        float(chunk_offset_seconds)
        if chunk_offset_seconds is not None
        else infer_chunk_offset_seconds(chunk_path)
    )
    history_file = moments_cfg.clip_history_file or (base_clips_dir.parent / "clip_history.json")
    stage_root = base_clips_dir.parent
    local_stage_dirs = [
        base_clips_dir,
        stage_root / "aclips",
        stage_root / "cclips",
        stage_root / "pclips",
        stage_root / "uploaded",
    ]
    known_history: list[ClipHistoryEntry]
    if preloaded_history is not None:
        known_history = list(preloaded_history) if moments_cfg.deduplicate_clips else []
    else:
        known_history = (
            load_extraction_dedup_history(
                history_file=history_file,
                local_stage_dirs=local_stage_dirs,
                drive_client=drive_client,
            )
            if moments_cfg.deduplicate_clips
            else []
        )

    if moments_cfg.deduplicate_clips and known_history and chunk_duration > 0:
        chunk_start = resolved_offset
        chunk_end = resolved_offset + chunk_duration
        covered_intervals: list[tuple[float, float]] = []
        for entry in known_history:
            if entry.video_id != resolved_video_id:
                continue
            lo = max(chunk_start, float(entry.start_sec))
            hi = min(chunk_end, float(entry.end_sec))
            if hi > lo:
                covered_intervals.append((lo, hi))
        if covered_intervals:
            covered_intervals.sort()
            merged_spans: list[tuple[float, float]] = []
            cur_lo, cur_hi = covered_intervals[0]
            for lo, hi in covered_intervals[1:]:
                if lo <= cur_hi:
                    cur_hi = max(cur_hi, hi)
                else:
                    merged_spans.append((cur_lo, cur_hi))
                    cur_lo, cur_hi = lo, hi
            merged_spans.append((cur_lo, cur_hi))
            covered_secs = sum(hi - lo for lo, hi in merged_spans)
            coverage_ratio = covered_secs / chunk_duration

            cursor = chunk_start
            max_uncovered_gap = 0.0
            for lo, hi in merged_spans:
                max_uncovered_gap = max(max_uncovered_gap, lo - cursor)
                cursor = max(cursor, hi)
            max_uncovered_gap = max(max_uncovered_gap, chunk_end - cursor)

            if coverage_ratio >= eff_moments_cfg.dedup_overlap_ratio and (
                max_uncovered_gap < eff_moments_cfg.min_clip_seconds or coverage_ratio >= 0.85
            ):
                logger.info(
                    "Skipping already-covered chunk %s for video_id=%s "
                    "(coverage=%.0f%%, max_uncovered_gap=%.1fs < min_clip=%.1fs).",
                    chunk_path.name,
                    resolved_video_id,
                    coverage_ratio * 100.0,
                    max_uncovered_gap,
                    eff_moments_cfg.min_clip_seconds,
                )
                return []

    with tempfile.TemporaryDirectory(prefix="clipforge_moment_") as tmp_dir:
        wav_path = Path(tmp_dir) / f"{chunk_path.stem}.wav"
        has_audio = extract_audio_wav(chunk_path, wav_path)
        if not has_audio:
            return []

        peaks, times, combined_z = detect_audio_energy_peaks(
            wav_path=wav_path,
            chunk_duration=chunk_duration,
            moments_cfg=eff_moments_cfg,
        )
        eff_groq_key = (
            groq_api_key
            if groq_api_key is not None
            else (os.getenv("GROQ_API_KEY", "").strip() or None)
        )
        use_windowed = (
            bool(eff_moments_cfg.windowed_transcription)
            and whisper_model is None
            and chunk_duration > 180.0
        )
        if use_windowed:
            windows = build_candidate_transcription_windows(
                peaks=peaks,
                chunk_duration=chunk_duration,
                moments_cfg=eff_moments_cfg,
            )
            segments, language = transcribe_windows_with_words(
                wav_path=wav_path,
                windows=windows,
                moments_cfg=eff_moments_cfg,
                whisper_model=whisper_model,
                groq_api_key=eff_groq_key,
            )
        elif whisper_model is None and eff_moments_cfg.use_groq_whisper and eff_groq_key:
            full_windows = build_candidate_transcription_windows(
                peaks=[],
                chunk_duration=chunk_duration,
                moments_cfg=eff_moments_cfg,
                min_probe_windows=0,
            )
            segments, language = transcribe_windows_with_words(
                wav_path=wav_path,
                windows=full_windows or [(0.0, chunk_duration)],
                moments_cfg=eff_moments_cfg,
                whisper_model=whisper_model,
                groq_api_key=eff_groq_key,
            )
        else:
            segments, language = transcribe_audio_with_words(
                wav_path=wav_path,
                moments_cfg=eff_moments_cfg,
                whisper_model=whisper_model,
            )

    candidates = build_moment_candidates(
        peaks=peaks,
        segments=segments,
        times=times,
        combined_z=combined_z,
        chunk_duration=chunk_duration,
        moments_cfg=eff_moments_cfg,
    )
    if not candidates:
        logger.info("No candidate moments found in %s.", chunk_path.name)
        return []

    scored = score_candidates_with_freellm(
        candidates=candidates,
        freellm_cfg=freellm_cfg,
        video_title=resolved_title,
        channel_name=channel_name,
        campaign=campaign,
        brief_text=brief_text,
        banned_keywords=banned_keywords,
        ai_cfg=ai_cfg,
    )

    selected = [
        item
        for item in scored
        if item.scoring_mode != "campaign_banned_skip"
        and item.composite_score >= eff_moments_cfg.min_score_threshold
    ]
    # Evaluate highest-scoring candidates first during dedup so best non-duplicate moments win
    selected.sort(key=lambda item: (-item.composite_score, item.candidate.start_seconds))
    logger.info(
        "Chunk %s: %d candidates scored, %d passed threshold %.2f.",
        chunk_path.name,
        len(scored),
        len(selected),
        eff_moments_cfg.min_score_threshold,
    )

    non_duplicate_selected: list[ScoredMoment] = []
    working_history = list(known_history)
    for item in selected:
        cand = item.candidate
        abs_start = round(resolved_offset + cand.start_seconds, 3)
        abs_end = round(resolved_offset + cand.end_seconds, 3)
        if moments_cfg.deduplicate_clips and is_duplicate_clip(
            video_id=resolved_video_id,
            start_sec=abs_start,
            end_sec=abs_end,
            history=working_history,
            overlap_ratio=moments_cfg.dedup_overlap_ratio,
        ):
            logger.info(
                "Skipping duplicate clip for video_id=%s [%.2fs-%.2fs] "
                "(overlap >= %.0f%% with existing clip history).",
                resolved_video_id,
                abs_start,
                abs_end,
                moments_cfg.dedup_overlap_ratio * 100.0,
            )
            continue
        non_duplicate_selected.append(item)
        working_history.append(
            ClipHistoryEntry(
                video_id=resolved_video_id,
                start_sec=abs_start,
                end_sec=abs_end,
                stage="aclips",
            )
        )

    if max_clips_limit is not None and len(non_duplicate_selected) > max_clips_limit:
        non_duplicate_selected = non_duplicate_selected[:max_clips_limit]

    non_duplicate_selected.sort(key=lambda item: item.candidate.start_seconds)

    extracted: list[ExtractedClip] = []
    new_history_entries: list[ClipHistoryEntry] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    base_clip_id = f"{_slugify(channel_name)}_{_slugify(resolved_video_id)}_{_slugify(chunk_path.stem)}"
    seq = 1

    for item in non_duplicate_selected:
        cand = item.candidate
        while (dest_dir / f"{base_clip_id}_m{seq:02d}.mp4").exists() or (
            dest_dir / f"{base_clip_id}_m{seq:02d}.json"
        ).exists():
            seq += 1
        clip_id = f"{base_clip_id}_m{seq:02d}"
        seq += 1
        clip_path = dest_dir / f"{clip_id}.mp4"
        meta_path = dest_dir / f"{clip_id}.json"

        abs_start = round(resolved_offset + cand.start_seconds, 3)
        abs_end = round(resolved_offset + cand.end_seconds, 3)

        cut_res = cut_clip_with_sync(
            source_video=chunk_path,
            output_path=clip_path,
            start_seconds=cand.start_seconds,
            end_seconds=cand.end_seconds,
            reencode=moments_cfg.reencode_clips,
        )

        # Shift word timestamps relative to cand.start_seconds (0.0s after Stage 2 trim_lead_seconds trim)
        relative_words = [
            {
                "word": w.word,
                "start": round(max(0.0, w.start - cand.start_seconds), 3),
                "end": round(max(0.0, w.end - cand.start_seconds), 3),
                "probability": w.probability,
            }
            for w in cand.words
        ]

        record = ExtractedClip(
            clip_id=clip_id,
            clip_path=clip_path,
            metadata_path=meta_path,
            channel_name=channel_name,
            channel_id=channel_id,
            video_id=resolved_video_id,
            video_title=resolved_title,
            source_url=source_url,
            chunk_filename=chunk_path.name,
            start_seconds=cand.start_seconds,
            end_seconds=cand.end_seconds,
            duration_seconds=cand.duration_seconds,
            audio_score=cand.audio_score,
            speech_score=cand.speech_score,
            llm_score=item.llm_score,
            composite_score=item.composite_score,
            scoring_mode=item.scoring_mode,
            hook_title=item.hook_title,
            reason=item.reason,
            tags=item.tags,
            language=language,
            transcript=cand.transcript,
            words=relative_words,
            created_at=now_iso,
            start_sec=abs_start,
            end_sec=abs_end,
            campaign_id=campaign.id if campaign is not None else "",
            campaign_name=campaign.name if campaign is not None else "",
            trim_lead_seconds=cut_res.trim_lead_seconds,
            target_duration_seconds=round(cand.duration_seconds, 3),
            stream_copied=cut_res.used_stream_copy,
        )

        payload = asdict(record)
        payload["clip_path"] = str(clip_path)
        payload["metadata_path"] = str(meta_path)
        payload["video_id"] = resolved_video_id
        payload["start_sec"] = abs_start
        payload["end_sec"] = abs_end
        if campaign is not None:
            payload["campaign_id"] = campaign.id
            payload["campaign_name"] = campaign.name
            payload["marketplace"] = campaign.marketplace
            if campaign.required_hashtags:
                payload["tags"] = list(
                    dict.fromkeys([t.lstrip("#") for t in campaign.required_hashtags] + list(item.tags))
                )
        meta_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        extracted.append(record)
        accepted = True
        if on_clip_extracted is not None:
            if on_clip_extracted(record) is False:
                accepted = False
        if accepted:
            new_history_entries.append(
                ClipHistoryEntry(
                    video_id=resolved_video_id,
                    start_sec=abs_start,
                    end_sec=abs_end,
                    clip_name=clip_id,
                    created_at=now_iso,
                    stage="aclips",
                )
            )

    if new_history_entries:
        record_clips_in_history(history_file, new_history_entries)

    return extracted
