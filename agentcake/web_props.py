"""What the web analytics tables group a session by: one session_web row per session.

PostHog's web analytics groups sessions by their entry properties and the browser they ran in; these are the same,
from what cake.js records (static/src/source.js, visitor.js) and what the collector already keeps:
    visitor            the visitor id of the session's uploads (the header's vid)
    person             the identify hash of the session's uploads (the header's idh), once the site called
                       window.cake.identify(): who the visitor is across browsers and devices, as a hash only; the
                       first one a session sent stays, as for the visitor id (api/web.py counts visitors by it)
    entry source       from the session's first page record or session record (cake.js's): the referring domain ('' for
                       none), the campaign parameters, the ad-click parameters that were there (names only), and the
                       channel PostHog's default rules give them (web_channel.py); entry_t: when that record was made.
                       Each campaign value as cake.js sends it since 0.6.9 (campaign.py), as a page that still runs an
                       earlier cake.js sends it as it was. Of what is copied of a record (the referring domain, the
                       campaign values, the language), half of a character beyond U+FFFF, as where cake.js cut a value,
                       is U+FFFD, as a browser shows it (upload.well_formed: SQLite keeps no lone surrogate)
    browser, os, device_type   web_device.describe() of the User-Agent, with the environment record once it arrives;
                               a session cake.js began on an open page takes those of the page's session before it
    country, subdivision, city the city database's for the visitor's address, on a server with trust_lb (netfacts.py,
                               geoip.py); none on this computer
    language, tz_offset        the page record's (or the environment record's) navigator.language and time zone offset

    page views and active time  web_time.py
    keep(con, batch, visit)    collect: what one accepted batch says, in the caller's transaction (store.LOCK held)
    fill(con, session_ids)     the rows of sessions recorded before cake.js sent these fields (or whose first page
                               record was never read), from what was kept of them: the User-Agent, the network facts,
                               the page, environment and visibility records, the batches, the landing address, the
                               time span of every record kept. The
                               referrer of such a page record was sent whole; only its domain is taken. A session
                               without a page record gets the campaign parameters of its own address. A visitor id
                               cannot be made up afterwards: those sessions have none. Each session is filled on its
                               own: one that cannot be (its records cannot be read, as in a copy of the database
                               without its chunk files or with a chunk that fails its checks) is left as it was, what
                               was written of it undone, with one line in the log, and the next call tries it again;
                               the others are filled. A value of another shape than cake.js sends (an upload holds
                               whatever was sent) is taken as not sent, as keep() takes it.
    cleaned(con, session_id, changed)   the cleaning of stored data (replay_cleanup.py) changed these environment
                               records of the session, [(text, as kept)]: what the tables copied of them becomes what
                               they copy of them now, as of a page with this version's cake.js: a page or path record's
                               page view moves to the path it holds now (web_time.cleaned), and the campaign values that
                               a page or session record gave the entry source become those it gives now, with their
                               channel. A copy that isn't that record's (another's, or made since) stays as it is, and
                               so does all of it the second time
    addresses_cleaned(con, table, changed)   url_cleanup.py changed these addresses of table (sessions or batches), its
                               rows [(address as kept, session id, ..., address as it was)]: alike, the page views of
                               an address's path (web_time.address_cleaned), and the campaign values that a session's
                               landing address gave the entry source of a session recorded before cake.js sent one:
                               each read from the address as it was and masked on its own, as this version's cake.js
                               sends it, so that they are the same as those of the page record that the cleaning masks,
                               whichever it reads first
"""
import json
import sys
from collections import namedtuple
from urllib.parse import parse_qs

from agentcake import addresses, campaign, replay_rules, streams, web_channel, web_device, web_time
from agentcake.datafiles import load, sizes
from agentcake.detect.shapes import list_of, object_of
from agentcake.upload import MAX_SAFE_INTEGER, well_formed
from agentcake.wording import error_line, text

SCRIPT = load("data/cakejs.json")["script"]
SOURCE = SCRIPT["source"]
SIGNALS, RAW = "env", "raw"  # the streams cake.js's signal and raw input records are kept in (upload.RECORD_FIELDS)
VISIBILITY_MARK = web_time.MARKS[web_time.VISIBILITY]
PAGE, SESSION, ENVIRONMENT = "page", SCRIPT["session"]["record"], "env"  # protocol: cake.js's record kinds
MARKS = {kind: f'"ty":"{kind}"' for kind in (PAGE, SESSION, ENVIRONMENT)}  # as a record's compact JSON text says it
AD_SOURCE = "gad_source"  # protocol: the campaign parameter PostHog's channel rules read besides the UTM ones
GCLID, FBCLID = "gclid", "fbclid"  # protocol: the click ids PostHog's channel rules read
CLICK_SEPARATOR = " "
GEO = ("country", "subdivision", "city")  # the place kept with the session (netfacts.net_facts)
Entry = namedtuple("Entry", "t referring_domain utm_source utm_medium utm_campaign utm_content utm_term gad_source "
                            "click_ids has_gclid has_fbclid language tz_offset")
COPIED = (MARKS[PAGE], MARKS[SESSION], web_time.MARKS[web_time.PATH])  # the records the tables copy values of
LANDING = "sessions"  # the table of url_cleanup.py whose address is a session's landing address


def keep(con, batch, visit):
    """Write what one batch says of its session (see the module docstring)."""
    session = batch.session
    con.execute("INSERT OR IGNORE INTO session_web(session_id, tab_id) VALUES(?,?)", (session, session))
    if batch.visitor:
        con.execute("UPDATE session_web SET visitor=COALESCE(visitor, ?) WHERE session_id=?", (batch.visitor, session))
    if batch.person:
        con.execute("UPDATE session_web SET person=COALESCE(person, ?) WHERE session_id=?", (batch.person, session))
    if batch.user_agent:
        _device(con, session, batch.user_agent)
    if visit.net:
        _place(con, session, visit.net)
    for record in batch.records.get(SIGNALS, ()):
        if MARKS[PAGE] in record.text or MARKS[SESSION] in record.text:
            _entry(con, session, from_record(json.loads(record.text)))
            if MARKS[SESSION] in record.text:
                _device_of_page(con, session, batch.page_view)
        elif MARKS[ENVIRONMENT] in record.text:
            _environment(con, session, batch.user_agent, object_of(json.loads(record.text).get("env")))
    web_time.keep(con, batch)


def from_record(record, mask=campaign.as_sent):
    """The Entry of a page record or session record; None for a record of an older cake.js, which sent no source
    (its referrer, when it sent one, whole: fill() takes only the domain of it). mask: see _make_entry."""
    if not isinstance(record.get("utm"), dict) or "rd" not in record:
        return None
    clicks = [name for name in SOURCE["click_ids"] if name in list_of(record.get("ck"))]
    domain = record.get("rd")
    return _make_entry(record.get("t"), domain if isinstance(domain, str) else "", record["utm"], clicks,
                       record.get("lang"), record.get("tzo"), mask)


def _make_entry(t, referring_domain, utm, clicks, language, tz_offset, mask=campaign.as_sent):
    """An Entry, each campaign value cut and then masked as cake.js sends it since 0.6.9; mask=str: as an AgentCake
    before 0.6.9 copied it (see the module docstring)."""
    cap = SOURCE["max_chars"]
    values = {name: (utm.get(name) or None) for name in SOURCE["campaign"]}
    values = {name: well_formed(mask(value[:cap])) if isinstance(value, str) else None
              for name, value in values.items()}
    return Entry(t=t, referring_domain=well_formed(referring_domain[:cap]), utm_source=values["utm_source"],
                 utm_medium=values["utm_medium"], utm_campaign=values["utm_campaign"],
                 utm_content=values["utm_content"], utm_term=values["utm_term"], gad_source=values[AD_SOURCE],
                 click_ids=CLICK_SEPARATOR.join(clicks) or None, has_gclid=GCLID in clicks, has_fbclid=FBCLID in clicks,
                 language=language if isinstance(language, str) else None, tz_offset=_offset(tz_offset))


def _entry(con, session, entry):
    """The entry source, when this record is earlier than the one it came from so far; the language and offset
    whenever they are not known yet."""
    if entry is None or not isinstance(entry.t, (int, float)):
        return
    con.execute("UPDATE session_web SET entry_t=?, referring_domain=?, utm_source=?, utm_medium=?, utm_campaign=?, "
                "utm_content=?, utm_term=?, gad_source=?, click_ids=?, channel=? WHERE session_id=? AND "
                "(entry_t IS NULL OR entry_t > ?)",
                (entry.t, entry.referring_domain, entry.utm_source, entry.utm_medium, entry.utm_campaign,
                 entry.utm_content, entry.utm_term, entry.gad_source, entry.click_ids, web_channel.channel(entry),
                 session, entry.t))
    _language(con, session, entry.language, entry.tz_offset)


def _device(con, session, user_agent):
    """The browser, system and device type the User-Agent names, where none is known yet."""
    con.execute("UPDATE session_web SET browser=COALESCE(browser, ?), os=COALESCE(os, ?), "
                "device_type=COALESCE(device_type, ?) WHERE session_id=?", (*web_device.describe(user_agent), session))


def _place(con, session, facts):
    """The session's country, region and city (netfacts.net_facts: the city database's), where none is known yet."""
    con.execute("UPDATE session_web SET country=COALESCE(country, ?), subdivision=COALESCE(subdivision, ?), "
                "city=COALESCE(city, ?) WHERE session_id=?", (*(facts.get(key) for key in GEO), session))


def _device_of_page(con, session, page_view):
    """A session cake.js began on an open page (its session record: after 30 minutes without activity, 24 hours or
    reset()) takes the device of the page's latest earlier session: the environment record, which can tell what the
    User-Agent does not (a tablet by its screen), is made once, when the page opens."""
    found = con.execute("SELECT w.browser, w.os, w.device_type FROM batches b JOIN session_web w ON w.session_id = "
                        "b.session_id WHERE b.pv=? AND b.session_id != ? AND w.device_type IS NOT NULL "
                        "ORDER BY b.recv_ms DESC LIMIT 1", (page_view, session)).fetchone()
    if found:
        con.execute("UPDATE session_web SET browser=?, os=?, device_type=? WHERE session_id=?", (*found, session))


def _language(con, session, language, tz_offset):
    con.execute("UPDATE session_web SET language=COALESCE(language, ?), tz_offset=COALESCE(tz_offset, ?) "
                "WHERE session_id=?", (language if language is None else well_formed(language), tz_offset, session))


def _environment(con, session, user_agent, env):
    """The environment record: the device type with the screen and client hints, and the language and offset."""
    agent = user_agent or env.get("userAgent")
    if isinstance(agent, str) and agent:
        device = web_device.describe(agent, env)
        con.execute("UPDATE session_web SET browser=?, os=?, device_type=? WHERE session_id=?", (*device, session))
    _language(con, session, env.get("language") if isinstance(env.get("language"), str) else None,
              _offset(env.get("tzOffset")))


def _offset(value):
    """A time zone offset as cake.js sends one (whole minutes, Date.getTimezoneOffset()), else None: another value,
    or a whole number no JavaScript number holds exactly, which the database could not store either."""
    return value if type(value) is int and abs(value) <= MAX_SAFE_INTEGER else None


def fill(con, session_ids):
    """Fill in the rows of these sessions that no first page record of cake.js's has filled (see the docstring), each
    in a savepoint of its own: one that fails is rolled back to it, logged in one line and left for the next call."""
    for session_id in session_ids:
        con.execute("SAVEPOINT web_fill")
        try:
            _fill_one(con, session_id)
        except Exception as error:  # a session that cannot be described must not stop the others or the request
            con.execute("ROLLBACK TO web_fill")
            print(text("web_fill_skipped", session=session_id, error=error_line(error)),
                  file=sys.stderr, flush=True)
        con.execute("RELEASE web_fill")


def _fill_one(con, session_id):
    row = con.execute("SELECT s.ua, s.url, s.net, s.start_ms, w.entry_t FROM sessions s LEFT JOIN session_web w "
                      "ON w.session_id = s.id WHERE s.id=?", (session_id,)).fetchone()
    if row is None:
        return
    user_agent, url, net, start_ms, described = row
    if described is not None:
        return
    con.execute("INSERT OR IGNORE INTO session_web(session_id, tab_id) VALUES(?,?)", (session_id, session_id))
    records = _stored_records(con, session_id)
    first = next((r for stream, r, _ in records if stream == SIGNALS and r.get("ty") in (PAGE, SESSION)), None)
    env = next((object_of(r.get("env")) for stream, r, _ in records
                if stream == SIGNALS and r.get("ty") == ENVIRONMENT), None)
    rows = web_time.batch_rows(con, session_id)
    web_time.fill(con, session_id, records, rows, url)
    if env:
        _environment(con, session_id, user_agent, env)
    elif user_agent:
        _device(con, session_id, user_agent)
    _place(con, session_id, json.loads(net) if net else {})
    _entry(con, session_id, from_record(first or {}) or _old_entry(first, url, start_ms))


def _stored_records(con, session_id):
    """[(stream, record, page view)] of the session as kept, oldest first: every signal record, and the raw input
    records that say whether the page was shown (no other raw record is parsed)."""
    found = []
    for _, stream, text, page in streams.read_events(con, session_id, [SIGNALS, RAW], with_page=True):
        record = streams.stored_record(text) if stream == SIGNALS or VISIBILITY_MARK in text else None
        if isinstance(record, dict):  # one this Python cannot read (streams.stored_record) is left out
            found.append((stream, record, page))
    return found


def _old_entry(record, url, start_ms, mask=campaign.as_sent):
    """The Entry of a session recorded before cake.js sent its source: the domain of the referrer its page record
    sent whole, and the campaign parameters and click ids of its landing address (none when the address cannot be
    read); made at its page record's time, or at the session's start without one. mask: see _make_entry."""
    record = record or {}
    query = _query(url)
    utm = {name: values[0] for name, values in query.items() if name in SOURCE["campaign"] and values}
    clicks = [name for name in SOURCE["click_ids"] if name in query]
    t = record.get("t") if isinstance(record.get("t"), (int, float)) else start_ms
    return _make_entry(t, _domain(record.get("ref")), utm, clicks, None, None, mask)


def cleaned(con, session_id, changed):
    """What the tables copied of the environment records that the cleaning of stored data changed, as they copy them
    now (see the module docstring)."""
    records = [pair for pair in ((streams.stored_record(text), streams.stored_record(kept)) for text, kept in changed
                                 if any(mark in text for mark in COPIED))
               if all(isinstance(record, dict) for record in pair)]
    for record, now in records:
        if record.get("ty") in (PAGE, SESSION):
            made = (from_record(record, str), from_record(record))  # as a version before 0.6.9 copied it, or this one
            _campaign(con, session_id, made, from_record(now), ("t", "referring_domain", "click_ids"))
    web_time.cleaned(con, session_id, records)


def addresses_cleaned(con, table, changed):
    """What the tables copied of the addresses that url_cleanup.py changed, as they copy them now (see the module
    docstring)."""
    for row in changed:
        kept, session_id, url = row[0], row[1], row[-1]
        web_time.address_cleaned(con, session_id, url, kept)
        if table == LANDING:
            made = (_old_entry(None, url, 0, str), _old_entry(None, url, 0))
            _campaign(con, session_id, made, _old_entry(None, url, 0, _sent_of(url)), ("click_ids",))


def _sent_of(url):
    """The mask that gives a campaign value of an address as this version's cake.js sends it: without the secrets in it
    (campaign.py), then without a name and a password in front of the address's host, as C.push takes them out of each
    record. Not one read from the address as kept: its query string is masked whole (url_cleanup.py), where a secret
    counts its characters as they were percent-encoded and runs on past an encoded & or #."""
    found = replay_rules.SITE.match(url)
    if not found:
        return campaign.as_sent
    return lambda value: replay_rules.without_sign_in(campaign.as_sent(value), found[1])[0]


def _campaign(con, session_id, made, now, same):
    """Give the session's entry source the campaign values of now, and the channel they give, where it is one of the
    entries made in them and in its fields named in same: where they came from."""
    names = SOURCE["campaign"]
    row = con.execute("SELECT entry_t, referring_domain, utm_source, utm_medium, utm_campaign, utm_content, utm_term, "
                      "gad_source, click_ids, language, tz_offset FROM session_web WHERE session_id=?",
                      (session_id,)).fetchone()
    stored = _entry_of(row) if row and row[0] is not None and now is not None else None
    if stored is None or not any(entry and all(getattr(stored, name) == getattr(entry, name)
                                               for name in (*names, *same)) for entry in made):
        return
    kept = stored._replace(**{name: getattr(now, name) for name in names})
    if kept != stored:
        con.execute("UPDATE session_web SET utm_source=?, utm_medium=?, utm_campaign=?, utm_content=?, utm_term=?, "
                    "gad_source=?, channel=? WHERE session_id=?",
                    (kept.utm_source, kept.utm_medium, kept.utm_campaign, kept.utm_content, kept.utm_term,
                     kept.gad_source, web_channel.channel(kept), session_id))


def _entry_of(row):
    """The Entry that a session_web row's columns of the entry source hold, in _campaign's order."""
    t, domain, source, medium, name, content, term, ad_source, clicks, language, offset = row
    found = (clicks or "").split(CLICK_SEPARATOR)
    return Entry(t=t, referring_domain=domain, utm_source=source, utm_medium=medium, utm_campaign=name,
                 utm_content=content, utm_term=term, gad_source=ad_source, click_ids=clicks, has_gclid=GCLID in found,
                 has_fbclid=FBCLID in found, language=language, tz_offset=offset)


def _query(address):
    """The query parameters of an address, {} for none or for an address urllib cannot read (an upload's u is any text:
    left unread, such a session would stop every request that describes sessions, as /api/web does)."""
    parts = addresses.split(address)
    return parse_qs(parts.query) if parts else {}


def _domain(address):
    """The host (and port) of an address, lower case, as the browser's URL.host gives it; '' for none or for one
    that cannot be read. An address is read as far as a batch keeps its page's (a referrer may be any text: on Windows
    Python takes seconds to split off a long host beyond ASCII)."""
    parts = addresses.split(address[:sizes()["max_chars"]["url"]]) if isinstance(address, str) else None
    return parts.netloc.rpartition("@")[-1].lower() if parts else ""
