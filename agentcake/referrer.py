"""The address of the page a visitor came from, as cake.js 0.4.0 and 0.4.1 kept it whole in each page record (`ref`,
document.referrer). PRIVACY.md says AgentCake keeps only its domain, which is all cake.js has sent since 0.4.2 (`rd`,
static/src/source.js). The cleaning of stored data keeps only the origin of it (replay_mask.py), as a browser sends a
referrer by its default policy (strict-origin-when-cross-origin), and web_props.py takes such a session's referring
domain from that as it did from the whole address.

    origin(record) -> 1 when it made a page record's referrer its origin, else 0
    MARK                                    how a record's stored text names the referrer, to look for first
"""
from agentcake import addresses
from agentcake.datafiles import sizes
from agentcake.replay_rules import replace

PAGE, REFERRER = "page", "ref"  # protocol: cake.js 0.4.0's and 0.4.1's page record, and the referrer in it
MARK = f'"{REFERRER}"'


def origin(record):
    """Keep only the origin of a page record's referrer (see the module docstring); 1 when that changed it, else 0."""
    return replace(record, REFERRER, _origin) if record.get("ty") == PAGE else 0


def _origin(address):
    """scheme://host:port/ of an address, without a name and a password in front of the host; '' for one without a
    host, or one urllib can't read. It is read as far as web_props reads a referrer for its domain."""
    parts = addresses.split(address[:sizes()["max_chars"]["url"]])
    host = parts.netloc.rpartition("@")[-1] if parts else ""
    return f"{parts.scheme}://{host}/" if host else ""
