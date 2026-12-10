# openoutreach/settings.py
"""Django settings for the orchestrator: one registry hosting both children's apps.

`openoutfind` and `openoutsend` are Django projects in their own right, and each keeps
its own settings module — `uvx --from openoutfind outfind find 10` runs with nothing from
this package anywhere near it. They are also *reusable apps*, and this is a third host for
them: one `INSTALLED_APPS`, one SQLite file, one migration graph, one process — so a lead
the finder wrote and the mail the sender sent it are rows in the same store, and one
`migrate` brings the whole install current.

**What each child requires of a host lives in that child's `defaults.py`** and is splatted
here, so a name the apps start reading arrives from one definition rather than drifting
between three settings modules.

**There is no web surface.** No URLconf, no Admin, no sessions, no templates — the verbs
are `find`, `send`, `status` and `run`, and the config surface is the wizard. `SECRET_KEY`
exists because Django insists on one; naming that in the value is more honest than
generating a secret nobody uses.

**This project has exactly one app and one model** — `openoutreach.config.SiteConfig`, the
answers a person gave. It is here because this is the program with a person in front of
it: the children are agent-first and read their configuration from the environment on
every run, keeping none of it, so somebody has to remember what was typed, and it is not
them. Nothing else belongs here — no pipeline model, no management command. That work
belongs in a child repo, released, then re-pinned.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from openoutfind import defaults as find_defaults

# Before `django.setup()`, which is why it is a call here and not a name in a dict.
find_defaults.allow_async_unsafe()

ROOT_DIR = Path(__file__).resolve().parent.parent

BASE_DIR = ROOT_DIR


def state_dir(root: Path) -> Path:
    """Where the operator's own files live: the checkout, or `~/.openoutreach` installed.

    Both children make the same choice for the same reason — from a wheel the package
    directory is inside site-packages, which is no place for a CRM, a mail history or a
    model cache, and may not be writable.

    `OPENOUTREACH_HOME` names it outright. The Docker image points it at the mounted
    volume: the sender keeps its Fernet key here (`OUTSEND_HOME`, below), and a key left in
    a `--rm` container's own filesystem is a new key every run — every secret stored with
    the last one stops opening. The finder's model cache lives here too, so it stops being
    downloaded again on every run.
    """
    override = os.environ.get("OPENOUTREACH_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    return root if (root / "manage.py").exists() else Path.home() / ".openoutreach"


def keep_private(database: Path, *, own_directory: bool) -> None:
    """Leave the store readable by the operator alone.

    The answers row holds the mailbox's app password and both paid keys in plaintext, beside
    every lead's name and address, and SQLite creates its files 0644 under the usual umask —
    so any account that can reach the directory could read all of it. Encrypting the values
    would not help: the key would have to live beside them. The files are what is closed.

    The file and its sidecars become 0600 on every run, which also closes an install made
    before this existed. The directory becomes 0700 only when it is this program's own: a
    `--db` can name a file in `/tmp`, and narrowing that directory would break everybody
    else on the machine. A symlink is never followed — on a shared directory somebody else
    could have planted one — and anything that cannot be narrowed (absent, someone else's,
    unreachable, a read-only filesystem) is left as it is: this runs at settings import, so
    it must never be the reason a verb fails. Only what each name is meant to be is
    narrowed — a regular file for the store and its sidecars, a directory for its own —
    so a `--db` that names a directory, or a FIFO planted as a sidecar, keeps its mode.
    """
    if os.name != "posix":  # the modes below mean nothing to Windows ACLs
        return
    if not database.name:  # `--db .` names no file; Django says so, not this
        return
    if own_directory:
        _narrow(database.parent, 0o700, stat.S_ISDIR)
    for suffix in ("", "-journal", "-wal", "-shm"):
        _narrow(database.with_name(database.name + suffix), 0o600, stat.S_ISREG)


def _narrow(path: Path, mode: int, is_kind) -> None:
    """chmod *path* through a descriptor opened without following a link, when what was
    opened passes *is_kind* (`stat.S_ISREG` or `stat.S_ISDIR`).

    One open, then `fchmod` on what was opened: no window between checking for a link and
    changing the mode, and no reliance on `chmod(follow_symlinks=False)`, which glibc
    before 2.32 cannot do at all. Safe for the store because this runs before any
    connection exists — closing a descriptor drops the process's SQLite locks on the file.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return
    try:
        if is_kind(os.fstat(descriptor).st_mode):
            os.fchmod(descriptor, mode)
    except OSError:
        pass
    finally:
        os.close(descriptor)


STATE_DIR = state_dir(ROOT_DIR)

# `--db PATH` sets OPENOUTREACH_DB. One file: the finder's leads and the sender's mail log
# are rows in the same store, which is the whole point of hosting both app sets here.
DEFAULT_DATABASE_PATH = STATE_DIR / "data" / "db.sqlite3"
DATABASE_PATH = Path(os.environ.get("OPENOUTREACH_DB") or DEFAULT_DATABASE_PATH).expanduser()
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
keep_private(DATABASE_PATH, own_directory=DATABASE_PATH == DEFAULT_DATABASE_PATH)

# Left alone, the sender would answer `~/.openoutsend` for its root — a second home
# appearing behind the operator's back for prompt lines nobody would think to look for.
os.environ.setdefault("OUTSEND_HOME", str(STATE_DIR))

# Spelled out rather than splatted from each child's `defaults.APPS`: this is the list
# that says what one process is, and reading it should not mean opening two other
# packages. The children's own lists stay the source of truth for *order* — both are in
# dependency order, and the sender's `emails` must follow its `leads`.
INSTALLED_APPS = [
    # `django.contrib.sites` is the finder's (`setup_crm` seeds Site 1); `auth` is the
    # sender's (`emails.Message` points at `AUTH_USER_MODEL`) and holds the one operator
    # both children read.
    "django.contrib.sites",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    # This host's one model: the answers a person gave, which both children then read as
    # their environment. First, because the wizard writes it before either child runs.
    "openoutreach.config.apps.ConfigAppConfig",
    "openoutfind.crm.apps.CrmConfig",
    "openoutfind.core.apps.CoreConfig",
    # The sender's deal machine: a deal's state and the log of its moves (AgenticFSM).
    "agentic_fsm.backends.django",
    "openoutsend.core",
    "openoutsend.leads",
    "openoutsend.emails",
]

SECRET_KEY = "openoutreach-has-no-web-surface"

DEBUG = False

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(DATABASE_PATH),
        # WAL lets `openoutreach status` read while a find or send pass holds a write
        # lock; without it a concurrent read fails with "database is locked".
        "OPTIONS": {
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
            "transaction_mode": "IMMEDIATE",
        },
    }
}

# Splatted rather than spelled out — see the module docstring. The finder is handed this
# host's database path because this host owns it; the sender has no settings of its own
# to splat, and reads what it runs with from the environment on every call.
globals().update(find_defaults.app_settings(STATE_DIR, DATABASE_PATH))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SITE_ID = 1

# Stored UTC, rendered in the operator's own zone wherever a day matters — the sender's
# send cap and sending window both count from *their* midnight, not the server's.
USE_TZ = True
TIME_ZONE = "UTC"
