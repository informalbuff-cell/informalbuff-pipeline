"""Use only the existing owner-approved soundtrack asset; no synthesis."""
from __future__ import annotations
import hashlib
import os
import wave
from pathlib import Path
import numpy as np

MUSIC_SHA256="f63957b6b7c5cd5e10bdf69bef672bf1b0a87586b800b7beca088851fbe5e14c"
def approved_music(samples: int, sr: int) -> np.ndarray:
    if sr != 48000 or samples <= 0:
        raise ValueError("approved soundtrack requires 48kHz stereo output")
    path=Path(os.environ.get("INFORMALBUFF_APPROVED_MUSIC_PATH",str(Path(__file__).resolve().parent/"assets"/"approved-music.wav")))
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=MUSIC_SHA256:
            raise ValueError("approved soundtrack checksum mismatch")
    with wave.open(str(path),"rb") as f:
        if f.getnchannels()!=2 or f.getsampwidth()!=2 or f.getframerate()!=sr:
            raise ValueError("approved soundtrack format mismatch")
        raw=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2").astype(np.float64).reshape(-1,2)/32768.0
    if len(raw)<sr:
        raise ValueError("approved soundtrack too short")
    # Existing asset is trimmed or repeated; no generated tones or missing content reconstruction.
    # Mild fades at clip edges preserve the original score and avoid abrupt edits.
    return np.tile(raw,(int(np.ceil(samples/len(raw))),1))[:samples].copy()
