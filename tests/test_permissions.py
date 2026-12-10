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

import pytest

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


def test_a_db_that_names_a_directory_is_not_narrowed_as_if_it_were_the_store(tmp_path):
    """`--db ~/somedir` must surface as Django's "unable to open", not lock the operator
    out of their own directory by giving it a file's 0600."""
    named = tmp_path / "somedir"
    named.mkdir()
    named.chmod(0o755)

    keep_private(named, own_directory=False)

    assert _mode(named) == 0o755


def test_a_db_that_names_no_file_is_not_an_error_here(tmp_path, monkeypatch):
    """`--db .` has an empty name; deriving the sidecars from it must not raise at import."""
    monkeypatch.chdir(tmp_path)

    keep_private(Path("."), own_directory=False)  # no raise


def test_a_fifo_planted_as_a_sidecar_neither_blocks_nor_changes(tmp_path):
    """Opening a FIFO without O_NONBLOCK waits for a writer forever, and chmodding it is
    not this program's business. A subprocess with a timeout, so a regression fails the
    test rather than hanging the suite."""
    fifo = tmp_path / "db.sqlite3-wal"
    os.mkfifo(fifo, 0o644)

    subprocess.run(
        [sys.executable, "-c",
         "import sys; from pathlib import Path; from openoutreach.settings import keep_private;"
         " keep_private(Path(sys.argv[1]), own_directory=False)", str(tmp_path / "db.sqlite3")],
        cwd=Path(__file__).resolve().parent.parent,
        check=True,
        timeout=60,
    )

    assert _mode(fifo) == 0o644


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="root searches any directory whatever its mode")
def test_importing_the_settings_with_an_unsearchable_store_does_not_fail(tmp_path):
    """The real thing the mocked test above stands in for: a store under a directory the
    caller cannot search is the verb's error to report, never the settings import's."""
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        subprocess.run(
            [sys.executable, "-c", "import openoutreach.settings"],
            cwd=Path(__file__).resolve().parent.parent,
            env={**os.environ, "OPENOUTREACH_DB": str(locked / "db.sqlite3")},
            check=True,
            timeout=60,
        )
    finally:
        locked.chmod(0o700)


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
