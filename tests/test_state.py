"""Where the install keeps what it keeps — and that it is one place both children share.

The sender's Fernet key lives in the state dir and every stored secret is encrypted with
it, so a state dir that does not outlive the process (a `--rm` container's own filesystem)
is a new key every run. `OPENOUTREACH_HOME` is how a host points it somewhere durable.
"""
import json
import os
import subprocess
import sys
from pathlib import Path


def _settings_under(environment: dict) -> dict:
    probe = (
        "import json, os, openoutreach.settings as s; "
        "print(json.dumps({'state': str(s.STATE_DIR), 'outsend_home': os.environ['OUTSEND_HOME'], "
        "'cache': str(s.FASTEMBED_CACHE_DIR), 'db': str(s.DATABASE_PATH)}))"
    )
    env = {k: v for k, v in os.environ.items()
           if k not in ("OPENOUTREACH_HOME", "OUTSEND_HOME", "OPENOUTREACH_DB")}
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=Path(__file__).resolve().parent.parent,
        env={**env, **environment},
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_openoutreach_home_moves_everything_the_children_keep(tmp_path):
    """The Docker case: the volume is the home, and the sender's key follows it there."""
    seen = _settings_under({"OPENOUTREACH_HOME": str(tmp_path),
                            "OPENOUTREACH_DB": str(tmp_path / "db.sqlite3")})

    assert seen["state"] == str(tmp_path)
    assert seen["outsend_home"] == str(tmp_path)
    assert seen["cache"].startswith(str(tmp_path))
    assert seen["db"] == str(tmp_path / "db.sqlite3")


def test_without_it_a_checkout_keeps_its_state_beside_the_code():
    seen = _settings_under({})

    assert seen["state"] == str(Path(__file__).resolve().parent.parent)
    assert seen["outsend_home"] == seen["state"]
