"""Batch mode prints check marks; it must not crash when stdout is a cp1252 pipe or file."""

import os
import subprocess
import sys
from pathlib import Path

GENERATE = Path(__file__).resolve().parents[1] / "generate.py"


def test_batch_survives_non_utf8_stdout(tmp_path):
    # With no OPENAI_API_KEY the default provider writes ChatGPT prompt files and
    # sends nothing, so this stays offline.
    env = dict(os.environ)
    env.update({
        "OPENAI_API_KEY": "",
        # PYTHONIOENCODING=cp1252 reproduces a Windows console/pipe on any platform.
        "PYTHONUTF8": "0",
        "PYTHONIOENCODING": "cp1252",
    })
    result = subprocess.run(
        [sys.executable, str(GENERATE), "--brand", "Cafe", "--batch", "1",
         "--output-dir", str(tmp_path / "logos")],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=env,
        cwd=tmp_path,
        encoding="utf-8",
        errors="replace",
    )

    assert "UnicodeEncodeError" not in result.stderr, result.stderr
    assert "BATCH COMPLETE: 1/1 produced" in result.stdout
    assert "✓" in result.stdout
    assert result.returncode == 0
    assert list((tmp_path / "logos").glob("*.prompt.txt"))
