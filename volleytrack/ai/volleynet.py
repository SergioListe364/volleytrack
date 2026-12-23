"""Detector entrenado solo con voleibol: jugadores, balón y quién toca el balón.

Usa el modelo **RAVEL-VB-013** de Alexander Sigatchov
(<https://github.com/asigatchov/fast-volleyball-tracking-inference>, licencia
MIT, también para los pesos). Es una red pequeña (2 M de parámetros, 8,6 MB)
que mira 9 fotogramas seguidos a la vez y devuelve en cada uno:

* las cajas de los jugadores, con un número de seguimiento dentro del clip;
* el balón (aunque sea pequeño y vaya borroso, porque ve el movimiento);
* para cada jugador, la probabilidad de que **esté tocando el balón**.

Funciona con ``onnxruntime`` en el procesador (no necesita PyTorch ni tarjeta
gráfica) y va a unos 25-30 fotogramas por segundo en un portátil normal. El
modelo se descarga solo la primera vez (unos 9 MB) en ``datos/modelos``.

En el vídeo de ejemplo del autor (pabellón, cámara baja detrás del fondo) ve el
balón en el 80 % de los fotogramas en los que se ve, frente al 14 % de YOLO
``yolo11n`` y el 64 % de ``yolo11s`` a 1280 px.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from pathlib import Path
from typing import Iterable, Iterator

import numpy as np

from .detection import Detection, FrameDetections

MODEL_NAME = "RAVEL-VB-013-9f"
_COMMIT = "c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5"
_BASE = f"https://raw.githubusercontent.com/asigatchov/fast-volleyball-tracking-inference/{_COMMIT}/models/"
FILES = {
    f"{MODEL_NAME}.onnx": "f67a693ba2defee7ff245aef738c7f958b0bcf8a51680be3f5494c7aa904e340",
    f"{MODEL_NAME}.json": "7b97f1d3941a2fa057593e7e3e59e09d91931663eac928c6f33f81f6b800cf52",
}

PLAYER_THRESHOLD = 0.3
BALL_THRESHOLD = 0.3


def onnx_available() -> bool:
    try:
        import onnxruntime  # noqa: F401

        return True
    except Exception:
        return False


def models_dir() -> Path:
    from ..db import data_dir

    d = Path(os.environ.get("VOLLEYTRACK_MODELS", data_dir() / "modelos"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_model(folder: Path | None = None) -> Path:
    """Ruta del ``.onnx``; lo descarga (y comprueba) si no está."""
    folder = folder or models_dir()
    for name, digest in FILES.items():
        path = folder / name
        if path.exists() and _sha256(path) == digest:
            continue
        tmp = path.with_suffix(path.suffix + ".part")
        with urllib.request.urlopen(_BASE + name, timeout=60) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        if _sha256(tmp) != digest:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"El modelo descargado no es el esperado: {name}")
        tmp.replace(path)
    return folder / f"{MODEL_NAME}.onnx"


def _softmax(v: np.ndarray) -> np.ndarray:
    e = np.exp(v - v.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def _nms(boxes: np.ndarray, scores: np.ndarray, thr: float = 0.5) -> list[int]:
    order = list(np.argsort(scores)[::-1])
    keep: list[int] = []
    while order:
        i = order.pop(0)
        keep.append(i)
        rest = []
        for j in order:
            x1, y1 = max(boxes[i, 0], boxes[j, 0]), max(boxes[i, 1], boxes[j, 1])
            x2, y2 = min(boxes[i, 2], boxes[j, 2]), min(boxes[i, 3], boxes[j, 3])
            inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
            a = (boxes[i, 2] - boxes[i, 0]) * (boxes[i, 3] - boxes[i, 1])
            b = (boxes[j, 2] - boxes[j, 0]) * (boxes[j, 3] - boxes[j, 1])
            if inter / max(a + b - inter, 1e-9) <= thr:
                rest.append(j)
        order = rest
    return keep


def decode_clip(outputs: dict[str, np.ndarray], times: list[float], track_offset: int = 0) -> list[FrameDetections]:
    """Salida de la red (un clip) → detecciones por fotograma, en coordenadas 0-1."""
    logits = outputs["logits"][0]
    boxes_all = outputs["boxes"][0]
    n_frames, n_queries = logits.shape[:2]
    touch = None
    if "action_logits" in outputs:
        # Los canales son log-probabilidades: [toque, nada].
        touch = np.exp(outputs["action_logits"][0][..., 0].astype(np.float64))
    track_ids = np.arange(n_queries)
    out: list[FrameDetections] = []
    for k in range(min(n_frames, len(times))):
        if k and "temporal_association" in outputs:
            track_ids = track_ids[outputs["temporal_association"][0, k - 1].argmax(axis=-1)]
        scores = _softmax(logits[k])[:, 1]
        cxcywh = boxes_all[k]
        xyxy = np.stack(
            [cxcywh[:, 0] - cxcywh[:, 2] / 2, cxcywh[:, 1] - cxcywh[:, 3] / 2,
             cxcywh[:, 0] + cxcywh[:, 2] / 2, cxcywh[:, 1] + cxcywh[:, 3] / 2], axis=1
        ).clip(0.0, 1.0)
        fd = FrameDetections(t=times[k])
        sel = np.flatnonzero(scores >= PLAYER_THRESHOLD)
        if sel.size:
            for i in [int(sel[j]) for j in _nms(xyxy[sel], scores[sel])][:16]:
                x1, y1, x2, y2 = (float(v) for v in xyxy[i])
                fd.people.append(
                    Detection(
                        x=(x1 + x2) / 2, y=(y1 + y2) / 2, w=x2 - x1, h=y2 - y1, conf=float(scores[i]),
                        touch=float(touch[k, i]) if touch is not None else 0.0,
                        track=int(track_ids[i]) + track_offset,
                    )
                )
        if "ball_grid" in outputs:
            grid = outputs["ball_grid"][0, k]
            conf = grid[0]
            flat = int(conf.argmax())
            score = float(conf.flat[flat])
            if score >= BALL_THRESHOLD:
                row, col = np.unravel_index(flat, conf.shape)
                bx = (col + float(grid[1, row, col])) / conf.shape[1]
                by = (row + float(grid[2, row, col])) / conf.shape[0]
                bw, bh = 0.012, 0.021
                if "ball_size" in outputs:
                    size = outputs["ball_size"][0, k]
                    bw, bh = float(size[0, row, col]), float(size[1, row, col])
                fd.balls.append(Detection(x=bx, y=by, w=bw, h=bh, conf=score))
        out.append(fd)
    return out


class VolleyNetDetector:
    """Detector por clips de 9 fotogramas seguidos (ver el docstring del módulo)."""

    name = "voleibol (RAVEL-VB)"
    sequence = True

    def __init__(self, model_path: str | Path | None = None, threads: int | None = None):
        import onnxruntime as ort

        path = Path(model_path) if model_path else ensure_model()
        self.meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        cfg = self.meta["config"]
        self.width, self.height = int(cfg["image_width"]), int(cfg["image_height"])
        self.clip = int(cfg["clip_length"])
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads or max(1, (os.cpu_count() or 2) - 1)
        self.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.input_name = self.meta.get("input_name", "frames")
        wanted = {"logits", "boxes", "temporal_association", "ball_grid", "ball_size", "action_logits"}
        available = {o.name for o in self.session.get_outputs()}
        self.outputs = [n for n in self.meta["output_names"] if n in wanted and n in available]
        self._tracks = 0

    def frame_size(self) -> tuple[int, int]:
        return self.width, self.height

    def preprocess(self, frame: np.ndarray) -> np.ndarray:
        import cv2

        if frame.shape[1] != self.width or frame.shape[0] != self.height:
            frame = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return rgb.transpose(2, 0, 1).astype(np.float32) / 255.0

    def _run(self, clip: list[np.ndarray], times: list[float]) -> list[FrameDetections]:
        real = len(clip)
        while len(clip) < self.clip:  # el último clip se completa repitiendo el último fotograma
            clip.append(clip[-1])
        res = self.session.run(self.outputs, {self.input_name: np.stack(clip)[None]})
        out = decode_clip(dict(zip(self.outputs, res)), times[:real], self._tracks)
        self._tracks += 1000
        return out

    def detect_sequence(self, frames: Iterable[tuple[float, np.ndarray]]) -> Iterator[FrameDetections]:
        """Detecta en una secuencia de ``(segundo, fotograma BGR)`` seguidos."""
        clip: list[np.ndarray] = []
        times: list[float] = []
        for t, frame in frames:
            clip.append(self.preprocess(frame))
            times.append(t)
            if len(clip) == self.clip:
                yield from self._run(clip, times)
                clip, times = [], []
        if clip:
            yield from self._run(clip, times)
