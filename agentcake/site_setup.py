"""Setting AgentCake up, printed for a coding agent to follow: `setup --print`, `setup --print --site`,
`snippet`, `sentence`.

setup_print_local() prints what to tell the user after install (the self-check, the local page, registering, and
connecting their website from that page: there is no demo shop).
setup_print_site(folder) reads the website's code (site_code.py) and prints the exact edits for its framework
(data/frameworks.json): the cake.js line and the files it goes in; the server half's middleware from this
installation's edge folder (the file that makes the app, the files to copy, where its secret comes from; the Node
middleware is copied into the site's code and installed from that relative path, never from this computer's edge
folder, so the site builds on its host and on any other computer; its secret is the one of the AgentCake that gets the
visits, which checks the tokens: on a computer that names a server, the server's); how to check
it all with doctor; what is left for the user. The page script's address is where visitors' browsers reach
AgentCake: with public_url (the subdomain route, SERVER.md) that address and path_prefix, such as
https://cake.example.com/cake/cake.js, whether this is the server or a computer that names it; else, on the same-site
path (path_prefix, which a computer that names the server copies from it too), path_prefix on the site's own domain
(/cake/cake.js); else the local page on this computer. On the subdomain route the user is told which DNS record to
add where they manage the domain: with their approval the coding agent adds it there and checks it, the user signing
in; a subdomain under a domain of data/ip_names.json, whose DNS service answers a name with the address it holds
(SERVER.md, "Sites without their own domain"), needs no record, and the user is pointed to that service's risks
instead. The words are in data/copy.en.json.
Named site_setup, not setup, so it is never mistaken for a packaging setup.py.
"""
import os
import re
import sys
from urllib.parse import urlsplit

from agentcake import __version__, paths, site_origin
from agentcake.config import base_url, ensure_cfg
from agentcake.datafiles import load
from agentcake.site_code import SiteCode
from agentcake.wording import raw, text

SCRIPT_PATH = "/cake.js"  # protocol: the page script's route (routes.py)
LEGACY_SCRIPT_PATH = "/c.js"  # protocol: 0.3.x pages load c.js; routes.py serves the page script as both
COLLECT_PATH = "/collect"  # protocol: collect's route (routes.py)
EDGE_DIR_ENV = "CAKE_EDGE_DIR"  # another edge folder than the installation's own (like $CAKE_WEB_DIR for web/)
SNIPPET = '<script src="{src}" data-site="{site_key}" defer></script>'
NEXT_SCRIPT_TAG = '<Script src="{src}" data-site="{site_key}" strategy="afterInteractive" />'


def server_mode(c):
    """This AgentCake has a public listener (public_listen): it is the server."""
    return bool(c.get("public_listen"))


def same_site_path(c):
    """Visitors' browsers reach AgentCake at path_prefix on the site's own domain (SERVER.md's path option): without
    public_url, where path_prefix is set, on the server and on a computer that names it alike, or on the server (whose
    public listener answers at the site's root when path_prefix is empty). A computer does not copy public_listen: it
    would listen on the server's public address at its next start."""
    return not c.get("public_url") and bool(c.get("path_prefix") or server_mode(c))


def names_a_server(c):
    """This computer sends its site's visits to a server that it names (public_url on the subdomain route, path_prefix
    on the same-site path) and is not: that server gets them and checks the site's tokens with its own secret."""
    return not server_mode(c) and bool(c.get("public_url") or c.get("path_prefix"))


def cake_root(c):
    """Where visitors' browsers reach AgentCake: public_url and path_prefix (the subdomain route); else, on the
    same-site path, path_prefix on the site's own domain (a path, so one line serves every page of the site wherever
    it is deployed); else the local page on this computer."""
    if c.get("public_url"):
        return c["public_url"] + (c.get("path_prefix") or "")
    return (c.get("path_prefix") or "") if same_site_path(c) else base_url(c)


def script_src(c):
    return cake_root(c) + SCRIPT_PATH


def snippet(c=None):
    c = c or ensure_cfg()
    return SNIPPET.format(src=script_src(c), site_key=c["site_key"])


def next_tag(c):
    return NEXT_SCRIPT_TAG.format(src=script_src(c), site_key=c["site_key"])


def plugin_address(c):
    """The WordPress plugin's "AgentCake address", to which it adds /cake.js: a full URL, so on the same-site path the
    site's domain as browsers send it (or what to fill in, while site_domain is not set)."""
    if not same_site_path(c):
        return cake_root(c)
    prefix = c.get("path_prefix") or ""
    if not c.get("site_domain"):
        return text("setup_site_address_unknown", prefix=prefix)
    domain = site_origin.as_sent(c["site_domain"])
    return load("data/frameworks.json")["public_address"].format(domain=domain, prefix=prefix)


def edge_dir():
    """This installation's edge folder (the sites' middleware: node, python, php, wordpress), the way
    paths.web_folder() finds the local pages: $CAKE_EDGE_DIR when it is set; else the folder a release carries inside
    the package (the wheel, the .pyz and the unpacked package all have agentcake/edge); else the one beside the
    package, as a checkout has it. None when there is none. The folder's name is data/site_files.json's edge_folder."""
    if os.environ.get(EDGE_DIR_ENV):
        return os.path.abspath(os.path.expanduser(os.environ[EDGE_DIR_ENV]))
    name = load("data/site_files.json")["edge_folder"]
    for folder in (os.path.join(paths.PACKAGE_DIR, name), os.path.join(os.path.dirname(paths.PACKAGE_DIR), name)):
        if os.path.isdir(folder):
            return folder
    return None


def sentence_b(c=None):
    """Optional step: the sentence for a coding agent that connects the user's own website, in English, as the local
    page shows it (`agentcake sentence`)."""
    return text("site_sentence", launcher=paths.launcher())


def setup_print_local():
    c = ensure_cfg()
    print(text("setup_local", version=__version__, home=paths.home(), base=base_url(c), launcher=paths.launcher()))


def setup_print_site(d):
    c, code, launcher = ensure_cfg(), SiteCode(d), paths.launcher()
    framework = code.framework if code.spec else framework_to_name()  # what each config set framework is given
    parts = [text("setup_site", version=__version__, home=paths.home(), base=base_url(c), site_key=c["site_key"],
                  script=script_src(c), collect=cake_root(c) + COLLECT_PATH, framework=code.framework, folder=d)]
    route = route_line(c)
    if route:
        parts.append(route)
    parts.append(text("setup_site_settings", launcher=launcher, folder=paths.quoted(d), framework=framework,
                      domain=c.get("site_domain") or raw("setup_site_domain_unknown")))
    parts.append(script_step(c, code))
    parts += half_step(c, code, launcher)
    parts.append(text("setup_site_check_server" if names_a_server(c) else "setup_site_check", launcher=launcher,
                      framework=framework))
    parts.append(tell_step(c, code, framework))
    print("\n".join(parts))


def framework_to_name():
    """What config set framework is given where setup cannot tell the site's framework: the names doctor knows, never
    "unknown", which would undo a framework saved by hand, on this computer or on the server."""
    names = dict.fromkeys(spec["name"] for spec in load("data/frameworks.json")["frameworks"])
    return text("setup_site_framework_unknown", names=", ".join(names))


def route_line(c):
    """setup --print --site's line on how browsers reach AgentCake: on the server, with its public listener (under
    path_prefix, or at the site's root without one); on a computer that names a server on the same-site path, the path
    alone (it has no listener of its own); else None (a computer of the subdomain route, or this computer alone)."""
    prefix = c.get("path_prefix") or ""
    if server_mode(c):
        entry = "setup_site_server_mode" if c.get("public_url") else "setup_site_server_mode_path"
        return text(entry, listen=c["public_listen"], path=prefix or "/", prefix=prefix, address=cake_root(c))
    return text("setup_site_same_site_path", prefix=prefix) if same_site_path(c) else None


def script_step(c, code):
    """Step 2: where the cake.js line goes, for the framework."""
    kind = code.spec["script"] if code.spec else None
    if kind == "static":
        return text("setup_site_static", count=len(code.pages()), snippet=snippet(c))
    if kind == "next":  # App Router: inside the root layout's <body>; Pages Router: beside the page in _app
        return text(code.spec["script_copy"], file=code.layout_file(), tag=next_tag(c))
    if kind == "head":
        heads = code.head_files()
        if not heads:
            return text("setup_site_head_none", snippet=snippet(c))
        return text("setup_site_head", count=len(heads), files=", ".join(heads), snippet=snippet(c))
    if kind == "plugin":
        if not edge_dir():
            return text("setup_site_plugin_no_edge")
        plugin = os.path.join(edge_dir(), *code.middleware()["plugin"].split("/"))
        if code.middleware().get("installed_elsewhere"):  # a theme's or a plugin's own folder: uploaded to the site
            return text("setup_site_plugin_elsewhere", address=plugin_address(c), site_key=c["site_key"],
                        **plugin_zip(plugin))
        return text("setup_site_plugin", plugin=plugin, address=plugin_address(c), site_key=c["site_key"])
    return text("setup_site_unknown", snippet=snippet(c))


def plugin_zip(plugin):
    """The words of the command that zips the plugin's folder (plugin) into the home folder, with the folder at the top
    of the zip, as WordPress takes it: zip, run in the folder above it; on Windows, which has no zip, this Python's
    zipfile module (Windows PowerShell 5.1's Compress-Archive writes \\ between folders, which WordPress on Linux takes
    for part of a file name)."""
    zip_name = os.path.basename(plugin)
    return {"folder": paths.quoted(os.path.dirname(plugin)), "zip_name": zip_name,
            "python": paths.command_line([sys.executable]), "plugin": paths.quoted(plugin),
            "zip": paths.quoted(os.path.join(os.path.expanduser("~"), zip_name + ".zip"))}


def half_step(c, code, launcher):
    """Step 3: the server half's middleware, mounted where the framework's README says, and its secret: the server's,
    run there, on a computer that names one (names_a_server), else this AgentCake's. Step 4 there says that doctor
    leaves the token to that server, and that the site's visits go to it (setup_site_check_server)."""
    middleware = code.middleware()
    if not middleware:
        return [text("setup_site_half_none" if code.spec else "setup_site_half_unknown")]
    edge = edge_dir()
    if not edge:
        return [text("setup_site_half"), text("setup_site_no_edge")]
    frameworks, file = load("data/frameworks.json"), mounting_file(code)
    source = os.path.join(edge, middleware["edge"])  # the middleware's folder in the edge folder
    first = os.path.join(source, middleware["files"][0]) if "files" in middleware else None  # Python's, PHP's
    mount = text(middleware["copy"], source=source, source_file=first, file=file or raw("setup_site_app_unknown"),
                 beside=manage_py_folder(code), folder=middleware.get("folder"),
                 suffix=os.path.splitext(file or "")[1], mounting=mounting_code(code, middleware, file))
    entry = (middleware.get("secret_copy_server", "setup_site_secret_server") if names_a_server(c)
             else middleware.get("secret_copy", "setup_site_secret"))
    secret = text(entry, launcher=launcher, env=frameworks["secret_env"],
                  readme=os.path.join(edge, *middleware["readme"].split("/")))
    return [text("setup_site_half"), mount, secret]


def mounting_file(code):
    """The file the mounting goes in: the one that has it already, else the one that makes the app; for Next.js, which
    has none yet, a new middleware file beside the app (or pages) folder, the way the edge folder's README says, in the
    site's language (middleware.ts where it has a tsconfig.json, else middleware.js). None when there is no such file."""
    existing = (code.middleware_files() or [None])[0] or code.app_file()
    if existing or code.spec["script"] != "next":
        return existing
    beside_app_folder = os.path.dirname(os.path.dirname(code.layout_file()))
    typed = code.language(None) == "ts"
    typescript = tuple(load("data/frameworks.json")["languages"]["typescript_suffixes"])
    return os.path.join(beside_app_folder, next(name for name in code.spec["app"]["files"]
                                                if name.endswith(typescript) == typed))


def mounting_code(code, middleware, file):
    """The Node middleware's mounting in the language of the file it goes in (SiteCode.language): TypeScript, import
    or require(), so that it is valid pasted there as it is. '' for a middleware that has one way (Python, PHP)."""
    entries = middleware.get("mounting")
    return text(entries[code.language(file)]) if entries else ""


def manage_py_folder(code):
    """Django: the folder that has manage.py (on sys.path when the site runs), where the copied middleware is imported
    from; the site's folder itself when there is none."""
    manage = next((path for path in code.files if os.path.basename(path) == "manage.py"), None)
    return (os.path.dirname(manage) if manage else "") or os.curdir


def holds_its_address(host):
    """Whether host is under a domain of data/ip_names.json and holds an IPv4 address right before it, in the form its
    DNS service answers with that address (cake.203-0-113-10.<domain>, data/ip_names.json address): such a subdomain
    needs no DNS record of the user's. A name under such a domain without an address leads nowhere: it is any other
    name, which gets the DNS record."""
    names = load("data/ip_names.json")
    domain = next((domain for domain in names["domains"] if host.endswith("." + domain)), None)
    return domain is not None and re.search(names["address"], host[:-len(domain) - 1]) is not None


def tell_step(c, code, framework):
    """Step 5: what is left, which the coding agent does as its approved plan says, the user signing in: where
    visitors' browsers reach AgentCake (its subdomain, with the DNS record at the user's DNS provider, or none for a name
    that holds the server's address; a path of the site's own domain; this computer), with the secret on a server's
    routes (and the framework's word on it: a WordPress site takes wp-config.php's first) and the check of the live site
    on the server, its doctor told the framework (framework: the name, or what stands for it); their privacy notice;
    and, only if they ask for it, counting a signed-in visitor once (window.cake.identify() and reset())."""
    secret_tell = (code.middleware() or {}).get("secret_tell")
    secret_tell = "\n" + text(secret_tell) if secret_tell else ""  # right after the line that sets the secret
    if c.get("public_url"):
        host = urlsplit(c["public_url"]).hostname
        record = "setup_site_tell_server_ip_name" if holds_its_address(host) else "setup_site_tell_server_record"
        where = "\n".join(text(key, public_url=c["public_url"], address=cake_root(c), host=host, secret_tell=secret_tell,
                               framework=framework)
                          for key in ("setup_site_tell_server", record, "setup_site_tell_server_check"))
    elif same_site_path(c):
        # exactly the paths the load balancer sends AgentCake, as SERVER.md's path rules (at the root without a path),
        # and c.js only where the pages load it
        where = "\n".join([text("setup_site_tell_server_path", prefix=c.get("path_prefix") or "", script=script_src(c),
                                 collect=cake_root(c) + COLLECT_PATH, legacy=cake_root(c) + LEGACY_SCRIPT_PATH,
                                 secret_tell=secret_tell),
                            text("setup_site_tell_server_check", framework=framework)])
    else:
        where = text("setup_site_tell_local")
    return "\n".join([text("setup_site_tell"), where, text("setup_site_tell_privacy"), text("setup_site_tell_identify")])
