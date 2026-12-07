"""Character credentials and servers from flags, the environment, or a credentials file.

The file is ~/.lotgdcli/credentials (LOTGD_CREDENTIALS overrides it), holding
`user=Name`, `server=https://...` and `password=...` lines for the default character,
plus one `[Name]` section (with its own `server=` and `password=`) per extra character.
The same name may appear under different servers. It's kept owner-only: the folder 0700
and the file 0600, tightened on read if something loosened them. `lotgd --save-login`
adds or updates one character in it. Explicit values win over LOTGD_USER/LOTGD_PASSWORD,
which win over the file. A character saved without a server uses --url / LOTGD_URL.
"""

import os
import stat
import sys
from pathlib import Path
from urllib.parse import urlparse

from .paths import HOME_DIR

CRED_FILE = Path(os.environ.get("LOTGD_CREDENTIALS") or HOME_DIR / "credentials").expanduser()
OLD_CRED_FILE = Path("~/.config/lotgdcli/credentials").expanduser()  # before 0.3.0


def _warn(msg):
    print(f"lotgdcli: {msg}", file=sys.stderr)


def _secure_dir(d):
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    if d == HOME_DIR and stat.S_IMODE(d.stat().st_mode) & 0o077:
        os.chmod(d, 0o700)


def _write_private(path, text):
    """Write text to path as 0600 from the start, so it's never readable by others."""
    _secure_dir(path.parent)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, 0o600)  # in case tmp already existed with looser bits
    os.replace(tmp, path)


def _migrate():
    """Move the old ~/.config/lotgdcli/credentials here, leaving one copy."""
    if CRED_FILE.exists() or not OLD_CRED_FILE.is_file() or "LOTGD_CREDENTIALS" in os.environ:
        return
    try:
        _write_private(CRED_FILE, OLD_CRED_FILE.read_text(encoding="utf-8"))
        OLD_CRED_FILE.unlink()
        try:
            OLD_CRED_FILE.parent.rmdir()  # only if now empty
        except OSError:
            pass
        _warn(f"moved credentials from {OLD_CRED_FILE} to {CRED_FILE}")
    except OSError as e:
        _warn(f"couldn't move {OLD_CRED_FILE} to {CRED_FILE}: {e}")


def normalize_server(url):
    """Canonical form of a server URL: scheme and host lowercase, one trailing slash."""
    url = (url or "").strip()
    if not url:
        return None
    if "://" not in url:
        url = "https://" + url
    u = urlparse(url)
    return f"{u.scheme.lower()}://{u.netloc.lower()}{u.path.rstrip('/')}/"


def _parse(text):
    """Parse the credentials file into (default, entries). Top-level `user=`/`server=`/
    `password=` lines are the default character; each `[Name]` section is another entry
    (it may repeat `user=Name`). An entry is {"name", "server", "password"}; default is
    one of the entries or None."""
    entries = []
    top = {}
    cur = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip()
            cur = {"name": name, "server": None, "password": None} if name else None
            if cur:
                entries.append(cur)
            continue
        k, _, v = stripped.partition("=")
        k, v = k.strip().lower(), v.strip()
        if not v:
            continue
        tgt = cur if cur is not None else top
        if k == "user" and cur is None:
            top["name"] = v
        elif k == "server":
            tgt["server"] = normalize_server(v)
        elif k == "password":
            tgt["password"] = v
    default = None
    if top.get("name"):
        default = {"name": top["name"], "server": top.get("server"), "password": top.get("password")}
        entries.insert(0, default)
    elif top.get("password"):  # password with no user: any character (old behavior)
        entries.append({"name": None, "server": top.get("server"), "password": top["password"]})
    return default, entries


def _read_file():
    """Return (default, entries) from the credentials file (see _parse)."""
    _migrate()
    if not CRED_FILE.is_file():
        return None, []
    mode = stat.S_IMODE(CRED_FILE.stat().st_mode)
    if mode & 0o077:
        try:
            os.chmod(CRED_FILE, 0o600)
            _warn(f"{CRED_FILE} was readable by others ({mode:o}); tightened it to 600")
        except OSError:
            _warn(f"{CRED_FILE} is readable by others ({mode:o}); run: chmod 600 {CRED_FILE}")
    return _parse(CRED_FILE.read_text(encoding="utf-8"))


def _fmt_entry(e, top):
    out = [f"user={e['name']}"] if top else [f"[{e['name']}]"]
    if e["server"]:
        out.append(f"server={e['server']}")
    out.append(f"password={e['password']}")
    return out


def _format(default, entries):
    blocks = []
    if default and default.get("password"):
        blocks.append(_fmt_entry(default, True))
    for e in entries:
        if e is default or not e["name"] or not e["password"]:
            continue
        blocks.append(_fmt_entry(e, False))
    return "\n\n".join("\n".join(b) for b in blocks) + "\n"


def _same(e, name, server):
    return e["name"] and e["name"].lower() == name.lower() and e["server"] == server


def save_credentials(user, password, server=None):
    """Add or update one character (name + server) in the file. Others are kept; the first
    character saved (or the existing default) stays the default."""
    server = normalize_server(server)
    default, entries = _read_file()
    entries = [e for e in entries if e["name"]]
    for e in entries:
        if _same(e, user, server):
            e["name"], e["password"] = user, password
            break
    else:
        entries.append({"name": user, "server": server, "password": password})
    _write_private(CRED_FILE, _format(default or entries[0], entries))
    return CRED_FILE


def saved_characters():
    """(name, server) of each character with a saved password (no passwords), default first."""
    default, entries = _read_file()
    return [(e["name"], e["server"]) for e in entries if e["name"] and e["password"]]


def find_entry(user=None, server=None):
    """The saved entry for `user` on `server` (either may be None). With no user, the
    default character (if it's on that server), else the first saved one on it. An entry
    saved without a server matches any server."""
    default, entries = _read_file()
    server = normalize_server(server)
    named = [e for e in entries if e["name"]]
    ok = lambda e: not server or e["server"] in (None, server)
    if not user:
        if default and ok(default):
            return default
        return next((e for e in named if ok(e)), None)
    cands = [e for e in named if e["name"].lower() == user.lower() and ok(e)]
    cands.sort(key=lambda e: e["server"] != server)  # exact server match first
    return cands[0] if cands else None


def default_server():
    """The default character's saved server, if any."""
    default, _ = _read_file()
    return default["server"] if default else None


def load_credentials(user=None, password=None, server=None):
    """Return (user, password, server); any may be None. With no user, use LOTGD_USER, then
    the file's default character. A saved password is only used for the character and
    server it was saved for, so `-u Other` never sends one character's password while
    logging in as another. The server comes from `server` if given, else the saved entry's."""
    user = user or os.environ.get("LOTGD_USER") or None
    password = password or os.environ.get("LOTGD_PASSWORD") or None
    entry = find_entry(user, server)
    if not user and entry:
        user = entry["name"]
    if entry and not password:
        password = entry["password"]
    if not password:  # old file with a password but no user line
        _, entries = _read_file()
        password = next((e["password"] for e in entries if not e["name"]), None)
    return user, password, normalize_server(server) or (entry["server"] if entry else None)
