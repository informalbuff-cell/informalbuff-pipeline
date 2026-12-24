import sys
from pathlib import Path
import pytest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from approved_audio import approved_music, MUSIC_SHA256

def test_existing_approved_asset_only(monkeypatch):
    monkeypatch.delenv("INFORMALBUFF_APPROVED_MUSIC_PATH",raising=False)
    assert len(MUSIC_SHA256)==64
    sample=approved_music(4800,48000)
    assert sample.shape==(4800,2)
    assert np.isfinite(sample).all()
    with pytest.raises(ValueError):approved_music(100,24000)

def test_missing_or_changed_music_never_synthesized(tmp_path,monkeypatch):
    f=tmp_path/"wrong.wav";f.write_bytes(b"wrong")
    monkeypatch.setenv("INFORMALBUFF_APPROVED_MUSIC_PATH",str(f))
    with pytest.raises(ValueError):approved_music(4800,48000)
