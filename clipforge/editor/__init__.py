"""ClipForge editing module (Phase 3: facecam layouts, word subtitles, branding, Cclips output)."""

from clipforge.editor.branding import (
    create_end_card_png,
    create_watermark_png,
    load_brand_logo_image,
    resolve_watermark_xy,
)
from clipforge.editor.facecam import (
    SUPPORTED_LAYOUTS,
    DetectedFaceBox,
    FacecamDetectionResult,
    FacecamRegion,
    build_facecam_filter_graph,
    detect_facecam_region,
    normalize_facecam_layout,
)
from clipforge.editor.fonts import (
    FONT_PRESETS,
    SUPPORTED_FONT_NAMES,
    FontSpec,
    ResolvedFont,
    resolve_font,
)
from clipforge.editor.music import (
    MusicFilterGraph,
    ResolvedMusicFile,
    build_music_audio_filter,
    resolve_music_file,
    select_music_track,
)
from clipforge.editor.pipeline import (
    EditedClipResult,
    edit_clip,
    edit_clip_from_drive,
    probe_video_info,
    upload_edited_clip_to_cclips,
)
from clipforge.editor.subtitles import (
    OptionalOverlayFilterRenderer,
    SubtitleLine,
    SubtitleWord,
    generate_ass_subtitles,
    group_words_into_lines,
    prepare_subtitles_for_clip,
)

__all__ = [
    "DetectedFaceBox",
    "EditedClipResult",
    "FONT_PRESETS",
    "FacecamDetectionResult",
    "FacecamRegion",
    "FontSpec",
    "MusicFilterGraph",
    "OptionalOverlayFilterRenderer",
    "ResolvedFont",
    "ResolvedMusicFile",
    "SUPPORTED_FONT_NAMES",
    "SUPPORTED_LAYOUTS",
    "SubtitleLine",
    "SubtitleWord",
    "build_facecam_filter_graph",
    "build_music_audio_filter",
    "create_end_card_png",
    "create_watermark_png",
    "detect_facecam_region",
    "edit_clip",
    "edit_clip_from_drive",
    "generate_ass_subtitles",
    "group_words_into_lines",
    "load_brand_logo_image",
    "normalize_facecam_layout",
    "prepare_subtitles_for_clip",
    "probe_video_info",
    "resolve_font",
    "resolve_music_file",
    "resolve_watermark_xy",
    "select_music_track",
    "upload_edited_clip_to_cclips",
]
