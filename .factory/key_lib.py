# Generated from `tl-product-ideas` (.factory/key_lib.py), do not edit here.
"""The keys of the two GitHub Apps, kept for this user on this computer (ADR-034).

On Windows they are in the Credential Manager. On Linux and macOS each key is a file of its own, readable by this user
only, in `$TL_FACTORY_KEYS`, or else `$XDG_CONFIG_HOME/tl-factory/keys`, or else `~/.config/tl-factory/keys`; the file's
time is the day the key was stored. A file that other users can read is refused.

No function here prints a key, and an error never holds a part of one. C3.7's `token` and `verify` read them with `read`.
The Credential Manager's own window cannot take a key: it stores two bytes a character, and a credential holds 2,560.
"""
import datetime as dt
import os
import re

try:
    import ctypes
    from ctypes import wintypes
except (ImportError, ValueError):  # no Windows API here
    ctypes = wintypes = None

APPS = ("trislab-factory", "trislab-verifier")
ROTATE_DAYS = 90
PREFIX = "tl-factory/"
GENERIC, LOCAL_MACHINE, LIMIT, NOT_FOUND = 1, 2, 2560, 1168
PEM = re.compile(r"-----BEGIN ((?:RSA )?PRIVATE KEY)-----\n[A-Za-z0-9+/=\n]+\n-----END \1-----\n?")


class KeyStoreError(RuntimeError):
    pass


class _Credential(ctypes.Structure if os.name == "nt" else object):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("BlobSize", wintypes.DWORD),
                ("Blob", ctypes.c_void_p), ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


def _api():
    api, pointer = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.POINTER(_Credential)
    api.CredWriteW.argtypes = [pointer, wintypes.DWORD]
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(pointer)]
    api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    return api


def _failed(what):
    return KeyStoreError(f"{what}: Windows error {ctypes.get_last_error()}")


def _win_write(name, key):
    api, blob = _api(), key.encode("ascii")
    buffer = ctypes.create_string_buffer(blob, len(blob))
    credential = _Credential(Type=GENERIC, TargetName=PREFIX + name, UserName=name, Persist=LOCAL_MACHINE,
                             BlobSize=len(blob), Blob=ctypes.cast(buffer, ctypes.c_void_p))
    if not api.CredWriteW(ctypes.byref(credential), 0):
        raise _failed(f"the key of {name} cannot be stored")


def _win_read(name):
    api, found = _api(), ctypes.POINTER(_Credential)()
    if not api.CredReadW(PREFIX + name, GENERIC, 0, ctypes.byref(found)):
        if ctypes.get_last_error() == NOT_FOUND:
            return None
        raise _failed(f"the key of {name} cannot be read")
    try:
        c = found.contents
        ticks = (c.LastWritten.dwHighDateTime << 32) + c.LastWritten.dwLowDateTime  # 100 ns since 1601
        when = dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(microseconds=ticks // 10)
        return ctypes.string_at(c.Blob, c.BlobSize).decode("ascii"), when
    finally:
        api.CredFree(found)


def _win_delete(name):
    if not _api().CredDeleteW(PREFIX + name, GENERIC, 0):
        raise _failed(f"the key of {name} cannot be removed")


def _folder():
    base = os.environ.get("TL_FACTORY_KEYS")
    if not base:
        config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        base = os.path.join(config, "tl-factory", "keys")
    return base


def _path(name):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise KeyStoreError("a key's name has only letters, digits, dots, dashes and underscores")
    return os.path.join(_folder(), name + ".pem")


def _file_write(name, key):
    path = _path(name)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as f:
            f.write(key)
        os.replace(tmp, path)
    except OSError as e:
        raise KeyStoreError(f"the key of {name} cannot be stored: {type(e).__name__}") from None


def _file_read(name):
    path = _path(name)
    try:
        info = os.stat(path)
        if info.st_mode & 0o077:
            raise KeyStoreError(f"{path} can be read by other users: run chmod 600 on it, or store the key again")
        with open(path, encoding="ascii") as f:
            return f.read(), dt.datetime.fromtimestamp(info.st_mtime, dt.timezone.utc)
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as e:
        raise KeyStoreError(f"the key of {name} cannot be read: {type(e).__name__}") from None


def _file_delete(name):
    try:
        os.remove(_path(name))
    except OSError as e:
        raise KeyStoreError(f"the key of {name} cannot be removed: {type(e).__name__}") from None


_WINDOWS = os.name == "nt"


def write(name, key):
    (_win_write if _WINDOWS else _file_write)(name, key)


def read(name):
    """(key, when it was stored), or None when there is no key."""
    return (_win_read if _WINDOWS else _file_read)(name)


def delete(name):
    (_win_delete if _WINDOWS else _file_delete)(name)


def load(app, path):
    """The key in a .pem file that GitHub made for this app."""
    other = next((a for a in APPS if a != app and os.path.basename(path).lower().startswith(a)), None)
    if other:
        raise KeyStoreError(f"the file's name says it is the key of {other}, not of {app}")
    try:
        with open(path, encoding="ascii") as f:
            key = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise KeyStoreError(f"{path} cannot be read: {type(e).__name__}") from None
    if not PEM.fullmatch(key):
        raise KeyStoreError(f"{path} is not the private key (.pem) that GitHub gives")
    if len(key) > LIMIT:
        raise KeyStoreError(f"the key is longer than the {LIMIT} bytes that a credential holds")
    return key


def store(app, path):
    """Stores the key, or replaces an older one, and reads it back."""
    key = load(app, path)
    write(app, key)
    back = read(app)
    if not back or back[0] != key:
        raise KeyStoreError(f"the key of {app} was stored, but reads back differently: keep the file")


def status(now, find=read):
    """(lines, whether both keys are there and young enough)."""
    out, good = [], True
    for app in APPS:
        got = find(app)
        if not got:
            out.append(f"{app}: no key")
            good = False
            continue
        age = (now - got[1]).days
        late = age >= ROTATE_DAYS
        good = good and not late
        out.append(f"{app}: stored {got[1].astimezone():%Y-%m-%d}, " +
                   ("replace it now" if late else f"days left until it is replaced: {ROTATE_DAYS - age}"))
    return out, good
