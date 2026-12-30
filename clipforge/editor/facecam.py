"""Phase 3 Step 7: MediaPipe + OpenCV facecam auto-detector and 6-layout renderer."""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

import numpy as np
import requests
from PIL import Image, ImageDraw

from clipforge.config import FacecamConfig, PROJECT_ROOT
from clipforge.editor.branding import (
    escape_ffmpeg_drawtext_literal,
    sanitize_render_text,
    strip_creator_name_suffixes,
)
from clipforge.editor.subtitles import escape_ffmpeg_filter_path

try:
    import cv2  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - headless system lib failure
    cv2 = None  # type: ignore[assignment]
    _CV2_IMPORT_ERROR: Exception | None = exc
else:
    _CV2_IMPORT_ERROR = None

try:
    import mediapipe as mp  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - headless system lib failure
    mp = None  # type: ignore[assignment]
    _MP_IMPORT_ERROR: Exception | None = exc
else:
    _MP_IMPORT_ERROR = None

logger = logging.getLogger(__name__)

BLAZEFACE_MODEL_URLS = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite",
    "https://huggingface.co/litert-community/MediaPipe-FaceDetector-BlazeFace-Short-Range/resolve/main/blaze_face_short_range.tflite",
)

LAYOUT_ALIASES: dict[str, str] = {
    "round": "round",
    "circle": "round",
    "square": "square",
    "rounded": "square",
    "rounded_square": "square",
    "pip": "square",
    "top_half": "top_half",
    "half_top": "top_half",
    "half_video_half_facecam_top": "top_half",
    "bottom_half": "bottom_half",
    "half_bottom": "bottom_half",
    "half_reversed": "bottom_half",
    "left_split": "left_split",
    "split_left": "left_split",
    "left_right": "left_split",
    "left_right_split": "left_split",
    "right_split": "right_split",
    "split_right": "right_split",
    "left_right_reversed": "right_split",
    "right_left_split": "right_split",
}

SUPPORTED_LAYOUTS = (
    "round",
    "square",
    "top_half",
    "bottom_half",
    "left_split",
    "right_split",
)


def _even(value: int, minimum: int = 2) -> int:
    val = max(minimum, int(round(value)))
    return val if val % 2 == 0 else val - 1 if val - 1 >= minimum else val + 1


def normalize_facecam_layout(layout: str) -> str:
    """Normalize any layout name or alias into one of the 6 canonical layout keys."""
    key = layout.strip().lower().replace("-", "_").replace(" ", "_")
    if key in LAYOUT_ALIASES:
        return LAYOUT_ALIASES[key]
    raise ValueError(
        f"Unsupported facecam layout '{layout}'. Expected one of: {', '.join(SUPPORTED_LAYOUTS)}"
    )


WEBCAM_SCAN_ZONES: tuple[tuple[str, float, float, float, float], ...] = (
    ("top_left", 0.00, 0.00, 0.42, 0.46),
    ("mid_left", 0.00, 0.20, 0.42, 0.78),
    ("bottom_left", 0.00, 0.54, 0.42, 1.00),
    ("top_right", 0.58, 0.00, 1.00, 0.46),
    ("mid_right", 0.58, 0.20, 1.00, 0.78),
    ("bottom_right", 0.58, 0.54, 1.00, 1.00),
    ("top_center", 0.28, 0.00, 0.72, 0.40),
    ("bottom_center", 0.28, 0.60, 0.72, 1.00),
)


@dataclass(frozen=True)
class DetectedFaceBox:
    """Single detected face bounding box in pixel coordinates."""

    x: int
    y: int
    width: int
    height: int
    confidence: float


@dataclass(frozen=True)
class FacecamRegion:
    """Detected static webcam overlay crop rectangle in source pixel coordinates."""

    x: int
    y: int
    width: int
    height: int
    confidence: float
    frame_hits: int
    total_sampled: int
    zone: str = "full"


@dataclass(frozen=True)
class FacecamDetectionResult:
    """Result of scanning a video clip for a static baked-in facecam."""

    found: bool
    region: FacecamRegion | None
    source_width: int
    source_height: int
    detector_backend: str
    reason: str
    facecam_zone: str = "none"
    detections_found: int = 0
    cluster_stability: float = 0.0
    subject_hint_x: float | None = None


class FrameFaceDetector(Protocol):
    """Protocol for single-frame RGB face detectors."""

    backend_name: str

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        """Detect faces in an HxWx3 uint8 RGB frame."""


def ensure_blazeface_model(
    model_path: Path,
    *,
    max_total_seconds: float = 25.0,
) -> Path | None:
    """Ensure blaze_face_short_range.tflite is cached locally; return None if offline or timed out."""
    model_path = Path(model_path)
    if model_path.is_file() and model_path.stat().st_size > 10_000:
        return model_path

    repo_fallback = PROJECT_ROOT / "assets" / "models" / "blaze_face_short_range.tflite"
    if (
        repo_fallback != model_path
        and repo_fallback.is_file()
        and repo_fallback.stat().st_size > 10_000
    ):
        logger.debug("Using repo-local BlazeFace model at %s", repo_fallback)
        return repo_fallback

    model_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = model_path.with_suffix(".tflite.tmp")
    deadline = time.monotonic() + max(5.0, float(max_total_seconds))
    for url in BLAZEFACE_MODEL_URLS:
        remaining = deadline - time.monotonic()
        if remaining <= 0.5:
            logger.warning("BlazeFace model download exceeded %.0fs total budget.", max_total_seconds)
            break
        req_timeout = (min(5.0, remaining), min(10.0, remaining))
        try:
            logger.info("Downloading MediaPipe BlazeFace model from %s...", url)
            resp = requests.get(url, timeout=req_timeout)
            resp.raise_for_status()
            if len(resp.content) < 10_000:
                continue
            tmp_path.write_bytes(resp.content)
            tmp_path.replace(model_path)
            return model_path
        except Exception as exc:
            logger.warning("Failed to download BlazeFace model from %s: %s", url, exc)
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
    return None


class _MediaPipeTasksFaceDetector:
    """MediaPipe Tasks Vision FaceDetector (mediapipe >= 0.10 / 1.3+)."""

    backend_name = "mediapipe_tasks"

    def __init__(self, model_path: Path, min_confidence: float = 0.5) -> None:
        base_options = mp.tasks.BaseOptions(model_asset_path=str(model_path))
        options = mp.tasks.vision.FaceDetectorOptions(
            base_options=base_options,
            running_mode=mp.tasks.vision.RunningMode.IMAGE,
            min_detection_confidence=min_confidence,
        )
        self._detector = mp.tasks.vision.FaceDetector.create_from_options(options)

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb_frame))
        res = self._detector.detect(mp_image)
        boxes: list[DetectedFaceBox] = []
        for det in getattr(res, "detections", None) or []:
            bbox = det.bounding_box
            score = float(det.categories[0].score) if det.categories else 0.5
            boxes.append(
                DetectedFaceBox(
                    x=int(bbox.origin_x),
                    y=int(bbox.origin_y),
                    width=max(1, int(bbox.width)),
                    height=max(1, int(bbox.height)),
                    confidence=score,
                )
            )
        return boxes

    def close(self) -> None:
        close_fn = getattr(self._detector, "close", None)
        if callable(close_fn):
            close_fn()


class _MediaPipeSolutionsFaceDetector:
    """Legacy MediaPipe solutions.face_detection fallback for older environments."""

    backend_name = "mediapipe_solutions"

    def __init__(self, min_confidence: float = 0.5) -> None:
        self._det = mp.solutions.face_detection.FaceDetection(  # type: ignore[attr-defined]
            model_selection=1,
            min_detection_confidence=min_confidence,
        )

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        h, w = rgb_frame.shape[:2]
        res = self._det.process(rgb_frame)
        boxes: list[DetectedFaceBox] = []
        for det in getattr(res, "detections", None) or []:
            rel = det.location_data.relative_bounding_box
            score = float(det.score[0]) if det.score else 0.5
            boxes.append(
                DetectedFaceBox(
                    x=max(0, int(rel.xmin * w)),
                    y=max(0, int(rel.ymin * h)),
                    width=max(1, int(rel.width * w)),
                    height=max(1, int(rel.height * h)),
                    confidence=score,
                )
            )
        return boxes

    def close(self) -> None:
        self._det.close()


class _OpenCVHaarFaceDetector:
    """OpenCV Haar cascade fallback (frontal + alt2 + profile + CLAHE) for offline or dark/small faces."""

    backend_name = "opencv_haar"

    def __init__(self, *, min_size: int = 36, include_profile: bool = True) -> None:
        if cv2 is None:
            raise RuntimeError(f"OpenCV unavailable: {_CV2_IMPORT_ERROR}")
        cascades_dir = Path(cv2.data.haarcascades)
        cascade_path = cascades_dir / "haarcascade_frontalface_default.xml"
        if not cascade_path.is_file():
            raise FileNotFoundError(f"OpenCV Haar cascade missing: {cascade_path}")
        self._min_size = max(24, int(min_size))
        self._frontal = cv2.CascadeClassifier(str(cascade_path))
        alt2_path = cascades_dir / "haarcascade_frontalface_alt2.xml"
        self._alt2 = cv2.CascadeClassifier(str(alt2_path)) if alt2_path.is_file() else None
        prof_path = cascades_dir / "haarcascade_profileface.xml"
        self._profile = (
            cv2.CascadeClassifier(str(prof_path))
            if (include_profile and prof_path.is_file())
            else None
        )
        self._clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))

    def detect(self, rgb_frame: np.ndarray, *, dark_boost: bool = False) -> list[DetectedFaceBox]:
        gray = cv2.cvtColor(rgb_frame, cv2.COLOR_RGB2GRAY)
        use_clahe = dark_boost and float(np.mean(gray)) < 115.0
        primary_gray = self._clahe.apply(gray) if use_clahe else gray

        candidates: list[DetectedFaceBox] = []
        min_sz = (self._min_size, self._min_size)
        for x, y, w, h in self._frontal.detectMultiScale(
            primary_gray, scaleFactor=1.12, minNeighbors=5, minSize=min_sz
        ):
            candidates.append(
                DetectedFaceBox(x=int(x), y=int(y), width=int(w), height=int(h), confidence=0.66)
            )
        if not candidates and self._alt2 is not None:
            for x, y, w, h in self._alt2.detectMultiScale(
                primary_gray, scaleFactor=1.12, minNeighbors=5, minSize=min_sz
            ):
                candidates.append(
                    DetectedFaceBox(x=int(x), y=int(y), width=int(w), height=int(h), confidence=0.68)
                )
        if not candidates and use_clahe and primary_gray is not gray:
            for x, y, w, h in self._frontal.detectMultiScale(
                gray, scaleFactor=1.12, minNeighbors=5, minSize=min_sz
            ):
                candidates.append(
                    DetectedFaceBox(x=int(x), y=int(y), width=int(w), height=int(h), confidence=0.65)
                )
        if not candidates and self._profile is not None:
            for x, y, w, h in self._profile.detectMultiScale(
                primary_gray, scaleFactor=1.14, minNeighbors=7, minSize=min_sz
            ):
                candidates.append(
                    DetectedFaceBox(x=int(x), y=int(y), width=int(w), height=int(h), confidence=0.58)
                )
            if not candidates:
                flipped = cv2.flip(primary_gray, 1)
                fw = primary_gray.shape[1]
                for x, y, w, h in self._profile.detectMultiScale(
                    flipped, scaleFactor=1.14, minNeighbors=7, minSize=min_sz
                ):
                    candidates.append(
                        DetectedFaceBox(
                            x=int(fw - x - w),
                            y=int(y),
                            width=int(w),
                            height=int(h),
                            confidence=0.58,
                        )
                    )
        return _nms_face_boxes(candidates, iou_threshold=0.4)

    def close(self) -> None:
        return None


class _NoOpFaceDetector:
    """Safe center-crop fallback when neither MediaPipe nor OpenCV Haar can initialize."""

    backend_name = "center_crop_fallback"

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        return []

    def close(self) -> None:
        return None


def _box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ax1, ay1 = ax0 + aw, ay0 + ah
    bx1, by1 = bx0 + bw, by0 + bh
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    iw, ih = max(0.0, ix1 - ix0), max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / max(union, 1e-6)


def _nms_face_boxes(boxes: list[DetectedFaceBox], iou_threshold: float = 0.45) -> list[DetectedFaceBox]:
    if len(boxes) <= 1:
        return boxes
    ordered = sorted(boxes, key=lambda b: b.confidence, reverse=True)
    kept: list[DetectedFaceBox] = []
    for box in ordered:
        b_rect = (float(box.x), float(box.y), float(box.width), float(box.height))
        if any(
            _box_iou(b_rect, (float(k.x), float(k.y), float(k.width), float(k.height))) > iou_threshold
            for k in kept
        ):
            continue
        kept.append(box)
    return kept


def _classify_facecam_zone(norm_cx: float, norm_cy: float) -> str:
    if norm_cx < 0.36:
        if norm_cy < 0.34:
            return "top_left"
        if norm_cy > 0.66:
            return "bottom_left"
        return "mid_left"
    if norm_cx > 0.64:
        if norm_cy < 0.34:
            return "top_right"
        if norm_cy > 0.66:
            return "bottom_right"
        return "mid_right"
    if norm_cy < 0.34:
        return "top_center"
    if norm_cy > 0.66:
        return "bottom_center"
    return "center"


def _build_face_detector(facecam_cfg: FacecamConfig, *, min_confidence_override: float | None = None) -> Any:
    """Create the best available MediaPipe or OpenCV face detector with graceful fallback."""
    eff_conf = (
        float(min_confidence_override)
        if min_confidence_override is not None
        else float(facecam_cfg.min_detection_confidence)
    )
    if mp is not None:
        if hasattr(mp, "tasks") and hasattr(mp.tasks, "vision"):
            try:
                default_model = (
                    facecam_cfg.model_path
                    or (PROJECT_ROOT / "assets" / "models" / "blaze_face_short_range.tflite")
                )
                resolved_model = ensure_blazeface_model(default_model)
                if resolved_model is not None:
                    return _MediaPipeTasksFaceDetector(
                        model_path=resolved_model,
                        min_confidence=eff_conf,
                    )
            except Exception as exc:
                logger.warning(
                    "MediaPipe Tasks FaceDetector initialization failed (%s); trying fallbacks.",
                    exc,
                )

        if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_detection"):
            try:
                return _MediaPipeSolutionsFaceDetector(min_confidence=eff_conf)
            except Exception as exc:
                logger.warning(
                    "MediaPipe Solutions FaceDetection failed (%s); trying OpenCV Haar.",
                    exc,
                )
    else:
        logger.warning(
            "MediaPipe library unavailable (%s); falling back to OpenCV Haar face detector.",
            _MP_IMPORT_ERROR,
        )

    logger.warning("MediaPipe BlazeFace unavailable; falling back to OpenCV Haar face detector.")
    try:
        return _OpenCVHaarFaceDetector()
    except Exception as exc:
        logger.warning(
            "OpenCV Haar face detector unavailable (%s); falling back to center-crop mode.",
            exc,
        )
        return _NoOpFaceDetector()


def _refine_webcam_box_with_edges(
    frame_gray: np.ndarray,
    est_x: int,
    est_y: int,
    est_w: int,
    est_h: int,
    face_bounds: tuple[int, int, int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Use OpenCV Sobel gradients to snap estimated crop bounds to nearby webcam box edges."""
    img_h, img_w = frame_gray.shape[:2]
    pad_x = max(12, int(est_w * 0.2))
    pad_y = max(12, int(est_h * 0.2))

    # Look for strong vertical lines near left/right edges and horizontal lines near top/bottom
    sobel_x = np.abs(cv2.Sobel(frame_gray, cv2.CV_32F, 1, 0, ksize=3))
    sobel_y = np.abs(cv2.Sobel(frame_gray, cv2.CV_32F, 0, 1, ksize=3))

    y0 = max(0, est_y)
    y1 = min(img_h, est_y + est_h)
    x0 = max(0, est_x)
    x1 = min(img_w, est_x + est_w)

    final_x0, final_x1 = x0, x1
    final_y0, final_y1 = y0, y1

    if y1 > y0 + 10:
        col_profile = sobel_x[y0:y1, :].mean(axis=0)
        mean_col = float(np.mean(col_profile)) + 1e-5
        l_lo, l_hi = max(0, est_x - pad_x), min(img_w - 1, est_x + pad_x)
        if face_bounds is not None:
            l_hi = min(l_hi, max(l_lo, face_bounds[0] - 8))
        if l_hi > l_lo:
            best_lx = l_lo + int(np.argmax(col_profile[l_lo:l_hi]))
            if col_profile[best_lx] > 2.2 * mean_col:
                final_x0 = best_lx
        r_lo, r_hi = max(final_x0 + 32, est_x + est_w - pad_x), min(img_w, est_x + est_w + pad_x)
        if face_bounds is not None:
            r_lo = max(r_lo, min(r_hi, face_bounds[2] + 8))
        if r_hi > r_lo:
            best_rx = r_lo + int(np.argmax(col_profile[r_lo:r_hi]))
            if col_profile[best_rx] > 2.2 * mean_col:
                final_x1 = best_rx

    if final_x1 > final_x0 + 10:
        row_profile = sobel_y[:, final_x0:final_x1].mean(axis=1)
        mean_row = float(np.mean(row_profile)) + 1e-5
        t_lo, t_hi = max(0, est_y - pad_y), min(img_h - 1, est_y + pad_y)
        if face_bounds is not None:
            t_hi = min(t_hi, max(t_lo, face_bounds[1] - 10))
        if t_hi > t_lo:
            best_ty = t_lo + int(np.argmax(row_profile[t_lo:t_hi]))
            if row_profile[best_ty] > 2.2 * mean_row:
                final_y0 = best_ty
        b_lo, b_hi = max(final_y0 + 32, est_y + est_h - pad_y), min(img_h, est_y + est_h + pad_y)
        if face_bounds is not None:
            b_lo = max(b_lo, min(b_hi, face_bounds[3] + 10))
        if b_hi > b_lo:
            best_by = b_lo + int(np.argmax(row_profile[b_lo:b_hi]))
            if row_profile[best_by] > 2.2 * mean_row:
                final_y1 = best_by

    w = _even(max(32, final_x1 - final_x0), minimum=32)
    h = _even(max(32, final_y1 - final_y0), minimum=32)
    fx = max(0, min(img_w - w, final_x0))
    fy = max(0, min(img_h - h, final_y0))
    return _even(fx, minimum=0), _even(fy, minimum=0), min(w, _even(img_w)), min(h, _even(img_h))


@dataclass(frozen=True)
class _NormFaceObservation:
    frame_idx: int
    cx: float
    cy: float
    wn: float
    hn: float
    confidence: float
    zone: str
    is_haar: bool = False


def _scan_edge_zones_on_frame(
    rgb: np.ndarray,
    frame_idx: int,
    zone_detector: Any,
    src_w: int,
    src_h: int,
    *,
    upscale: float = 2.0,
    is_haar: bool = False,
    zones: tuple[tuple[str, float, float, float, float], ...] = WEBCAM_SCAN_ZONES,
) -> list[_NormFaceObservation]:
    """Scan all 6 streaming webcam positions + top/bottom center using upscaled edge-zone crops."""
    observations: list[_NormFaceObservation] = []
    for zone_name, zx0, zy0, zx1, zy1 in zones:
        cx0 = max(0, int(round(zx0 * src_w)))
        cy0 = max(0, int(round(zy0 * src_h)))
        cx1 = min(src_w, int(round(zx1 * src_w)))
        cy1 = min(src_h, int(round(zy1 * src_h)))
        cw = cx1 - cx0
        ch = cy1 - cy0
        if cw < 32 or ch < 32:
            continue

        crop = rgb[cy0:cy1, cx0:cx1]
        eff_scale = float(upscale)
        if is_haar:
            # Cap Haar upscaled crop side at <=860px so fallback scans stay <1.5s while keeping small faces >=36px
            eff_scale = min(eff_scale, max(1.0, 860.0 / float(max(cw, ch))))
        if eff_scale > 1.01:
            up_w = max(64, int(round(cw * eff_scale)))
            up_h = max(64, int(round(ch * eff_scale)))
            probe_img = cv2.resize(crop, (up_w, up_h), interpolation=cv2.INTER_CUBIC)
            inv_scale = 1.0 / eff_scale
        else:
            probe_img = crop
            inv_scale = 1.0

        if is_haar:
            boxes = zone_detector.detect(probe_img, dark_boost=True)
        else:
            boxes = zone_detector.detect(probe_img)

        for box in boxes:
            fw = float(box.width) * inv_scale
            fh = float(box.height) * inv_scale
            if fw < src_w * 0.025 or fh < src_h * 0.035:
                continue
            aspect = fw / max(fh, 1e-3)
            if aspect < 0.45 or aspect > 2.2:
                continue
            fx = cx0 + (float(box.x) * inv_scale)
            fy = cy0 + (float(box.y) * inv_scale)
            norm_cx = (fx + 0.5 * fw) / float(src_w)
            norm_cy = (fy + 0.5 * fh) / float(src_h)
            observations.append(
                _NormFaceObservation(
                    frame_idx=frame_idx,
                    cx=norm_cx,
                    cy=norm_cy,
                    wn=fw / float(src_w),
                    hn=fh / float(src_h),
                    confidence=float(box.confidence),
                    zone=zone_name,
                    is_haar=is_haar,
                )
            )
    return observations


def _dedup_frame_observations(observations: list[_NormFaceObservation]) -> list[_NormFaceObservation]:
    """Deduplicate overlapping detections within the same sampled frame via IoU NMS."""
    by_frame: dict[int, list[_NormFaceObservation]] = {}
    for obs in observations:
        by_frame.setdefault(obs.frame_idx, []).append(obs)

    out: list[_NormFaceObservation] = []
    for f_idx in sorted(by_frame):
        frame_obs = sorted(
            by_frame[f_idx],
            key=lambda o: (
                0 if not o.is_haar else 1,
                -o.confidence,
                0 if o.zone != "full" else 1,
            ),
        )
        kept: list[_NormFaceObservation] = []
        for obs in frame_obs:
            rect = (obs.cx - 0.5 * obs.wn, obs.cy - 0.5 * obs.hn, obs.wn, obs.hn)
            if any(
                _box_iou(rect, (k.cx - 0.5 * k.wn, k.cy - 0.5 * k.hn, k.wn, k.hn)) > 0.42
                for k in kept
            ):
                continue
            kept.append(obs)
        out.extend(kept)
    return out


def _cluster_observations(
    observations: list[_NormFaceObservation],
) -> list[list[_NormFaceObservation]]:
    """Cluster spatial detections across frames to separate static webcams from moving characters."""
    clusters: list[list[_NormFaceObservation]] = []
    for item in observations:
        matched_cluster: list[_NormFaceObservation] | None = None
        best_dist = 1e9
        for cluster in clusters:
            mean_cx = float(np.mean([c.cx for c in cluster]))
            mean_cy = float(np.mean([c.cy for c in cluster]))
            mean_wn = float(np.mean([c.wn for c in cluster]))
            dist = math.hypot(item.cx - mean_cx, item.cy - mean_cy)
            size_diff = abs(item.wn - mean_wn) / max(mean_wn, 1e-4)
            if dist <= 0.13 and size_diff <= 0.70 and dist < best_dist:
                best_dist = dist
                matched_cluster = cluster
        if matched_cluster is not None:
            matched_cluster.append(item)
        else:
            clusters.append([item])
    return clusters


def _select_best_cluster(
    clusters: list[list[_NormFaceObservation]],
    sampled_count: int,
) -> list[_NormFaceObservation] | None:
    if not clusters:
        return None
    min_hits = max(2, int(math.ceil(sampled_count * 0.3))) if sampled_count >= 4 else 1

    def _score_cluster(cl: list[_NormFaceObservation]) -> tuple[int, float]:
        unique_frames = len({c.frame_idx for c in cl})
        std_x = float(np.std([c.cx for c in cl]))
        std_y = float(np.std([c.cy for c in cl]))
        med_cx = float(np.median([c.cx for c in cl]))
        med_cy = float(np.median([c.cy for c in cl]))
        med_area = float(np.median([c.wn * c.hn for c in cl]))
        zone = _classify_facecam_zone(med_cx, med_cy)
        is_edge_zone = zone != "center"
        stability = max(0.0, 1.0 - max(std_x, std_y) / 0.14)
        mean_conf = float(np.mean([c.confidence for c in cl]))
        haar_only = all(c.is_haar for c in cl)
        req_hits = max(min_hits, int(math.ceil(sampled_count * 0.4))) if (haar_only and sampled_count >= 5) else min_hits
        stationary_ok = max(std_x, std_y) <= (0.09 if haar_only else 0.14)
        eligible = (
            1
            if (unique_frames >= req_hits and stationary_ok and not (not is_edge_zone and med_area > 0.02))
            else 0
        )
        zone_bonus = 1.25 if is_edge_zone else 0.75
        return (eligible, unique_frames * mean_conf * (0.5 + 0.5 * stability) * zone_bonus)

    return max(clusters, key=_score_cluster)


def detect_facecam_region(
    video_path: Path,
    facecam_cfg: FacecamConfig,
    detector: FrameFaceDetector | None = None,
    *,
    enable_zone_scan: bool | None = None,
) -> FacecamDetectionResult:
    """Sample frames from video_path via OpenCV and detect a static baked-in facecam."""
    video_path = Path(video_path)
    if not video_path.is_file():
        raise FileNotFoundError(f"Video not found for facecam detection: {video_path}")

    if cv2 is None:
        logger.warning(
            "OpenCV unavailable (%s); skipping facecam detection and using center-crop.",
            _CV2_IMPORT_ERROR,
        )
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=0,
            source_height=0,
            detector_backend="unavailable",
            reason=f"OpenCV unavailable: {_CV2_IMPORT_ERROR}",
        )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open video: {video_path}")

    use_zone_scan = (detector is None) if enable_zone_scan is None else bool(enable_zone_scan)

    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if src_w <= 0 or src_h <= 0:
            return FacecamDetectionResult(
                found=False,
                region=None,
                source_width=src_w,
                source_height=src_h,
                detector_backend="none",
                reason="Invalid video dimensions",
            )

        num_samples = max(3, int(facecam_cfg.sample_frames))
        if frame_count > num_samples:
            indices = np.linspace(
                max(0, int(frame_count * 0.06)),
                max(1, int(frame_count * 0.94) - 1),
                num=num_samples,
                dtype=int,
            )
            sample_indices = sorted(set(int(i) for i in indices))
        else:
            sample_indices = list(range(max(1, frame_count)))

        owned_detector = detector is None
        active_detector = detector or _build_face_detector(facecam_cfg)
        backend_name = getattr(active_detector, "backend_name", "custom")

        zone_detector: Any = None
        if use_zone_scan:
            if detector is not None:
                zone_detector = detector
            elif backend_name == "mediapipe_tasks":
                crop_conf = max(0.28, min(float(facecam_cfg.min_detection_confidence), 0.35))
                if abs(crop_conf - float(facecam_cfg.min_detection_confidence)) > 0.02:
                    zone_detector = _build_face_detector(
                        facecam_cfg, min_confidence_override=crop_conf
                    )
                else:
                    zone_detector = active_detector
            else:
                zone_detector = active_detector

        raw_observations: list[_NormFaceObservation] = []
        sampled_grays: list[np.ndarray] = []
        sampled_rgbs: list[tuple[int, np.ndarray]] = []
        sampled_count = 0

        try:
            for sample_pos, idx in enumerate(sample_indices):
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, bgr = cap.read()
                if not ok or bgr is None:
                    continue
                sampled_count += 1
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                sampled_grays.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
                if use_zone_scan and backend_name != "opencv_haar":
                    sampled_rgbs.append((sample_pos, rgb))

                full_boxes = active_detector.detect(rgb)
                for box in full_boxes:
                    cx = (box.x + 0.5 * box.width) / float(src_w)
                    cy = (box.y + 0.5 * box.height) / float(src_h)
                    wn = box.width / float(src_w)
                    hn = box.height / float(src_h)
                    raw_observations.append(
                        _NormFaceObservation(
                            frame_idx=sample_pos,
                            cx=cx,
                            cy=cy,
                            wn=wn,
                            hn=hn,
                            confidence=float(box.confidence),
                            zone="full",
                            is_haar=(backend_name == "opencv_haar"),
                        )
                    )

                if use_zone_scan and zone_detector is not None and getattr(zone_detector, "backend_name", "") != "center_crop_fallback":
                    raw_observations.extend(
                        _scan_edge_zones_on_frame(
                            rgb=rgb,
                            frame_idx=sample_pos,
                            zone_detector=zone_detector,
                            src_w=src_w,
                            src_h=src_h,
                            upscale=2.0,
                            is_haar=(getattr(zone_detector, "backend_name", "") == "opencv_haar"),
                        )
                    )
        finally:
            if owned_detector:
                if zone_detector is not None and zone_detector is not active_detector:
                    close_z = getattr(zone_detector, "close", None)
                    if callable(close_z):
                        close_z()
                close_fn = getattr(active_detector, "close", None)
                if callable(close_fn):
                    close_fn()
    finally:
        cap.release()

    deduped = _dedup_frame_observations(raw_observations)
    clusters = _cluster_observations(deduped)
    best_cluster = _select_best_cluster(clusters, sampled_count)
    min_hits = max(2, int(math.ceil(sampled_count * 0.3))) if sampled_count >= 4 else 1

    # If BlazeFace found too few hits (e.g. small/dark/angled streamer cam), run OpenCV Haar 2x edge fallback
    need_haar_fallback = (
        use_zone_scan
        and sampled_rgbs
        and (
            best_cluster is None
            or len({c.frame_idx for c in best_cluster}) < min_hits
            or max(float(np.std([c.cx for c in best_cluster])), float(np.std([c.cy for c in best_cluster]))) > 0.14
            or (
                _classify_facecam_zone(
                    float(np.median([c.cx for c in best_cluster])),
                    float(np.median([c.cy for c in best_cluster])),
                )
                == "center"
                and float(np.median([c.wn * c.hn for c in best_cluster])) > 0.015
            )
        )
    )
    if need_haar_fallback:
        try:
            haar_det = _OpenCVHaarFaceDetector(min_size=32, include_profile=True)
            try:
                haar_obs: list[_NormFaceObservation] = []
                # Probe a 3-frame spread across all zones first to isolate active webcam zones quickly
                probe_step = max(1, len(sampled_rgbs) // 3)
                probe_frames = sampled_rgbs[::probe_step][:4]
                probe_hits: list[_NormFaceObservation] = []
                for sample_pos, rgb in probe_frames:
                    probe_hits.extend(
                        _scan_edge_zones_on_frame(
                            rgb=rgb,
                            frame_idx=sample_pos,
                            zone_detector=haar_det,
                            src_w=src_w,
                            src_h=src_h,
                            upscale=2.0,
                            is_haar=True,
                        )
                    )
                haar_obs.extend(probe_hits)
                hit_zone_names = {h.zone for h in probe_hits}
                if hit_zone_names:
                    probe_frame_ids = {sp for sp, _ in probe_frames}
                    active_zones = tuple(z for z in WEBCAM_SCAN_ZONES if z[0] in hit_zone_names)
                    for sample_pos, rgb in sampled_rgbs:
                        if sample_pos in probe_frame_ids:
                            continue
                        haar_obs.extend(
                            _scan_edge_zones_on_frame(
                                rgb=rgb,
                                frame_idx=sample_pos,
                                zone_detector=haar_det,
                                src_w=src_w,
                                src_h=src_h,
                                upscale=2.0,
                                is_haar=True,
                                zones=active_zones,
                            )
                        )
                if haar_obs:
                    deduped = _dedup_frame_observations(deduped + haar_obs)
                    clusters = _cluster_observations(deduped)
                    best_cluster = _select_best_cluster(clusters, sampled_count)
                    if best_cluster and any(c.is_haar for c in best_cluster):
                        backend_name = f"{backend_name}+opencv_haar_zone"
            finally:
                haar_det.close()
        except Exception as exc:
            logger.debug("OpenCV Haar zone fallback skipped: %s", exc)

    total_detections = len(deduped)
    if sampled_count == 0 or not deduped or best_cluster is None:
        logger.info(
            "Facecam scan complete: found=False facecam_zone=none detections_found=%d "
            "cluster_stability=0.000 crop_box=None backend=%s reason=no_faces",
            total_detections,
            backend_name,
        )
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason="No faces detected in sampled frames",
            facecam_zone="none",
            detections_found=total_detections,
            cluster_stability=0.0,
        )

    unique_hits = len({c.frame_idx for c in best_cluster})
    haar_only_cluster = all(c.is_haar for c in best_cluster)
    eff_min_hits = max(min_hits, int(math.ceil(sampled_count * 0.4))) if (haar_only_cluster and sampled_count >= 5) else min_hits
    if unique_hits < eff_min_hits:
        logger.info(
            "Facecam scan complete: found=False facecam_zone=none detections_found=%d "
            "hits=%d/%d cluster_stability=0.000 crop_box=None backend=%s reason=too_few_hits",
            total_detections,
            unique_hits,
            sampled_count,
            backend_name,
        )
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason=f"Face appeared in too few frames ({unique_hits}/{sampled_count})",
            facecam_zone="none",
            detections_found=total_detections,
            cluster_stability=0.0,
        )

    std_x = float(np.std([c.cx for c in best_cluster]))
    std_y = float(np.std([c.cy for c in best_cluster]))
    max_std = max(std_x, std_y)
    stability = round(max(0.0, 1.0 - max_std / 0.16), 4)
    max_allowed_std = 0.09 if haar_only_cluster else 0.16
    if max_std > max_allowed_std:
        logger.info(
            "Facecam scan complete: found=False facecam_zone=none detections_found=%d "
            "cluster_stability=%.3f crop_box=None backend=%s reason=non_stationary",
            total_detections,
            stability,
            backend_name,
        )
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason=f"Detected face is not stationary (std_x={std_x:.3f}, std_y={std_y:.3f})",
            facecam_zone="none",
            detections_found=total_detections,
            cluster_stability=stability,
        )

    med_cx = float(np.median([c.cx for c in best_cluster])) * src_w
    med_cy = float(np.median([c.cy for c in best_cluster])) * src_h
    med_fw = float(np.median([c.wn for c in best_cluster])) * src_w
    med_fh = float(np.median([c.hn for c in best_cluster])) * src_h
    mean_conf = float(np.mean([c.confidence for c in best_cluster]))

    # Expand intelligently around the detected face to frame head + shoulders cleanly
    est_w = int(round(max(med_fw * 2.35, src_w * 0.11)))
    est_h = int(round(max(med_fh * 2.55, src_h * 0.14)))
    est_w = min(max(est_w, int(round(est_h * 0.92))), int(src_w * 0.48))
    est_h = min(est_h, int(src_h * 0.58))

    est_x = int(round(med_cx - 0.5 * est_w))
    est_y = int(round(med_cy - 0.38 * est_h))
    # Ensure forehead headroom and chin/shoulder clearance are preserved
    face_x0 = int(round(med_cx - 0.55 * med_fw))
    face_x1 = int(round(med_cx + 0.55 * med_fw))
    face_y0 = int(round(med_cy - 0.65 * med_fh))
    face_y1 = int(round(med_cy + 0.65 * med_fh))
    est_y = min(est_y, int(round(face_y0 - 0.18 * med_fh)))
    if est_y + est_h < face_y1 + int(round(0.20 * med_fh)):
        est_h = min(int(src_h * 0.58), (face_y1 + int(round(0.20 * med_fh))) - max(0, est_y))

    est_x = max(0, min(src_w - est_w, est_x))
    est_y = max(0, min(src_h - est_h, est_y))

    if sampled_grays:
        mean_gray = np.mean(np.stack(sampled_grays, axis=0), axis=0).astype(np.uint8)
        rx, ry, rw, rh = _refine_webcam_box_with_edges(
            mean_gray,
            est_x,
            est_y,
            est_w,
            est_h,
            face_bounds=(face_x0, face_y0, face_x1, face_y1),
        )
    else:
        rx, ry, rw, rh = _even(est_x, 0), _even(est_y, 0), _even(est_w, 32), _even(est_h, 32)

    norm_cx = med_cx / float(src_w)
    norm_cy = med_cy / float(src_h)
    norm_fw = med_fw / float(src_w)
    norm_fh = med_fh / float(src_h)
    face_area_ratio = norm_fw * norm_fh
    box_area_ratio = (rw * rh) / float(max(1, src_w * src_h))
    zone_label = _classify_facecam_zone(norm_cx, norm_cy)
    centered_subject = (0.34 <= norm_cx <= 0.66) and (0.26 <= norm_cy <= 0.70)

    if max(norm_fw, norm_fh) > 0.42 or face_area_ratio > 0.085 or box_area_ratio > 0.34:
        logger.info(
            "Facecam scan complete: found=False facecam_zone=%s detections_found=%d "
            "cluster_stability=%.3f crop_box=None backend=%s reason=full_frame_talking_head",
            zone_label,
            total_detections,
            stability,
            backend_name,
        )
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason=(
                f"Full-frame talking-head detected (face_area={face_area_ratio:.3f}, "
                f"box_area={box_area_ratio:.3f}); skipping facecam crop"
            ),
            facecam_zone=zone_label,
            detections_found=total_detections,
            cluster_stability=stability,
            subject_hint_x=round(norm_cx, 4),
        )

    if centered_subject and (face_area_ratio > 0.015 or box_area_ratio > 0.10):
        logger.info(
            "Facecam scan complete: found=False facecam_zone=%s detections_found=%d "
            "cluster_stability=%.3f crop_box=None backend=%s reason=centered_subject",
            zone_label,
            total_detections,
            stability,
            backend_name,
        )
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason=(
                f"Centered subject without corner/edge webcam inset "
                f"(cx={norm_cx:.2f}, cy={norm_cy:.2f}); skipping facecam crop"
            ),
            facecam_zone=zone_label,
            detections_found=total_detections,
            cluster_stability=stability,
            subject_hint_x=round(norm_cx, 4),
        )

    region = FacecamRegion(
        x=rx,
        y=ry,
        width=rw,
        height=rh,
        confidence=round(mean_conf, 4),
        frame_hits=unique_hits,
        total_sampled=sampled_count,
        zone=zone_label,
    )
    logger.info(
        "Facecam scan complete: found=True facecam_zone=%s detections_found=%d hits=%d/%d "
        "cluster_stability=%.3f crop_box=(%d,%d,%d,%d) backend=%s",
        zone_label,
        total_detections,
        unique_hits,
        sampled_count,
        stability,
        rx,
        ry,
        rw,
        rh,
        backend_name,
    )
    return FacecamDetectionResult(
        found=True,
        region=region,
        source_width=src_w,
        source_height=src_h,
        detector_backend=backend_name,
        reason=f"Static facecam region detected in {zone_label}",
        facecam_zone=zone_label,
        detections_found=total_detections,
        cluster_stability=stability,
    )


def create_facecam_mask_png(
    size: int,
    layout: str,
    radius: int,
    out_path: Path,
) -> Path:
    """Create a smooth anti-aliased RGBA alpha mask PNG for round or square facecam overlays."""
    canonical = normalize_facecam_layout(layout)
    size = _even(size, minimum=32)
    scale = 2
    hi = size * scale
    mask = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(mask)

    if canonical == "round":
        draw.ellipse((0, 0, hi - 1, hi - 1), fill=255)
    else:
        clamped_r = max(0, min(radius * scale, hi // 2))
        if clamped_r > 0:
            draw.rounded_rectangle((0, 0, hi - 1, hi - 1), radius=clamped_r, fill=255)
        else:
            draw.rectangle((0, 0, hi - 1, hi - 1), fill=255)

    alpha = mask.resize((size, size), resample=Image.Resampling.LANCZOS)
    rgba = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    rgba.putalpha(alpha)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(out_path, format="PNG")
    return out_path


def create_facecam_border_png(
    size: int,
    layout: str,
    radius: int,
    out_path: Path,
    border_width: int = 5,
    border_color: tuple[int, int, int, int] = (255, 255, 255, 235),
) -> Path:
    """Create a crisp anti-aliased border ring PNG for round/square PiP facecams."""
    canonical = normalize_facecam_layout(layout)
    size = _even(size, minimum=32)
    scale = 2
    hi = size * scale
    bw = max(2, border_width * scale)

    canvas = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    if canonical == "round":
        draw.ellipse((0, 0, hi - 1, hi - 1), outline=border_color, width=bw)
    else:
        clamped_r = max(0, min(radius * scale, hi // 2))
        if clamped_r > 0:
            draw.rounded_rectangle((0, 0, hi - 1, hi - 1), radius=clamped_r, outline=border_color, width=bw)
        else:
            draw.rectangle((0, 0, hi - 1, hi - 1), outline=border_color, width=bw)

    resized = canvas.resize((size, size), resample=Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    resized.save(out_path, format="PNG")
    return out_path


def resolve_facecam_xy(
    canvas_w: int,
    canvas_h: int,
    cam_size: int,
    facecam_cfg: FacecamConfig,
) -> tuple[int, int]:
    """Compute (x, y) pixel placement for PiP facecam overlays."""
    if facecam_cfg.x_offset is not None and facecam_cfg.y_offset is not None:
        x = max(0, min(canvas_w - cam_size, int(facecam_cfg.x_offset)))
        y = max(0, min(canvas_h - cam_size, int(facecam_cfg.y_offset)))
        return x, y

    mx = max(0, int(facecam_cfg.margin_x))
    my = max(0, int(facecam_cfg.margin_y))
    pos = facecam_cfg.position.strip().lower().replace("-", "_")

    if pos == "top_left":
        x, y = mx, my
    elif pos == "top_center":
        x, y = (canvas_w - cam_size) // 2, my
    elif pos == "bottom_left":
        x, y = mx, canvas_h - cam_size - my
    elif pos == "bottom_right":
        x, y = canvas_w - cam_size - mx, canvas_h - cam_size - my
    elif pos == "bottom_center":
        x, y = (canvas_w - cam_size) // 2, canvas_h - cam_size - my
    elif pos == "center":
        x, y = (canvas_w - cam_size) // 2, (canvas_h - cam_size) // 2
    else:  # default: top_right
        x, y = canvas_w - cam_size - mx, my

    return max(0, min(canvas_w - cam_size, x)), max(0, min(canvas_h - cam_size, y))


def _build_full_bleed_crop_filter(
    input_label: str,
    output_label: str,
    target_w: int,
    target_h: int,
    subject_hint_x: float | None = None,
) -> str:
    """Scale and smart-crop a frame to fill the full 9:16 canvas with zero blur bars."""
    if subject_hint_x is not None and 0.05 <= subject_hint_x <= 0.95:
        x_expr = f"max(0\\,min(iw-ow\\,round({subject_hint_x:.4f}*iw-ow/2)))"
        return (
            f"{input_label}scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h}:{x_expr}:(ih-oh)/2,setsar=1{output_label}"
        )
    return (
        f"{input_label}scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
        f"crop={target_w}:{target_h},setsar=1{output_label}"
    )


def resolve_creator_tag_norm_xy(
    canvas_w: int,
    canvas_h: int,
    facecam_cfg: FacecamConfig,
    canonical_layout: str,
) -> tuple[float, float]:
    """Compute normalized (cx, cy) center coordinates in [0.0, 1.0] for the creator name pill."""
    def _clamp(val: float, lo: float, hi: float) -> float:
        return max(lo, min(hi, float(val)))

    pos = str(getattr(facecam_cfg, "creator_tag_position", "below_cam") or "below_cam").strip().lower().replace("-", "_")
    if pos == "custom":
        raw_x = float(getattr(facecam_cfg, "creator_tag_x", 0.5))
        raw_y = float(getattr(facecam_cfg, "creator_tag_y", 0.36))
        cx = _clamp(raw_x if math.isfinite(raw_x) else 0.5, 0.0, 1.0)
        cy = _clamp(raw_y if math.isfinite(raw_y) else 0.36, 0.0, 1.0)
        return cx, cy

    if pos == "top_left":
        return 0.16, 0.08
    if pos == "top_right":
        return 0.84, 0.08
    if pos == "bottom_left":
        return 0.16, 0.80
    if pos == "bottom_right":
        return 0.84, 0.80

    # Default: "below_cam" — positioned cleanly beneath PiP or inside split facecam pane
    if canonical_layout in {"round", "square"}:
        size_ratio = _clamp(facecam_cfg.size_ratio, 0.14, 0.55)
        cam_size = _even(int(round(canvas_w * size_ratio)), 64)
        cam_x, cam_y = resolve_facecam_xy(canvas_w, canvas_h, cam_size, facecam_cfg)
        cx_norm = _clamp((cam_x + cam_size / 2.0) / float(max(1, canvas_w)), 0.14, 0.86)
        gap_px = max(24.0, canvas_h * 0.018)
        if cam_y + cam_size + gap_px + 22.0 > canvas_h - 40.0:
            cy_px = cam_y - gap_px
        else:
            cy_px = cam_y + cam_size + gap_px
        cy_norm = _clamp(cy_px / float(max(1, canvas_h)), 0.04, 0.96)
        return cx_norm, cy_norm

    split_ratio = _clamp(facecam_cfg.split_ratio, 0.25, 0.75)
    if canonical_layout == "top_half":
        return 0.5, _clamp(split_ratio - 0.045, 0.06, 0.94)
    if canonical_layout == "bottom_half":
        return 0.5, _clamp((1.0 - split_ratio) + 0.045, 0.06, 0.94)
    if canonical_layout == "left_split":
        return _clamp(split_ratio / 2.0, 0.14, 0.86), 0.74
    if canonical_layout == "right_split":
        return _clamp(1.0 - split_ratio / 2.0, 0.14, 0.86), 0.74
    return 0.5, 0.36


def _resolve_drawtext_fontfile(font_path: Path | None = None) -> Path | None:
    candidates: list[Path] = []
    if font_path is not None:
        candidates.append(Path(font_path))
    candidates.extend(
        [
            PROJECT_ROOT / "assets" / "fonts" / "Inter-Bold.ttf",
            PROJECT_ROOT / "assets" / "fonts" / "Montserrat-Bold.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
            Path(r"C:\Windows\Fonts\segoeuib.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ]
    )
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def build_creator_tag_drawtext_filter(
    *,
    input_label: str,
    output_label: str,
    target_w: int,
    target_h: int,
    facecam_cfg: FacecamConfig,
    canonical_layout: str,
    creator_handle: str,
    font_path: Path | None = None,
) -> str | None:
    """Build an FFmpeg drawtext filter burning the base creator name pill at exact layout coordinates."""
    if not getattr(facecam_cfg, "creator_tag_enabled", True):
        return None
    raw_name = strip_creator_name_suffixes(creator_handle)
    if not raw_name:
        return None
    fontfile = _resolve_drawtext_fontfile(font_path)
    safe_label = sanitize_render_text(raw_name, font_path=fontfile) or raw_name
    escaped_text = escape_ffmpeg_drawtext_literal(safe_label)
    if not escaped_text:
        return None

    cx_norm, cy_norm = resolve_creator_tag_norm_xy(target_w, target_h, facecam_cfg, canonical_layout)
    cx_px = int(round(cx_norm * target_w))
    cy_px = int(round(cy_norm * target_h))
    fontsize = max(14, int(round(target_w * 0.028)))
    boxborderw = max(6, int(round(target_w * 0.011)))
    margin_px = max(12, int(round(target_w * 0.018)))

    raw_bg_op = getattr(facecam_cfg, "creator_tag_bg_opacity", 0.70)
    bg_opacity = (
        max(0.0, min(1.0, float(raw_bg_op)))
        if isinstance(raw_bg_op, (int, float)) and math.isfinite(float(raw_bg_op))
        else 0.70
    )
    box_opts = (
        f"box=1:boxcolor=black@{bg_opacity:.2f}:boxborderw={boxborderw}:"
        if bg_opacity > 0.001
        else "box=0:"
    )

    font_opt = (
        f"fontfile='{escape_ffmpeg_filter_path(fontfile)}':"
        if fontfile is not None
        else ""
    )
    return (
        f"{input_label}drawtext=expansion=none:{font_opt}text='{escaped_text}':"
        f"fontcolor=white:fontsize={fontsize}:"
        f"{box_opts}"
        f"shadowcolor=black@0.85:shadowx=1:shadowy=2:"
        f"x=max({margin_px}\\,min(w-tw-{margin_px}\\,{cx_px}-tw/2)):"
        f"y=max({margin_px}\\,min(h-th-{margin_px}\\,{cy_px}-th/2))"
        f"{output_label}"
    )


def build_facecam_filter_graph(
    source_w: int,
    source_h: int,
    target_w: int,
    target_h: int,
    facecam_cfg: FacecamConfig,
    detection: FacecamDetectionResult,
    work_dir: Path,
    input_index_start: int = 1,
    source_label: str = "[0:v]",
    fps: int = 30,
    creator_handle: str | None = None,
    font_path: Path | None = None,
) -> tuple[list[str], list[Path], str, str]:
    """Build FFmpeg filter_complex chains for 9:16 vertical framing + all 6 facecam layouts.

    Returns:
        (filter_chains, extra_image_inputs, output_video_label, applied_layout)
    """
    target_w = _even(target_w, 64)
    target_h = _even(target_h, 64)
    fps = max(15, int(fps))

    hint_x = getattr(detection, "subject_hint_x", None)
    layout_key = str(facecam_cfg.layout or "").strip().lower().replace("-", "_").replace(" ", "_")

    # No facecam detected (or disabled) -> full-bleed 9:16 smart-crop with zero blur bars
    if (
        not facecam_cfg.enabled
        or layout_key in {"none", "off", "disabled"}
        or not detection.found
        or detection.region is None
    ):
        filters = [
            _build_full_bleed_crop_filter(
                input_label=source_label,
                output_label="[v_framed]",
                target_w=target_w,
                target_h=target_h,
                subject_hint_x=hint_x,
            )
        ]
        return filters, [], "[v_framed]", "none"

    canonical = normalize_facecam_layout(facecam_cfg.layout)

    reg = detection.region
    crop_expr = f"crop={reg.width}:{reg.height}:{reg.x}:{reg.y}"

    # Split-screen layouts (top_half, bottom_half, left_split, right_split)
    split_ratio = max(0.25, min(0.75, float(facecam_cfg.split_ratio)))

    def _append_creator_tag(
        base_filters: list[str],
        extra_inputs: list[Path],
    ) -> tuple[list[str], list[Path], str, str]:
        tag_filter = build_creator_tag_drawtext_filter(
            input_label="[v_facecam_base]",
            output_label="[v_framed]",
            target_w=target_w,
            target_h=target_h,
            facecam_cfg=facecam_cfg,
            canonical_layout=canonical,
            creator_handle=creator_handle or "",
            font_path=font_path,
        )
        if tag_filter is not None:
            return base_filters + [tag_filter], extra_inputs, "[v_framed]", canonical
        # Rename final [v_facecam_base] -> [v_framed] when creator tag is off/empty
        renamed = list(base_filters)
        renamed[-1] = renamed[-1].replace("[v_facecam_base]", "[v_framed]")
        return renamed, extra_inputs, "[v_framed]", canonical

    if canonical in {"top_half", "bottom_half"}:
        cam_h = _even(int(round(target_h * split_ratio)), 64)
        main_h = _even(target_h - cam_h, 64)
        if cam_h + main_h != target_h:
            main_h = target_h - cam_h
        filters = [
            f"{source_label}split=2[main_src][cam_src]",
            f"[cam_src]{crop_expr},scale={target_w}:{cam_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{cam_h},setsar=1[cam_pane]",
            f"[main_src]scale={target_w}:{main_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{main_h},setsar=1[main_pane]",
        ]
        if canonical == "top_half":
            filters.append("[cam_pane][main_pane]vstack=inputs=2[v_facecam_base]")
        else:
            filters.append("[main_pane][cam_pane]vstack=inputs=2[v_facecam_base]")
        return _append_creator_tag(filters, [])

    if canonical in {"left_split", "right_split"}:
        cam_w = _even(int(round(target_w * split_ratio)), 64)
        main_w = _even(target_w - cam_w, 64)
        if cam_w + main_w != target_w:
            main_w = target_w - cam_w
        filters = [
            f"{source_label}split=2[main_src][cam_src]",
            f"[cam_src]{crop_expr},scale={cam_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={cam_w}:{target_h},setsar=1[cam_pane]",
            f"[main_src]scale={main_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={main_w}:{target_h},setsar=1[main_pane]",
        ]
        if canonical == "left_split":
            filters.append("[cam_pane][main_pane]hstack=inputs=2[v_facecam_base]")
        else:
            filters.append("[main_pane][cam_pane]hstack=inputs=2[v_facecam_base]")
        return _append_creator_tag(filters, [])

    # Picture-in-Picture layouts ("round", "square") — fill 9:16 gameplay dynamically with ZERO dead blur bars
    size_ratio = max(0.14, min(0.55, float(facecam_cfg.size_ratio)))
    cam_size = _even(int(round(target_w * size_ratio)), 64)
    cam_x, cam_y = resolve_facecam_xy(target_w, target_h, cam_size, facecam_cfg)

    mask_png = create_facecam_mask_png(
        size=cam_size,
        layout=canonical,
        radius=facecam_cfg.radius,
        out_path=work_dir / f"facecam_mask_{canonical}.png",
    )
    border_png = create_facecam_border_png(
        size=cam_size,
        layout=canonical,
        radius=facecam_cfg.radius,
        out_path=work_dir / f"facecam_border_{canonical}.png",
    )

    mask_idx = input_index_start
    border_idx = input_index_start + 1

    bg_filters = [
        f"{source_label}split=2[bg_main][cam_src]",
        _build_full_bleed_crop_filter(
            input_label="[bg_main]",
            output_label="[base_canvas]",
            target_w=target_w,
            target_h=target_h,
            subject_hint_x=None,
        ),
    ]

    pip_filters = [
        f"[cam_src]{crop_expr},scale={cam_size}:{cam_size}:force_original_aspect_ratio=increase,"
        f"crop={cam_size}:{cam_size},format=rgba[cam_rgba]",
        f"[{mask_idx}:v]format=rgba,alphaextract,loop=loop=-1:size=1:start=0,setpts=N/({fps}*TB)[cam_alpha]",
        "[cam_rgba][cam_alpha]alphamerge=shortest=1:eof_action=repeat[cam_masked]",
        f"[base_canvas][cam_masked]overlay={cam_x}:{cam_y}:shortest=1:eof_action=repeat:format=auto[with_cam]",
        f"[{border_idx}:v]format=rgba,loop=loop=-1:size=1:start=0,setpts=N/({fps}*TB)[cam_border]",
        f"[with_cam][cam_border]overlay={cam_x}:{cam_y}:shortest=1:eof_action=repeat:format=auto,setsar=1[v_facecam_base]",
    ]
    return _append_creator_tag(bg_filters + pip_filters, [mask_png, border_png])
