from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class OCRResult:
    text: str
    engine: str
    blocks: list[dict[str, Any]]


_PADDLE_CACHE: dict[str, Any] = {}


def _paddle_ocr(image: Any) -> OCRResult | None:
    try:
        from paddleocr import PaddleOCR  # type: ignore
        import numpy as np
    except Exception:
        return None
    try:
        ocr = _PADDLE_CACHE.get("ar")
        if ocr is None:
            ocr = PaddleOCR(use_angle_cls=True, lang="ar", show_log=False)
            _PADDLE_CACHE["ar"] = ocr
        result = ocr.ocr(np.array(image), cls=True)
        lines: list[str] = []
        blocks: list[dict[str, Any]] = []
        for page_result in result or []:
            for item in page_result or []:
                box, payload = item[0], item[1]
                text = payload[0] if isinstance(payload, (list, tuple)) else str(payload)
                xs = [point[0] for point in box]
                ys = [point[1] for point in box]
                blocks.append({"text": text, "bbox": [min(xs), min(ys), max(xs), max(ys)]})
                lines.append(text)
        if not lines:
            return None
        return OCRResult(text="\n".join(lines), engine="paddleocr", blocks=blocks)
    except Exception as exc:  # pragma: no cover - depends on optional runtime
        logger.warning("PaddleOCR failed: %s", exc)
        return None


def _tesseract_ocr(image: Any) -> OCRResult | None:
    try:
        import pytesseract  # type: ignore
    except Exception:
        return None
    if not shutil.which("tesseract"):
        return None
    try:
        data = pytesseract.image_to_data(
            image, lang="ara+eng", output_type=pytesseract.Output.DICT
        )
        blocks: list[dict[str, Any]] = []
        lines: dict[tuple[int, int, int], list[str]] = {}
        for index, text in enumerate(data.get("text", [])):
            text = (text or "").strip()
            if not text:
                continue
            key = (data["block_num"][index], data["par_num"][index], data["line_num"][index])
            lines.setdefault(key, []).append(text)
        for key, words in lines.items():
            # Coordinates are unavailable at line level here; keep full-page box.
            blocks.append({"text": " ".join(words)})
        text = pytesseract.image_to_string(image, lang="ara+eng")
        if not text.strip():
            return None
        return OCRResult(text=text.strip(), engine="tesseract", blocks=blocks)
    except Exception as exc:  # pragma: no cover - optional runtime
        logger.warning("Tesseract OCR failed: %s", exc)
        return None


def ocr_image(image: Any, engine: str = "auto") -> OCRResult | None:
    """Run OCR with graceful degradation. Engines are lazily imported."""
    if engine in ("auto", "paddle"):
        result = _paddle_ocr(image)
        if result:
            return result
    if engine in ("auto", "tesseract"):
        return _tesseract_ocr(image)
    return None


def ocr_available() -> bool:
    try:
        import pytesseract  # noqa: F401

        if shutil.which("tesseract"):
            return True
    except Exception:
        pass
    try:
        import paddleocr  # noqa: F401

        return True
    except Exception:
        return False
