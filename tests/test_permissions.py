"""The store is the operator's alone: it holds the mailbox's password beside every lead.

Neither child can check this — the file and its directory are this host's — so it is
asserted here: the store and its sidecars end up 0600, this program's own directory 0700,
a directory somebody named with `--db` is never touched, and every invocation creates
its files private from the start.
"""
import os
import stat
import subprocess
import sys
from pathlib import Path

from openoutreach import __main__ as cli
from openoutreach.settings import keep_private


def _mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_the_store_and_its_sidecars_become_private(tmp_path):
    database = tmp_path / "db.sqlite3"
    wal = tmp_path / "db.sqlite3-wal"
    for path in (database, wal):
        path.touch()
        path.chmod(0o644)

    keep_private(database, own_directory=False)

    assert _mode(database) == 0o600
    assert _mode(wal) == 0o600


def test_its_own_directory_is_closed(tmp_path):
    tmp_path.chmod(0o755)

    keep_private(tmp_path / "db.sqlite3", own_directory=True)

    assert _mode(tmp_path) == 0o700


def test_a_directory_named_with_db_is_left_alone(tmp_path):
    """`--db /tmp/x.sqlite3` must not narrow `/tmp` for everybody else."""
    tmp_path.chmod(0o755)

    keep_private(tmp_path / "db.sqlite3", own_directory=False)

    assert _mode(tmp_path) == 0o755


def test_a_planted_symlink_is_not_followed(tmp_path):
    someone_elses = tmp_path / "someone-elses"
    someone_elses.touch()
    someone_elses.chmod(0o644)
    (tmp_path / "db.sqlite3-journal").symlink_to(someone_elses)

    keep_private(tmp_path / "db.sqlite3", own_directory=False)

    assert _mode(someone_elses) == 0o644


def test_a_store_it_cannot_reach_is_left_alone_rather_than_failing(tmp_path, monkeypatch):
    """This runs at settings import: a store in a directory the caller cannot search must
    surface as the verb's own error later, never as a traceback from here."""
    def unreachable(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "open", unreachable)

    keep_private(tmp_path / "db.sqlite3", own_directory=True)  # no raise


def test_importing_the_settings_narrows_a_db_store_but_not_its_directory(tmp_path):
    """The wiring, not just the helper: `--db` (OPENOUTREACH_DB) gets its file narrowed
    and its directory — which could be `/tmp` — left exactly as it was."""
    database = tmp_path / "db.sqlite3"
    database.touch()
    database.chmod(0o644)
    tmp_path.chmod(0o755)

    subprocess.run(
        [sys.executable, "-c", "import openoutreach.settings"],
        cwd=Path(__file__).resolve().parent.parent,
        env={**os.environ, "OPENOUTREACH_DB": str(database)},
        check=True,
    )

    assert _mode(database) == 0o600
    assert _mode(tmp_path) == 0o755


def test_every_invocation_creates_its_files_private(capsys):
    before = os.umask(0o022)
    try:
        cli.main(["openoutreach", "-h"])
        assert os.umask(before) == 0o077
    finally:
        os.umask(before)
