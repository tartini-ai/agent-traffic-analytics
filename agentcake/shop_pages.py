"""Which page of a shop a path is: a product page, the cart, checkout or the order page.

The site owner names each kind by parts of its path, in four settings (agentcake/defaults.json): shop_product_paths,
shop_cart_paths, shop_checkout_paths and shop_order_paths. A page is of a kind when its path contains one of the
kind's parts, as PostHog 1.0 defined an action by a page's address (posthog/models.py at tag 1.0.0: ActionStep.url,
matched with LIKE '%url%' in EventManager._filters). The path is the page view's location.pathname, the path the Paths
table and the Path funnel show. Likely intent reads them (intent.py): a session that opens the cart, checkout or the
order page is Shopping. When parts of more than one kind are in a path, the longest part names the page, so
/checkout/success is the order page and not checkout; between parts of the same length, the later step does. A part is
matched as the browser writes a path (opened): /café, as the address bar shows it, is the /caf%C3%A9 a page view's path
holds. A | is one part in both its forms: Chromium writes it as %7C, and Firefox and Safari leave it.

    STEPS                               the kinds, in the order a shopper reaches them
    SETTINGS                            {kind: the setting that names it}
    parts(c) -> {kind: (part, ...)}     the kinds the settings c name, in STEPS order, each part opened; a kind without
                                        parts is left out
    page_type(path, parts) -> kind or None
    opened(path) -> the path as the browser writes it: controls, the space, " < > ^ ` { } and every character beyond
                    ASCII as %XX of their UTF-8 bytes, as the URL standard's path percent-encode set does; anything
                    else, a % escape included, as it is

The settings are tidied and checked as every setting is (config.coerce: marked path_parts in defaults.json), so
`agentcake config set` and the settings page save them alike: each part starts with /, without a query or a fragment.
"""
import string
from urllib.parse import quote

from agentcake.config import split_parts

STEPS = ("product", "cart", "checkout", "order")
SETTINGS = {step: f"shop_{step}_paths" for step in STEPS}
# The marks opened() keeps as they are (and letters and digits): all but " < > ^ ` { }, which the URL standard's path
# percent-encode set writes as %XX in a path, as it does controls, the space and every character beyond ASCII
KEPT = "".join(mark for mark in string.punctuation if mark not in '"<>^`{}')  # protocol: the URL standard's path set
BAR = ("|", "%7C")  # protocol: the one mark that Chromium escapes in a path and the URL standard does not


def parts(c):
    found = {step: tuple(opened(part).replace(*BAR) for part in split_parts(c.get(SETTINGS[step]))) for step in STEPS}
    return {step: found[step] for step in STEPS if found[step]}


def opened(path):
    return quote(path, safe=KEPT, errors="replace")


def page_type(path, kinds):
    """The kind whose longest part the path contains (the later step between parts of one length), or None."""
    path, best, best_length = path.replace(*BAR), None, 0
    for step in STEPS:
        for part in kinds.get(step, ()):
            if part in path and len(part) >= best_length:
                best, best_length = step, len(part)
    return best
