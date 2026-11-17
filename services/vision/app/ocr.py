"""Self-hosted OCR with RapidOCR (PaddleOCR PP-OCRv6 models on ONNX Runtime, Apache-2.0).

* The models ship inside the ``rapidocr`` package and are referenced by explicit path, so the
  engine never downloads anything at runtime (the service runs on a private network and label
  photos never leave it). A test blocks network access while the engine loads to prove it.
* One engine per process, created lazily and warmed up at startup (the first call is ~2 s).
* Inference is CPU-bound: it runs in a worker thread, and a semaphore caps concurrent OCR jobs
  so a burst of uploads can't exhaust CPU/memory. Peak memory is ~600 MB per process; give the
  container 1.5 GB and ~1 vCPU per concurrent job.
* ONNX Runtime's telemetry is switched off: nothing about this service leaves the network.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import onnxruntime
import rapidocr
from rapidocr import RapidOCR

from app.label import TextBox

_MODELS = Path(rapidocr.__file__).parent / "models"
DET_MODEL = _MODELS / "PP-OCRv6_det_small.onnx"
CLS_MODEL = _MODELS / "ch_ppocr_mobile_v2.0_cls_mobile.onnx"
REC_MODEL = _MODELS / "PP-OCRv6_rec_small.onnx"

onnxruntime.disable_telemetry_events()

_lock = threading.Lock()
_engines: dict[int, RapidOCR] = {}


def engine(threads: int) -> RapidOCR:
    with _lock:
        found = _engines.get(threads)
        if found is None:
            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            found = _engines[threads] = RapidOCR(
                params={
                    "Global.log_level": "warning",
                    "Det.model_path": str(DET_MODEL),
                    "Cls.model_path": str(CLS_MODEL),
                    "Rec.model_path": str(REC_MODEL),
                    "EngineConfig.onnxruntime.intra_op_num_threads": threads,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                }
            )
        return found


def read_text(image: npt.NDArray[np.uint8], threads: int) -> list[TextBox]:
    """Detect and recognise text; returns boxes in reading order (top to bottom, left to right)."""
    result: Any = engine(threads)(image)
    if result.txts is None or result.boxes is None:
        return []
    boxes = [
        TextBox(
            text=str(text),
            score=float(score),
            box=tuple((float(p[0]), float(p[1])) for p in box),  # type: ignore[arg-type]
        )
        for text, score, box in zip(result.txts, result.scores, result.boxes, strict=True)
    ]
    return sorted(boxes, key=lambda b: (round(b.top / 8), b.left))


def warm_up(threads: int) -> int:
    """Load the models and run one realistic pass (text on a 736 px canvas, the detector's working
    size: smaller images are upscaled and make the warm-up needlessly slow). Returns boxes found."""
    import cv2  # noqa: PLC0415 — only needed here

    canvas = np.full((736, 736, 3), 255, dtype=np.uint8)
    cv2.putText(canvas, "REF 825D", (60, 300), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 6)
    cv2.putText(canvas, "2024-08-01", (60, 450), cv2.FONT_HERSHEY_SIMPLEX, 2.5, (0, 0, 0), 5)
    return len(read_text(canvas, threads))
