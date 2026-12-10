"""`doctor` in server mode: what sits in front of AgentCake, and how to change it.

identify(answer_headers, arrival_names) -> the platforms of data/doctor.json "platforms" whose headers are there, in
that file's order (the most specific first: a CDN before the load balancer behind it). A platform is known by a header
it adds to the self-check's answer, by name, or by name and a part of its value (Via: 1.1 google), or by the name of a
header it adds to the request, as collect keeps the names of every request header (values are kept for only a few).
by_range(label): the platform whose address ranges carry that label in the bundled lists (data/lists/ip_ranges.json).

What to change, as a sentence of data/copy.en.json, with the path prefix and the host filled in:
    headers_fix(found, changed)   headers removed or replaced (changed: {name: what came, None when removed}): the
                                  first platform that has a "fix", else the general one; but the code that forwards
                                  the uploads when the User-Agent changed other than to a platform's own ("user_agent")
    address_fix(platforms, path)  AgentCake sees the platform's address instead of the visitor's: on the subdomain route
                                  its DNS change ("dns_fix"), on the same-site path its "address_fix"; else the general
                                  one of the route
    dns_fix(platform)             the DNS record of public_url leads to the platform
    status_fix(platforms, status) the upload didn't reach AgentCake and the answer has this status: the first platform's
                                  "status_fix" for it (CloudFront's 403: a method its behavior doesn't allow), else the
                                  general one, the path rule
"""
from urllib.parse import urlsplit

from agentcake.datafiles import load
from agentcake.wording import text

GENERAL_HEADERS_FIX = "doctor_public_fix_headers"
LANGUAGE_FIX = "doctor_public_fix_language"  # the general change when the Host came as sent: no Host setting
OWN_CODE_FIX = "doctor_public_fix_own_code"
USER_AGENT, HOST = "User-Agent", "Host"  # as the self-check names the headers it compares
PATH_ROUTE = "path"  # data/doctor.json fix_route: a platform's change for the same-site path only
MADE_UP_FIX, MADE_UP_PATH_FIX = "doctor_public_made_up_fix", "doctor_public_made_up_fix_path"  # no platform's own
GENERAL_ADDRESS_FIX = {False: "doctor_public_fix_address", True: "doctor_public_fix_address_path"}  # by path route
# with proxy_hops above 0, X-Forwarded-For is read and X-Cake-Client-IP is not (netfacts.py): what to change says so
HOPS_ADDRESS_FIX = "doctor_public_fix_address_hops"
GENERAL_STATUS_FIX = "doctor_public_fix_forward"


def platforms():
    return load("data/doctor.json")["platforms"]


def identify(answer_headers, arrival_names=()):
    answer = [(name.lower(), value.lower()) for name, value in answer_headers]
    names = {name.lower() for name in arrival_names} | {name for name, _ in answer}
    return [platform for platform in platforms() if any(_matches(rule, answer, names) for rule in platform["match"])]


def _matches(rule, answer, names):
    if "contains" not in rule:
        return rule["header"] in names
    return any(name == rule["header"] and rule["contains"] in value for name, value in answer)


def by_range(label):
    return next((platform for platform in platforms() if label and platform.get("range_label") == label), None)


def names(found):
    """The platforms' names as a line lists them: data/doctor.json's shown_platforms of them, else the first ones and
    how many more, so that a long chain keeps the line within its words; all of them when that takes no more words
    (Codex review, B7 round 6, item 8)."""
    listed, shown = [platform["name"] for platform in found], load("data/doctor.json")["shown_platforms"]
    every = ", ".join(listed)
    if len(listed) <= shown:
        return every
    first, more = listed[:shown - 1], len(listed) - shown + 1
    fewer = text("doctor_public_platforms_more", platforms=", ".join(first), count=more)
    return every if len(every.split()) <= len(fewer.split()) else fewer


def headers_fix(found, changed=None, path=True, **values):
    changed = changed or {}
    if USER_AGENT in changed and not _platforms_own(found, changed[USER_AGENT]):
        return text(OWN_CODE_FIX, **values)  # no platform found changes it that way: what forwards the uploads does
    key = next((platform["fix"] for platform in found if _keeps(platform, changed, path)), None)
    return text(key or (LANGUAGE_FIX if changed and HOST not in changed else GENERAL_HEADERS_FIX), **values)


def _keeps(platform, changed, path):
    """Whether a platform's change makes it keep each header that came changed (data/doctor.json fix_headers), on the
    route the self-check took (fix_route: a change for the same-site path only)."""
    return (bool(platform.get("fix")) and set(changed) <= set(platform.get("fix_headers", ()))
            and (path or platform.get("fix_route") != PATH_ROUTE))


def own_values(header):
    """What any platform sends on its own in place of the browser's header (User-Agent: CloudFront's name)."""
    return {platform["user_agent"] for platform in platforms() if platform.get("user_agent")} \
        if header == USER_AGENT else set()


def _platforms_own(found, agent):
    """Whether a User-Agent that came in place of the one sent is one a platform found sends on its own."""
    return agent is not None and any(platform.get("user_agent") == agent for platform in found)


def made_up_fix(found, path, **values):
    """What to change when doctor's made-up X-Cake-JA4 was taken: the first platform found with a change of its own for
    it (data/doctor.json made_up_fix), else the load balancer's (the same-site path) or the Caddyfile's line."""
    key = next((platform["made_up_fix"] for platform in found if platform.get("made_up_fix")),
               MADE_UP_PATH_FIX if path else MADE_UP_FIX)
    return text(key, **values)


def address_fix(found, path, **values):
    """What to change when the visitor's address came as a CDN's: on the same-site path with proxy_hops above 0, set
    proxy_hops right or use X-Cake-Client-IP (HOPS_ADDRESS_FIX); else the first platform's, or the general one."""
    if path and values.get("hops"):
        return text(HOPS_ADDRESS_FIX, **values)
    role = "address_fix" if path else "dns_fix"
    key = next((platform[role] for platform in found if platform.get(role)), GENERAL_ADDRESS_FIX[path])
    return text(key, **values)


def dns_fix(platform, **values):
    return text(platform.get("dns_fix") if platform and platform.get("dns_fix") else GENERAL_ADDRESS_FIX[False], **values)


def status_fix(found, status, **values):
    key = next((platform["status_fix"][str(status)] for platform in found
                if str(status) in platform.get("status_fix", {})), GENERAL_STATUS_FIX)
    return text(key, **values)


def fix_values(c, url):
    """What the sentences that say what to change are filled with: the host of url, path_prefix and proxy_hops."""
    return {"host": (urlsplit(url).hostname or "").rstrip("."), "prefix": c.get("path_prefix") or "",
            "hops": c.get("proxy_hops") or 0}
