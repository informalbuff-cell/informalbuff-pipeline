"""Approved English Kokoro af_heart runtime with fail-closed checksum verification."""
import hashlib
import json
import math
import os
import pathlib
import subprocess
import sys
import wave

import numpy as np
from kokoro_onnx import Kokoro
import onnxruntime as ort

P = pathlib.Path(__file__).resolve().parent
MODEL = pathlib.Path(os.environ.get('KOKORO_MODEL_DIR', '/workspace/shared/adam-voice-models'))
SR = 48000
VOICE = 'af_heart'
EXPECTED = {
    'kokoro-v1.0.int8.onnx': 'ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c',
    'voices-v1.0.bin': 'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d',
}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def verify_model():
    """Return verified model metadata or raise; never run a mismatched model."""
    for name, expected in EXPECTED.items():
        p = MODEL / name
        if not p.is_file():
            raise RuntimeError(f'missing Kokoro model file: {p}')
        got = _sha256(p)
        if got != expected:
            raise RuntimeError(f'Kokoro checksum mismatch for {name}: {got} != {expected}')
    return {'model_dir': str(MODEL), 'files': dict(EXPECTED), 'voice': VOICE}


def write(path, a, sr=SR):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1 if a.ndim == 1 else a.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(a, -.999, .999) * 32767).astype('<i2').tobytes())


def init():
    verify_model()
    cfg = ort.SessionOptions()
    cfg.intra_op_num_threads = 4
    cfg.inter_op_num_threads = 1
    s = ort.InferenceSession(str(MODEL / 'kokoro-v1.0.int8.onnx'), sess_options=cfg,
                             providers=['CPUExecutionProvider'])
    return Kokoro.from_session(s, str(MODEL / 'voices-v1.0.bin'))


def synth(k, text, maxdur=None, speed=1.0):
    a, sr = k.create(text, voice=VOICE, speed=speed, lang='en-us', trim=True)
    a = np.interp(np.arange(round(len(a) * SR / sr)) * sr / SR, np.arange(len(a)), a)
    ix = np.flatnonzero(np.abs(a) > .004)
    if len(ix):
        a = a[max(0, ix[0] - int(.045 * SR)):min(len(a), ix[-1] + int(.085 * SR))]
    if maxdur and len(a) / SR > maxdur:
        tmp = P / 'tempo.wav'
        write(tmp, a)
        factor = len(a) / SR / maxdur
        v = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(tmp), '-af', f'atempo={factor:.5f}',
                                     '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'])
        a = np.frombuffer(v, np.float32).copy()
    a = a * .60 / max(.01, np.max(abs(a)))
    fade = min(len(a) // 2, int(.012 * SR))
    a[:fade] *= np.linspace(0, 1, fade)
    a[-fade:] *= np.linspace(1, 0, fade)
    return a
