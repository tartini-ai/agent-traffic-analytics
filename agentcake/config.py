"""Settings: agentcake/defaults.json, then the user's $CAKE_HOME/config.json, then $CAKE_PORT.

defaults.json lists every setting once: its default, how a typed value is checked (choices, min, max, pattern,
zone: a name the timezone database knows, or path_parts: parts of a path, comma-separated, tidied by _path_parts)
and what it is for ("about"), the way PostHog 1.0's posthog/settings.py gives each setting a default that the
environment can override. config.json holds only what the user set (cake 0.3.x wrote every value there; such files keep
working). load_cfg() merges the three; sources() says where each value came from; coerce(key, text) turns what was
typed into a checked value or raises ValueError naming what is allowed; base_url() is the local page's address.
save_user() and ensure_cfg() change config.json under writing(): one writer at a time, across processes.
A setting marked "retired" no longer does anything: it keeps its default for the code that still reads it, and
coerce() refuses every value with the reason (mask_inputs since 0.4.0: cake.js masks every input, data/privacy.json).
"""
import json
import os
import re
import secrets
from urllib.parse import urlsplit

from agentcake import files, paths
from agentcake.datafiles import load, sizes
from agentcake.wording import raw

LOCAL_HOST = "127.0.0.1"  # protocol: the local page only ever listens on loopback (a design rule, never a setting)
JSON_INDENT = 2  # protocol: config.json keeps the two-space layout cake 0.3.x wrote
TRUE_WORDS = ("1", "true", "yes", "on")
TYPES = {"str": str, "int": int, "float": float, "bool": bool}
DASHBOARD_SETTINGS = ("dashboard_listen", "dashboard_url")  # the dashboard at a web address (dashboard_server.py)
PART_SEPARATOR = ","  # protocol: a setting marked path_parts in defaults.json lists its parts comma-separated

SCHEMA = load("defaults.json")
DEFAULTS = {key: spec["default"] for key, spec in SCHEMA.items()}
SETTABLE = set(DEFAULTS)


def user_settings():
    """What the user set: config.json as written ({} before the first save); a 0.3.3 max_db_mb is the budget."""
    try:  # no look first: Windows may refuse a look at its metadata while the file is there
        text = files.read_text(paths.config_file())  # on Windows, read again while a save replaces it (files.py)
    except FileNotFoundError:  # before the first save
        return {}
    user = json.loads(text)
    if "max_db_mb" in user:  # 0.3.3's name for the budget: kept as the budget unless one was set since
        user.setdefault("budget_mb", int(user.pop("max_db_mb")))
    return user


def load_cfg():
    c = dict(DEFAULTS)
    c.update(user_settings())
    if os.environ.get("CAKE_PORT"):
        c["port"] = int(os.environ["CAKE_PORT"])
    return c


def sources():
    """Where each setting's value comes from: 'default', 'user' (config.json) or 'env' ($CAKE_PORT)."""
    user = user_settings()
    keys = list(DEFAULTS) + [k for k in user if k not in DEFAULTS]
    return {k: "env" if k == "port" and os.environ.get("CAKE_PORT") else "user" if k in user else "default" for k in keys}


def save_cfg(c):
    """Write c as config.json, atomically. Pass what the user set (user_settings()), not load_cfg()'s merge, read while
    holding writing(), as save_user does. On Windows the swap is tried again while a request reads config.json
    (files.py)."""
    paths.make_home()
    cfg = paths.config_file()
    tmp = cfg + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=JSON_INDENT)
    files.replace(tmp, cfg)


def writing():
    """The settings lock, across processes (locks.py on config.lock). The settings page, `agentcake config set` and a
    first start making the site key each read config.json, change it and write it back through config.json.tmp: one
    at a time, none writes over another's change or swaps in another's file. It is not re-entrant: a thread that
    holds it and calls save_user() or ensure_cfg() waits for itself (nothing does)."""
    from agentcake import locks  # here: the commands that only read the settings load no more than before

    paths.make_home()
    return locks.exclusive(paths.config_lock_file(), wait=True)


def save_user(**values):
    """Set these keys in config.json, keeping what else the user set (under writing())."""
    with writing():
        _update(values)


def _update(values):
    user = user_settings()
    user.update(values)
    save_cfg(user)


def ensure_cfg():
    """The settings, after making the site key on first use (it is kept in config.json). Looked for again under
    writing(): two first starts at once keep one key."""
    if not user_settings().get("site_key"):
        with writing():
            if not user_settings().get("site_key"):
                _update({"site_key": "ck_" + secrets.token_hex(sizes()["random_bytes"]["site_key"])})
    return load_cfg()


def base_url(c=None):
    return f"http://{LOCAL_HOST}:{(c or load_cfg())['port']}"


def _path_prefix(v):
    v = "/" + v.strip().strip("/")
    return "" if v == "/" else v


def _folder(v):
    """A folder as a full path; a blank value clears the setting (os.path.abspath of "" is the current folder)."""
    return os.path.abspath(os.path.expanduser(v)) if v.strip() else ""


def _path_part(part):
    """A part of a path as typed: a pasted address keeps only its path (the root for none, which its check refuses as
    it refuses a pasted root), and a query or a fragment is cut off; a query or a fragment alone names no path and
    stays as typed, for its check to refuse (it would otherwise be saved as nothing, clearing the setting)."""
    if "://" in part:
        try:
            part = urlsplit(part).path or "/"
        except ValueError:  # an address that cannot be read stays as typed, and its check says what is expected
            return part
    return re.split(r"[?#]", part, maxsplit=1)[0] or part


def split_parts(value):
    """The parts of a path_parts setting, as saved (each stripped, none empty)."""
    return tuple(part.strip() for part in (value or "").split(PART_SEPARATOR) if part.strip())


def _path_parts(v):
    """Parts of a path (shop_pages.py), each once, joined by a comma and a space; nothing typed clears the setting."""
    parts = [_path_part(part) for part in split_parts(v)]
    return (PART_SEPARATOR + " ").join(dict.fromkeys(part for part in parts if part))


# how typed text is tidied before it is checked; any other text setting is only stripped, or, marked path_parts in
# defaults.json, tidied by _path_parts. dashboard_url is kept in lower case, as browsers write a host name in Origin
# and Host, which the dashboard listener compares with it (dashboard_server.py).
NORMALIZE = {"site_domain": lambda v: re.sub(r"^https?://", "", v).strip("/"),
             "site_dir": _folder,
             "path_prefix": _path_prefix,
             "dashboard_url": lambda v: v.strip().lower()}


def _invalid(key, rule, **values):
    return ValueError(raw("invalid_setting").get(key) or raw(rule).format(key=key, **values))


def coerce(k, v):
    spec = SCHEMA[k]
    if "retired" in spec:
        raise _invalid(k, "invalid_retired")
    kind = TYPES[spec["type"]] if "type" in spec else type(spec["default"])
    if kind is bool:
        return str(v).lower() in TRUE_WORDS
    if kind in (int, float):
        v = kind(v)
        if "choices" in spec and v not in spec["choices"]:
            raise _invalid(k, "invalid_choice", choices=", ".join(map(str, spec["choices"])))
        if "min" in spec and v < spec["min"]:
            raise _invalid(k, "invalid_min", min=spec["min"])
        if "max" in spec and v > spec["max"]:
            raise _invalid(k, "invalid_max", max=spec["max"])
        return v
    v = NORMALIZE.get(k, _path_parts if spec.get("path_parts") else str.strip)(v)
    empty_allowed = spec["default"] == ""  # an empty public_listen or path_prefix turns server mode off
    if "pattern" in spec and (v or not empty_allowed) and not re.fullmatch(spec["pattern"], v):
        raise _invalid(k, "invalid_pattern")
    if spec.get("zone") and v:
        # imported to check a time zone only: every command, --version too, reads the settings (tests/test_cli.py)
        from agentcake import timezone
        if not timezone.known(v):  # never a path or SQL: only a name zoneinfo lists
            raise _invalid(k, "invalid_pattern")
    return v


def refused(c, keys):
    """The first of keys whose value, as config.json holds it, `config set` would refuse or save in another form, with
    words that say what to write: (key, words); else None. config.json written by hand skips config set's checks: the
    dashboard listener and doctor hold DASHBOARD_SETTINGS to them all the same (dashboard_server.py). keys are settings
    of text: a value of another type (a number, true, a list) gets the rule's words, a value config set refuses what
    config set says to it, and a value it would save in another form (in lower case, without spaces around it) that
    form."""
    for key in keys:
        value = c[key]
        if not isinstance(value, str):
            return key, str(_invalid(key, "invalid_pattern"))
        try:
            saved = coerce(key, value)
        except ValueError as said:
            return key, str(said)
        if saved != value:
            return key, raw("setting_saved_form").format(value=saved)
    return None
