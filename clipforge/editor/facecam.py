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
    "rounded_square": "square",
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


@dataclass(frozen=True)
class FacecamDetectionResult:
    """Result of scanning a video clip for a static baked-in facecam."""

    found: bool
    region: FacecamRegion | None
    source_width: int
    source_height: int
    detector_backend: str
    reason: str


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
    """OpenCV Haar cascade fallback when MediaPipe TFLite model is unavailable offline."""

    backend_name = "opencv_haar"

    def __init__(self) -> None:
        if cv2 is None:
            raise RuntimeError(f"OpenCV unavailable: {_CV2_IMPORT_ERROR}")
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if not cascade_path.is_file():
            raise FileNotFoundError(f"OpenCV Haar cascade missing: {cascade_path}")
        self._cascade = cv2.CascadeClassifier(str(cascade_path))

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        gray = cv2.cvtColor(rgb_frame, cv2.COLOR_RGB2GRAY)
        rects = self._cascade.detectMultiScale(
            gray,
            scaleFactor=1.12,
            minNeighbors=5,
            minSize=(36, 36),
        )
        boxes: list[DetectedFaceBox] = []
        for x, y, w, h in rects:
            boxes.append(
                DetectedFaceBox(
                    x=int(x),
                    y=int(y),
                    width=int(w),
                    height=int(h),
                    confidence=0.65,
                )
            )
        return boxes

    def close(self) -> None:
        return None


class _NoOpFaceDetector:
    """Safe center-crop fallback when neither MediaPipe nor OpenCV Haar can initialize."""

    backend_name = "center_crop_fallback"

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        return []

    def close(self) -> None:
        return None


def _build_face_detector(facecam_cfg: FacecamConfig) -> Any:
    """Create the best available MediaPipe or OpenCV face detector with graceful fallback."""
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
                        min_confidence=facecam_cfg.min_detection_confidence,
                    )
            except Exception as exc:
                logger.warning(
                    "MediaPipe Tasks FaceDetector initialization failed (%s); trying fallbacks.",
                    exc,
                )

        if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_detection"):
            try:
                return _MediaPipeSolutionsFaceDetector(
                    min_confidence=facecam_cfg.min_detection_confidence
                )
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
        if l_hi > l_lo:
            best_lx = l_lo + int(np.argmax(col_profile[l_lo:l_hi]))
            if col_profile[best_lx] > 2.2 * mean_col:
                final_x0 = best_lx
        r_lo, r_hi = max(final_x0 + 32, est_x + est_w - pad_x), min(img_w, est_x + est_w + pad_x)
        if r_hi > r_lo:
            best_rx = r_lo + int(np.argmax(col_profile[r_lo:r_hi]))
            if col_profile[best_rx] > 2.2 * mean_col:
                final_x1 = best_rx

    if final_x1 > final_x0 + 10:
        row_profile = sobel_y[:, final_x0:final_x1].mean(axis=1)
        mean_row = float(np.mean(row_profile)) + 1e-5
        t_lo, t_hi = max(0, est_y - pad_y), min(img_h - 1, est_y + pad_y)
        if t_hi > t_lo:
            best_ty = t_lo + int(np.argmax(row_profile[t_lo:t_hi]))
            if row_profile[best_ty] > 2.2 * mean_row:
                final_y0 = best_ty
        b_lo, b_hi = max(final_y0 + 32, est_y + est_h - pad_y), min(img_h, est_y + est_h + pad_y)
        if b_hi > b_lo:
            best_by = b_lo + int(np.argmax(row_profile[b_lo:b_hi]))
            if row_profile[best_by] > 2.2 * mean_row:
                final_y1 = best_by

    w = _even(max(32, final_x1 - final_x0), minimum=32)
    h = _even(max(32, final_y1 - final_y0), minimum=32)
    fx = max(0, min(img_w - w, final_x0))
    fy = max(0, min(img_h - h, final_y0))
    return _even(fx, minimum=0), _even(fy, minimum=0), min(w, _even(img_w)), min(h, _even(img_h))


def detect_facecam_region(
    video_path: Path,
    facecam_cfg: FacecamConfig,
    detector: FrameFaceDetector | None = None,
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

        detections_norm: list[tuple[float, float, float, float, float]] = []
        sampled_grays: list[np.ndarray] = []
        sampled_count = 0

        try:
            for idx in sample_indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, bgr = cap.read()
                if not ok or bgr is None:
                    continue
                sampled_count += 1
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                sampled_grays.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
                for box in active_detector.detect(rgb):
                    cx = (box.x + 0.5 * box.width) / float(src_w)
                    cy = (box.y + 0.5 * box.height) / float(src_h)
                    wn = box.width / float(src_w)
                    hn = box.height / float(src_h)
                    detections_norm.append((cx, cy, wn, hn, box.confidence))
        finally:
            if owned_detector:
                close_fn = getattr(active_detector, "close", None)
                if callable(close_fn):
                    close_fn()
    finally:
        cap.release()

    if sampled_count == 0 or not detections_norm:
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason="No faces detected in sampled frames",
        )

    # Spatial clustering to locate the dominant static facecam region
    clusters: list[list[tuple[float, float, float, float, float]]] = []
    for item in detections_norm:
        cx, cy = item[0], item[1]
        matched_cluster = None
        best_dist = 1e9
        for cluster in clusters:
            mean_cx = float(np.mean([c[0] for c in cluster]))
            mean_cy = float(np.mean([c[1] for c in cluster]))
            dist = math.hypot(cx - mean_cx, cy - mean_cy)
            if dist <= 0.16 and dist < best_dist:
                best_dist = dist
                matched_cluster = cluster
        if matched_cluster is not None:
            matched_cluster.append(item)
        else:
            clusters.append([item])

    best_cluster = max(
        clusters,
        key=lambda cl: len(cl) * float(np.mean([c[4] for c in cl])),
    )
    min_hits = max(2, int(math.ceil(sampled_count * 0.3))) if sampled_count >= 4 else 1
    if len(best_cluster) < min_hits:
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason=f"Face appeared in too few frames ({len(best_cluster)}/{sampled_count})",
        )

    std_x = float(np.std([c[0] for c in best_cluster]))
    std_y = float(np.std([c[1] for c in best_cluster]))
    if max(std_x, std_y) > 0.16:
        return FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend=backend_name,
            reason=f"Detected face is not stationary (std_x={std_x:.3f}, std_y={std_y:.3f})",
        )

    med_cx = float(np.median([c[0] for c in best_cluster])) * src_w
    med_cy = float(np.median([c[1] for c in best_cluster])) * src_h
    med_fw = float(np.median([c[2] for c in best_cluster])) * src_w
    med_fh = float(np.median([c[3] for c in best_cluster])) * src_h
    mean_conf = float(np.mean([c[4] for c in best_cluster]))

    # Expand tightly around the detected face to frame head + shoulders cleanly
    est_w = int(round(max(med_fw * 2.5, src_w * 0.18)))
    est_h = int(round(max(med_fh * 2.6, src_h * 0.22)))
    est_w = min(est_w, int(src_w * 0.55))
    est_h = min(est_h, int(src_h * 0.65))

    est_x = int(round(med_cx - 0.5 * est_w))
    est_y = int(round(med_cy - 0.42 * est_h))
    est_x = max(0, min(src_w - est_w, est_x))
    est_y = max(0, min(src_h - est_h, est_y))

    if sampled_grays:
        mean_gray = np.mean(np.stack(sampled_grays, axis=0), axis=0).astype(np.uint8)
        rx, ry, rw, rh = _refine_webcam_box_with_edges(mean_gray, est_x, est_y, est_w, est_h)
    else:
        rx, ry, rw, rh = _even(est_x, 0), _even(est_y, 0), _even(est_w, 32), _even(est_h, 32)

    norm_cx = med_cx / float(src_w)
    norm_cy = med_cy / float(src_h)
    norm_fw = med_fw / float(src_w)
    norm_fh = med_fh / float(src_h)
    face_area_ratio = norm_fw * norm_fh
    box_area_ratio = (rw * rh) / float(max(1, src_w * src_h))
    centered_subject = (0.32 <= norm_cx <= 0.68) and (0.25 <= norm_cy <= 0.72)

    if max(norm_fw, norm_fh) > 0.42 or face_area_ratio > 0.085 or box_area_ratio > 0.34:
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
        )

    if centered_subject and (face_area_ratio > 0.015 or box_area_ratio > 0.10):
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
        )

    region = FacecamRegion(
        x=rx,
        y=ry,
        width=rw,
        height=rh,
        confidence=round(mean_conf, 4),
        frame_hits=len(best_cluster),
        total_sampled=sampled_count,
    )
    return FacecamDetectionResult(
        found=True,
        region=region,
        source_width=src_w,
        source_height=src_h,
        detector_backend=backend_name,
        reason="Static facecam region detected",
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
) -> tuple[list[str], list[Path], str, str]:
    """Build FFmpeg filter_complex chains for 9:16 vertical framing + all 6 facecam layouts.

    Returns:
        (filter_chains, extra_image_inputs, output_video_label, applied_layout)
    """
    target_w = _even(target_w, 64)
    target_h = _even(target_h, 64)
    canonical = normalize_facecam_layout(facecam_cfg.layout)

    blur_w = _even(max(120, target_w // 4), 64)
    blur_h = _even(max(120, target_h // 4), 64)

    # No facecam detected (or disabled) -> clean 9:16 framing without injecting any fake cam
    if not facecam_cfg.enabled or not detection.found or detection.region is None:
        if source_h >= source_w * 1.2:
            filters = [
                f"{source_label}scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},setsar=1[v_framed]"
            ]
        else:
            filters = [
                f"{source_label}split=2[bg_src][fg_src]",
                f"[bg_src]scale={blur_w}:{blur_h}:force_original_aspect_ratio=increase,"
                f"crop={blur_w}:{blur_h},gblur=sigma=6,eq=brightness=-0.08,"
                f"scale={target_w}:{target_h}:flags=bilinear[bg_blur]",
                f"[fg_src]scale={target_w}:-2:force_original_aspect_ratio=decrease[fg_main]",
                "[bg_blur][fg_main]overlay=(W-w)/2:(H-h)/2,setsar=1[v_framed]",
            ]
        return filters, [], "[v_framed]", "none"

    reg = detection.region
    crop_expr = f"crop={reg.width}:{reg.height}:{reg.x}:{reg.y}"

    # Split-screen layouts (top_half, bottom_half, left_split, right_split)
    split_ratio = max(0.25, min(0.75, float(facecam_cfg.split_ratio)))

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
            filters.append("[cam_pane][main_pane]vstack=inputs=2[v_framed]")
        else:
            filters.append("[main_pane][cam_pane]vstack=inputs=2[v_framed]")
        return filters, [], "[v_framed]", canonical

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
            filters.append("[cam_pane][main_pane]hstack=inputs=2[v_framed]")
        else:
            filters.append("[main_pane][cam_pane]hstack=inputs=2[v_framed]")
        return filters, [], "[v_framed]", canonical

    # Picture-in-Picture layouts ("round", "square")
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

    if source_h >= source_w * 1.2:
        bg_filters = [
            f"{source_label}split=2[bg_main][cam_src]",
            f"[bg_main]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},setsar=1[base_canvas]",
        ]
    else:
        bg_filters = [
            f"{source_label}split=3[bg_src][fg_src][cam_src]",
            f"[bg_src]scale={blur_w}:{blur_h}:force_original_aspect_ratio=increase,"
            f"crop={blur_w}:{blur_h},gblur=sigma=6,eq=brightness=-0.08,"
            f"scale={target_w}:{target_h}:flags=bilinear[bg_blur]",
            f"[fg_src]scale={target_w}:-2:force_original_aspect_ratio=decrease[fg_main]",
            "[bg_blur][fg_main]overlay=(W-w)/2:(H-h)/2,setsar=1[base_canvas]",
        ]

    pip_filters = [
        f"[cam_src]{crop_expr},scale={cam_size}:{cam_size}:force_original_aspect_ratio=increase,"
        f"crop={cam_size}:{cam_size},format=rgba[cam_rgba]",
        f"[{mask_idx}:v]format=gray[cam_alpha]",
        "[cam_rgba][cam_alpha]alphamerge=eof_action=repeat[cam_masked]",
        f"[base_canvas][cam_masked]overlay={cam_x}:{cam_y}:eof_action=repeat[with_cam]",
        f"[with_cam][{border_idx}:v]overlay={cam_x}:{cam_y}:eof_action=repeat,setsar=1[v_framed]",
    ]
    return bg_filters + pip_filters, [mask_png, border_png], "[v_framed]", canonical
