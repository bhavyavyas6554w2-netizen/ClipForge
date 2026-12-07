"""ClipForge scanner package: YouTube scanner, downloader, chunker, moment extractor & Top-6 selector."""

from clipforge.scanner.chunker import ChunkResult, get_video_duration, split_into_chunks
from clipforge.scanner.downloader import download_video
from clipforge.scanner.moment_extractor import (
    EnergyPeak,
    ExtractedClip,
    MomentCandidate,
    ScoredMoment,
    TranscriptSegment,
    TranscriptWord,
    build_moment_candidates,
    cut_clip_ffmpeg,
    detect_audio_energy_peaks,
    extract_audio_wav,
    extract_best_moments,
    score_candidates_with_freellm,
    transcribe_audio_with_words,
)
from clipforge.scanner.selector import (
    ClipCandidateRecord,
    RankedClip,
    SelectionResult,
    rank_clips,
    select_top_clips_from_drive,
    select_top_clips_from_local,
)
from clipforge.scanner.youtube_scanner import (
    ScannedVideo,
    build_rss_url,
    fetch_channel_rss,
    scan_channel,
    scan_channels_sequentially,
)

__all__ = [
    "ChunkResult",
    "ClipCandidateRecord",
    "EnergyPeak",
    "ExtractedClip",
    "MomentCandidate",
    "RankedClip",
    "ScannedVideo",
    "ScoredMoment",
    "SelectionResult",
    "TranscriptSegment",
    "TranscriptWord",
    "build_moment_candidates",
    "build_rss_url",
    "cut_clip_ffmpeg",
    "detect_audio_energy_peaks",
    "download_video",
    "extract_audio_wav",
    "extract_best_moments",
    "fetch_channel_rss",
    "get_video_duration",
    "rank_clips",
    "scan_channel",
    "scan_channels_sequentially",
    "score_candidates_with_freellm",
    "select_top_clips_from_drive",
    "select_top_clips_from_local",
    "split_into_chunks",
    "transcribe_audio_with_words",
]
