"""Whether an rrweb event shows a captcha that asks the shopper something (data/shop.json captcha), for the orders
report (shop_dom.py).

A captcha shows when a frame or an element that shows one is added, or given the address that shows it: each marker
reads one attribute (a challenge frame's rr_src, HUMAN's id) whose value says everything, so a change of an attribute
holds all of it. An add is its node alone, as rrweb's replayer builds it, and a frame's document comes whole
(rrweb_dom.py); what is written inside a frame element (its fallback) is never shown.

    WORD                    a part of every marker's value: an event whose text lacks it shows none
    captcha(attributes) -> whether an element of these attributes shows one
    shows(text) -> whether an rrweb event's text adds one, or gives one the address that shows it
"""
import json

from agentcake.datafiles import load
from agentcake.rrweb_dom import DOCUMENT, ELEMENT, FRAME, FULL_SNAPSHOT, INCREMENTAL, MUTATION

MARKERS = load("data/shop.json")["captcha"]
WORD = "captcha"  # protocol: a part of every captcha marker of shop.json (tests/test_shop_dom.py checks)


def captcha(attributes):
    """Whether an element of these attributes shows a captcha that asks the shopper something (shop.json captcha)."""
    if not isinstance(attributes, dict):
        return False
    for marker in MARKERS:
        value = attributes.get(marker["attribute"])
        if not isinstance(value, str):
            continue
        if "word" in marker and marker["word"] not in value.split():
            continue
        if "contains" in marker and (marker["contains"] not in value or marker.get("contains_too", "") not in value):
            continue
        if marker.get("unless_contains") and marker["unless_contains"] in value:
            continue
        return True
    return False


def shows(text):
    try:
        event = json.loads(text)
    except (ValueError, RecursionError):  # an upload is untrusted: nested deeper than json reads
        return False
    data = event.get("data") if isinstance(event, dict) else None
    if not isinstance(data, dict):
        return False
    if event.get("type") == FULL_SNAPSHOT:
        stack = [data.get("node")]
    elif event.get("type") == INCREMENTAL and data.get("source") == MUTATION:
        changes = data.get("attributes") if isinstance(data.get("attributes"), list) else []
        if any(isinstance(entry, dict) and captcha(entry.get("attributes")) for entry in changes):
            return True
        adds = [entry.get("node") for entry in data.get("adds") if isinstance(entry, dict)] \
            if isinstance(data.get("adds"), list) else []
        if any(_is_captcha(node) for node in adds):  # each built alone,
            return True
        stack = [node for node in adds if isinstance(node, dict) and node.get("type") == DOCUMENT]  # a frame's whole
    else:
        return False
    while stack:
        node = stack.pop()
        if _is_captcha(node):
            return True
        if isinstance(node, dict) and isinstance(node.get("childNodes"), list) and not _is_frame(node):
            stack.extend(node["childNodes"])
    return False


def _is_captcha(node):
    return isinstance(node, dict) and node.get("type") == ELEMENT and captcha(node.get("attributes"))


def _is_frame(node):
    """Whether a node is a frame element, whose own children (its fallback) are never shown."""
    return node.get("type") == ELEMENT and isinstance(node.get("tagName"), str) and node["tagName"].lower() == FRAME
