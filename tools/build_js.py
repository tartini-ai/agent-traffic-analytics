"""Build AgentCake's page script, agentcake/static/cake.js, from its sources: a tool of the repository, which the
package does not carry (the release leaves agentcake/static/src/ out and ships the built file).

cake.js is made from the sources in agentcake/static/src/, in the order agentcake/data/cakejs.json lists them
("build" -> "parts"), plus the "script" settings and the data files listed under "build" -> "data" (the privacy rules
of agentcake/data/privacy.json), which become the CFG object every part reads: no number or name is written in the
sources. Each part runs inside its own function within one enclosing function, so nothing reaches the
page but window.cake; the parts share a private namespace, C. The licences of the vendored third-party parts are kept
in /*! ... */ comments at the top. The development build is this plain concatenation; the release build minifies the
same output and keeps those comments.

The script leaves an empty object between its two runtime markers; when cake serves /cake.js, agentcake/assets.py puts
the values that belong to one installation there (the site key, settings the site owner turned on).

    python3 -I tools/build_js.py           write agentcake/static/cake.js
    python3 -I tools/build_js.py --check   exit 1 when the committed cake.js is not what the sources make now
"""
import argparse
import hashlib
import json
import os
import sys

PACKAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agentcake")
CONFIG_PATH = os.path.join(PACKAGE_DIR, "data", "cakejs.json")
SOURCE_MAP_PREFIX = "//# sourceMappingURL="

# How a part is put into the enclosing function: "scoped" runs it at once in its own function; "umd" does the same but
# hides any module loader of the page (a UMD wrapper would hand its export to the page's AMD or CommonJS instead of to
# cake); "deferred" makes it a function that cake.js calls when it starts (botscent starts itself when it runs).
SCOPED_OPEN = "  ;(function () {"
SCOPED_CLOSE = "  }).call(SCOPE)"
HIDE_LOADERS = "  var exports, module, define // the UMD wrapper below gives its export to SCOPE, not to a page loader"
# The browser's own, for every part: a page's scripts may have a class, a function or a variable of such a name (class
# Node {} in a list or a tree, class Blob {} in a game, const URL = '/api'). Its classes and constants leave the
# window's property of that name as it is, so what the parts call by its bare name (WINDOW_NAMES) is read from the
# window once, as cake.js starts. Its functions and vars take the property's place. So a DOM interface (NODE_NAMES) is
# the one that the prototypes of a node lead to, by a property that it alone defines, and URL is read by the second name
# that the URL standard gives it. The nodes are the document and its root element, not one made for it: a library may
# have createElement give things of its own (the Shadow DOM of webcomponents.js 0.7). What changes while a page is open
# (innerWidth, scrollY) the parts read from the window each time. One that can't be read (an ad blocker may have a
# script stop as it reads it) is undefined, and the others are there all the same.
# What the page has named so doesn't count for a node's property either (nativeValue): that is for the parts too.
# Nothing here goes by Reflect or a list's find(), which pages had of their own before the browsers had them.
# The document is the real one. Frameworks for micro-frontends (qiankun, micro-app, Garfish) run an app's scripts in a
# sandbox and hand them a stand-in for it, which the browser's own functions refuse; its elements tell which document
# they are of.
NODE_NAMES = ("Node", "Document", "Element", "URL")
WINDOW_NAMES = """
AbortController Array ArrayBuffer Audio Blob Boolean CSSConditionRule CSSGroupingRule CSSMediaRule CSSRule
CSSSupportsRule CompressionStream CustomEvent DataView Date DragEvent Error Float32Array Float64Array Function
HTMLCanvasElement HTMLFormElement HTMLImageElement ImageData Int16Array Int32Array Int8Array Intl JSON Map Math MimeType
MimeTypeArray MouseEvent MutationObserver Navigator Notification Number Object PluginArray Promise Proxy Reflect RegExp
Response Set String Symbol TextEncoder URLSearchParams Uint16Array Uint32Array Uint8Array Uint8ClampedArray WeakMap
WeakSet Worker cancelAnimationFrame clearInterval clearTimeout console createImageBitmap crypto customElements
encodeURIComponent fetch getComputedStyle history isFinite matchMedia navigator performance requestAnimationFrame
requestIdleCallback screen setInterval setTimeout
""".split()
OWN_NAMES = """\
  var own = {}
  'NAMES'.split(', ').forEach(function (name) {
    try {
      own[name] = window[name]
    } catch (e) {}
  })
  var { NAMES } = own
""".replace("NAMES", ", ".join(WINDOW_NAMES)) + """\
  function definedBy(node, name) {
    do node = Object.getPrototypeOf(node)
    while (node && !Object.prototype.hasOwnProperty.call(node, name))
    return node
  }
  function nativeValue(node, name) {
    var property = Object.getOwnPropertyDescriptor(definedBy(node, name) || {}, name) || {}
    return property.get ? property.get.call(node) : property.value
  }
  var document = (function () {
    try {
      if (nativeValue(handed, 'nodeType') === 9) return handed // protocol: DOCUMENT_NODE
    } catch (e) {}
    return handed.documentElement.ownerDocument
  })()
  var Node = definedBy(document, 'nodeType').constructor
  var Document = definedBy(document, 'createElement').constructor
  var Element = definedBy(nativeValue(document, 'documentElement'), 'getBoundingClientRect').constructor
  var URL = window.webkitURL || window.URL"""

# cake.js's own script element: as a loader tells it that runs the text itself (a sandbox), or as the browser does. Not a
# picture that the page has named currentScript. The element's own name tells: a page may have an
# Object.prototype.toString of its own.
TAG = """\
  var TAG = (function () {
    var tag = handed.currentScript
    try {
      if (tag.localName === 'script') return tag
    } catch (e) {} // none, or a frame of another site that the page has named so
    return nativeValue(document, 'currentScript')
  })()"""


def load_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def read_part(part):
    """A source file's text; a vendored file's trailing source-map comment is dropped (the map is not shipped)."""
    text = read(os.path.join(PACKAGE_DIR, part["file"])).rstrip("\n")
    last_line = text.rsplit("\n", 1)[-1]
    if last_line.startswith(SOURCE_MAP_PREFIX):
        text = text[: -len(last_line)].rstrip("\n")
    return text


def licence_comment(part):
    text = read(os.path.join(PACKAGE_DIR, part["licence"])).strip()
    if "*/" in text:
        raise ValueError(f"{part['licence']} would end the comment that carries it")
    return f"/*! {part['name']} {part['version']} ({part['source']}):\n{text}\n*/"


def wrap(part, text):
    name = part["file"]
    if part["wrap"] == "deferred":
        return f"  // ---- {name} (started by cake.js)\n  C.{part['as']} = function () {{\n{text}\n  }}"
    lines = [f"  // ---- {name}", SCOPED_OPEN]
    if part["wrap"] == "umd":
        lines.append(HIDE_LOADERS)
    elif part["wrap"] != "scoped":
        raise ValueError(f"{name}: unknown wrap {part['wrap']!r}")
    lines.append(text)
    lines.extend(f"  C.{key} = {value}" for key, value in part.get("expose", {}).items())
    lines.append(SCOPED_CLOSE)
    return "\n".join(lines)


def script_settings(config):
    """CFG: cakejs.json's "script" object, plus each data file listed under "build" -> "data" (one key of it)."""
    settings = dict(config["script"])
    for name, source in config["build"].get("data", {}).items():
        settings[name] = load_config(os.path.join(PACKAGE_DIR, source["file"]))[source["key"]]
    return settings


def build(config=None):
    """The complete text of cake.js for this configuration."""
    config = config or load_config()
    settings = config["build"]
    parts = [(part, read_part(part)) for part in settings["parts"]]
    cfg = json.dumps(script_settings(config), separators=(",", ":"), ensure_ascii=False)
    build_id = hashlib.sha256("\n".join([cfg] + [text for _, text in parts]).encode()).hexdigest()
    build_id = build_id[: settings["build_id_chars"]]
    vendored = [part for part, _ in parts if "licence" in part]
    marker = settings["runtime_marker"]
    lines = [
        f"/*! AgentCake page script (cake.js), upload format v{config['script']['format_version']}, build {build_id}."
        f" Made by tools/build_js.py from agentcake/static/src/ and agentcake/data/cakejs.json; do not edit."
        f" Bundles {', '.join(p['name'] for p in vendored)}, whose licences follow. */",
        *(licence_comment(part) for part in vendored),
        ";(function (handed) {",
        "  'use strict'",
        "  if (window.cake && window.cake.version) return // cake.js is already running on this page",
        OWN_NAMES,
        "  var STARTED = performance.now() // cake.js reports how long its own first task took",
        TAG,
        f"  var CFG = {cfg}",
        f"  var RUNTIME = /*{marker}*/{{}}/*{marker}*/",
        f"  var BUILD = {json.dumps(build_id)}",
        "  var C = {}",
        "  var SCOPE = {}",
        *(wrap(part, text) for part, text in parts),
        "})(document)",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build agentcake/static/cake.js from agentcake/static/src/.")
    parser.add_argument("--check", action="store_true", help="only check that the committed cake.js is current")
    args = parser.parse_args(argv)
    config = load_config()
    out = os.path.join(PACKAGE_DIR, config["build"]["out"])
    script = build(config)
    if args.check:
        current = read(out) if os.path.isfile(out) else None
        print("cake.js is current" if current == script else f"{out} is stale: run python3 -I tools/build_js.py")
        return 0 if current == script else 1
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(script)
    print(f"wrote {out} ({len(script.encode())} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
