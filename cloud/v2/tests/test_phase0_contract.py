import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase0_without_org_id_makes_no_request():
    p = subprocess.run([sys.executable, str(ROOT / "phase0_buffer_check.py")], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "BUFFER_API_KEY": "x"})
    assert p.returncode == 2
    assert '"buffer_requests": 0' in p.stdout


def test_phase0_script_is_read_only_single_query():
    s = (ROOT / "phase0_buffer_check.py").read_text()
    assert "https://api.buffer.com" in s
    assert "query Phase0Channels" in s
    assert "createPost" not in s and "mutation" not in s.lower()
    assert "for attempt" not in s.lower() and "retry loop" not in s.lower()
    assert s.count("urllib.request.urlopen") == 1
