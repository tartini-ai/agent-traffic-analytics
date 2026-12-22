"""What an AgentCake before 0.6.9 recorded in replays though PRIVACY.md says it never does, masked in the stored events.

Up to 0.6.8 cake.js left it to rrweb what to mask, and rrweb goes by rules narrower than PRIVACY.md's. Since 0.6.9
cake.js goes through each event before it is sent (static/src/privacy.js). Masker does the same to the events stored
before, as far as they tell. It finds where each text and attribute stands; replay_rules.py has the rules for it, by the
same lists (data/privacy.json):

- what a field held, where rrweb kept it: a hidden field's value, that of a checkbox or a radio button, the name of a
  chosen file, and a custom element's `value` become `*` of the same length. A value rrweb would have masked is there
  only when the field was empty, so it is what the field held before: the field becomes empty. An option no longer says
  that it was chosen;
- in what the visitor edits, each character that is no space becomes `*`, and of the attributes only those are left
  that say how an element looks;
- what stands in a private element (rrweb left an empty box for it, and later recorded what its component's shadow root
  or its frame showed): no text and no attribute is left, but that it asks for a slot, not which one. So is what a
  component was given to show in a slot that the replay doesn't have, when the component has a private part;
- what no page shows is gone: the source of a page in the tag that shows it (a frame's `srcdoc`), what stands in a
  comment, a script or a noscript element, the content of a meta element, and what attributes hold for the page's
  scripts: data as JSON, HTML, code, and a file in an address (`data:`) that the element doesn't show;
- a secret in the page's address (a Meta event's) or in that of a link, a form or a frame, the value of a parameter with
  the name of one (`token`, `signature`), becomes `*` of the same length (addresses.py). So does one in the address of
  a page of this session, or of a frame in one, wherever an event or a stylesheet tells it (own_address.py);
- the page's address in a Meta event ends before the `#`, and each address of its site, in a stylesheet too, is without
  the name and the password the page was opened with (https://name:password@example.com/): rrweb made every address on
  the page whole by the document's own.

So do the secrets of every address in the stack traces of the environment records (signals()), which name the scripts
of a page by their addresses, the page's own too, and the name and the password in each: each frame whole, as cake.js
masks a stack's lines since 0.6.9 (C.traced), but the line and the column after its address, and every other field. Of
the address of the page a visitor came from, which cake.js 0.4.0 and 0.4.1 kept whole, only its origin is left
(referrer.py), and each campaign value of a page or session record is without the secrets in it that cake.js
recognizes by the parameter's name (campaign.py).

Nothing else changes: the events, their number, order and times, the nodes and their ids stay, so a replay plays on, and
a verdict, which reads none of this, stays the same. Masking what is masked changes nothing.

Some of it the events don't tell, so it stays until the replay is deleted: what a page in a private frame recorded with
a cake.js of its own, what was typed in a document in design mode, the text that changed in an element made private
after the page had opened, and a secret in a frame's address where only the frame's styles tell that address.

    Masker(earlier, sheet, addresses).line(text, refs, page) -> (text, refs)    the events of one session, in the order
                                                                     of their times; places: how many values, texts,
                                                                     attributes and addresses it changed
    Masker(...).signals(text, page) -> text                          an environment record of the session, after its
                                                                     replay's events; changed: [(text, as kept)] of
                                                                     each it changed (web_props.cleaned)
"""
import json
import re

from agentcake import campaign, own_address, referrer, streams, styles, upload
from agentcake.addresses import SECRET, page_without_secrets, without_secrets
from agentcake.detect.rrweb_events import INCREMENTAL, INPUT, META
from agentcake.replay_rules import (AT, BOX, COMMENT, EDITED, FIELDS, MARK, PRIVATE, SITE, TO_LENGTH, TO_NOTHING,
                                    as_text, how_masked, mask_attributes, mask_text, nothing, replace, says_edited,
                                    stars, tag_of, unsigned, without_own, without_sign_in)

FULL_SNAPSHOT = 2  # protocol: rrweb EventType.FullSnapshot
MUTATION = 0  # protocol: rrweb IncrementalSource.Mutation
COMMENT_NODE = 5  # protocol: rrweb-snapshot NodeType.Comment
NO_VALUE = "on"  # protocol: the value HTML gives a checkbox or a radio button that has none
MAY_HOLD = re.compile(r'"type": ?[24]\b|"source": ?[05]\b')  # the events that may hold any of it
WHOLE = ("href", "src", "background", "data")  # protocol: attributes whose address rrweb makes whole by the document's
# protocol: the elements of HTML and SVG that name a place in a document with a #, not a part of a file of pictures
NAMING = frozenset(("a", "area", "lineargradient", "radialgradient", "pattern", "textpath", "mpath"))
TRACES = {"auto": ("errorStack",), "globals": ("hookHits", "stack")}  # protocol: the env records' stack traces
FRAMES = {"errorStack": "\n", "stack": " | "}  # protocol: between the frames: a browser's, as cake.js joins a hook's
LONE = re.compile("[\ud800-\udfff]")  # protocol: half of a pair in UTF-16 (of an emoji cut short), JSON escapes it


class Masker:
    """The events of one session, each page view's masked by what its document holds (see the module docstring)."""

    def __init__(self, earlier=None, sheet=None, addresses=()):
        """earlier(page): the stored events (JSON text) of that page view in the tab's session before this one, where
        the collector cut the session and the page went on without a new snapshot (session_split.py). sheet(hash, host,
        own): the hash of a stylesheet without what without_own takes out, or the same. addresses: the pages', as the
        session's uploads tell them, masked or not: no event tells of one that a page goes on to. Their hosts stand in
        for the page's where no Meta event tells it: the part of the visit before the collector cut it may be freed."""
        self.places, self._documents, self._earlier, self._sheet, self.changed = 0, {}, earlier, sheet, []
        addresses = [as_text(each) for each in addresses]
        self._own = {own_address.start(each) for each in addresses} - {None}
        self._hosts = tuple(sorted({found[1] for found in map(SITE.match, addresses) if found}))

    def line(self, text, refs, page):
        """(text, refs) of the next event (streams.py: its stylesheets taken out, refs say where) as it may be kept.
        An event this Python can't read stays as it is."""
        if MAY_HOLD.search(text):
            text, refs = self._masked(text, refs, page)
        hosts = self._hosts_of(page)
        return self._without_own(text, refs, hosts) if hosts or self._own else (text, refs)

    def signals(self, text, page):
        """The text of an environment record (cake.js's env stream) as it may be kept: its stack traces as cake.js keeps
        one, a page record's referrer as its origin and the campaign values as cake.js sends them, and then all of it
        as cake.js sends each record (C.push), without the sign-ins and the secrets of the page's address. One this
        Python can't read, and one with nothing to mask, stays as it is."""
        if '"ty"' not in text or not (referrer.MARK in text or "@" in text or AT.search(text) or SECRET.search(text)):
            return text  # a look at the text first: without a referrer, a name and a password or a secret, it keeps all
        record = streams.stored_record(text)
        if not isinstance(record, dict):
            return text
        where, hosts = TRACES.get(record.get("ty")), self._hosts_of(page)
        places = referrer.origin(record) + campaign.masked(record)

        def traced(stack):  # as cake.js keeps one (C.traced): first without the sign-ins to the page's site
            for host in hosts:
                stack = without_sign_in(stack, host)[0]
            return own_address.in_trace(stack, _frame, FRAMES[where[-1]])
        if where:
            holders = [record] if len(where) == 1 else [each for each in _items(record.get(where[0]))
                                                        if isinstance(each, dict)]
            places += sum(replace(holder, where[-1], traced) for holder in holders)
        kept, sent = _sent_without_own(upload.record_text(record) if places else text, hosts, self._own)
        self.places += places + sent
        if kept != text:
            self.changed.append((text, kept))  # what the web analytics tables copied of it changes with it
        return kept

    def _masked(self, text, refs, page):
        read, mark = styles.marked(text, refs) if refs else (text, None)
        event = streams.stored_record(read)
        if not isinstance(event, dict) or not isinstance(event.get("data"), dict):
            return text, refs
        places = self._document(page, event).mask(event)
        if not places:
            return text, refs
        self.places += places
        kept = upload.record_text(event)
        return styles.unmarked(kept, refs, mark) if refs else (kept, refs)

    def _hosts_of(self, page):
        document = self._documents.get(page)
        return (document.host[1],) if document and document.host else self._hosts

    def _without_own(self, text, refs, hosts):
        read, mark = styles.marked(text, refs) if refs else (text, None)
        kept, places = _sent_without_own(read, hosts, self._own)
        if places:
            text, refs = styles.unmarked(kept, refs, mark) if refs else (kept, refs)
            self.places += places
        if not refs or self._sheet is None:
            return text, refs
        own = frozenset(self._own)
        kept = [[position, self._sheet(digest, hosts, own)] for position, digest in refs]
        self.places += sum(new != old for new, old in zip(kept, refs))
        return text, kept

    def _document(self, page, event):
        if page not in self._documents:
            document = self._documents[page] = Document(self._own)
            if self._earlier is not None and event.get("type") == INCREMENTAL:
                for text in self._earlier(page):
                    before = streams.stored_record(text) if MAY_HOLD.search(text) else None
                    if isinstance(before, dict) and isinstance(before.get("data"), dict):
                        document.mask(before)
        return self._documents[page]


class Document:
    """The document of one page view, as far as its events have told it: where each node stands, and those that matter
    here. Nodes are named by rrweb's ids, which it gives once in a page view."""

    def __init__(self, own):
        self.own = own       # what the addresses with a secret begin with that the session's pages had (own_address.py)
        self.host = None     # the host in the page's address (a match of SITE)
        self.parent = {}     # node: the node it stands in (None: the document itself)
        self.private = set()  # the private elements: rrweb's empty boxes, and what carries the mark all the same
        self.edited = set()  # the elements that say they are edited
        self.values = {}     # a field or a custom element: how its value is masked (None: the words on a button)
        self.tags = {}       # the tag of an element with rules of its own, or COMMENT
        self.in_shadow = set()  # the nodes right under a shadow root (their parent is its component)
        self.slots = {}      # a <slot>: its name
        self.slot_of = {}    # an element: the slot it asks for
        self.veiled = {}     # a component with a private part: the names of the slots the replay has of it
        self.stale = False   # whether veiled is to be made again
        self.gone = set()    # the nodes that were taken out of the page: the replay shows nothing told in them later

    def mask(self, event):
        """Mask an rrweb event of this page view, in place; returns how many places changed."""
        kind, data = event.get("type"), event["data"]
        if kind == META:
            self.host = SITE.match(as_text(data.get("href")))
            self._note_own(as_text(data.get("href")))
            return replace(data, "href", lambda href: page_without_secrets(href.partition("#")[0]))
        if kind == FULL_SNAPSHOT:
            self._note(data.get("node"), None)
            self._veil()
            return self._mask_tree(data.get("node"), None, {})
        if kind != INCREMENTAL:
            return 0
        if data.get("source") == INPUT:
            how = self.values.get(_id(data.get("id")), TO_LENGTH)
            return replace(data, "text", stars) if how and data.get("text") != NO_VALUE else 0
        return self._mask_mutation(data) if data.get("source") == MUTATION else 0

    def _mask_mutation(self, data):
        """rrweb records a mutation once it is over, so all of it is noted first."""
        removes, adds, texts, changes = ([each for each in data.get(name) or () if isinstance(each, dict)]
                                         if isinstance(data.get(name), list) else []
                                         for name in ("removes", "adds", "texts", "attributes"))
        for each in removes:
            self._remove(_id(each.get("id")), _id(each.get("parentId")), bool(each.get("isShadow")))
        for add in adds:
            self._note(add.get("node"), _id(add.get("parentId")))
        for change in changes:
            self._note_change(_id(change.get("id")), change.get("attributes"))
        self._veil()
        known = {}
        places = sum(self._mask_tree(add.get("node"), _id(add.get("parentId")), known) for add in adds)
        for change in texts:
            node = _id(change.get("id"))
            tag = self.tags.get(node) or self.tags.get(self.parent.get(node))
            places += mask_text(change, "value", tag, self._areas(node, known))
        for change in changes:
            node = _id(change.get("id"))
            if isinstance(change.get("attributes"), dict):
                places += mask_attributes(change["attributes"], self.tags.get(node), self.values.get(node),
                                          self._areas(node, known), self._areas(self.parent.get(node), known), stars)
        return places

    # What the page holds

    def _note(self, node, parent):
        """Note a node rrweb recorded, and all it holds."""
        stack = [(node, parent)]
        while stack:
            node, parent = stack.pop()
            name = _id(node.get("id")) if isinstance(node, dict) else None
            if name is None:
                continue
            if name in self.parent:
                self._forget(name)
            self.gone.discard(name)
            self.parent[name] = parent
            if node.get("isShadow"):
                self.in_shadow.add(name)
                self.stale = True
            if isinstance(node.get("attributes"), dict):
                self._note_element(name, node.get("tagName"), node["attributes"])
            elif node.get("type") == COMMENT_NODE:
                self.tags[name] = COMMENT
            stack += [(child, name) for child in _items(node.get("childNodes"))]

    def _note_own(self, address):
        self.own |= {own_address.start(address)} - {None}

    def _note_whole(self, tag, attributes):
        """Where a page has only # or #name, rrweb tells the address of the document before it. Nothing else tells that
        of a frame."""
        for each in WHOLE:
            address, mark, place = as_text(attributes.get(each)).partition("#")
            if mark and (not place or tag in NAMING):
                self._note_own(address)

    def _note_element(self, name, tag, attributes):
        tag = as_text(tag)
        self._note_whole(tag.lower(), attributes)
        if BOX in attributes or MARK in attributes:  # marked and no box: a form that rrweb could not tell of
            self.private.add(name)
            self.stale = True
        if tag in FIELDS or "-" in tag:
            self.values[name] = how_masked(tag, attributes.get("type"))
        ruled = tag_of(tag, attributes)
        if ruled:
            self.tags[name] = ruled
        if tag == "slot":
            self.slots[name] = as_text(attributes.get("name"))
            self.stale = True
        if "slot" in attributes:
            self.slot_of[name] = as_text(attributes["slot"])
        if says_edited(attributes):
            self.edited.add(name)

    def _note_change(self, name, attributes):
        if name is None or not isinstance(attributes, dict):
            return
        self._note_whole(self.tags.get(name), attributes)
        if "contenteditable" in attributes:
            (self.edited.add if says_edited(attributes) else self.edited.discard)(name)
        if "type" in attributes and self.tags.get(name) == "input":
            self.values[name] = how_masked("input", attributes["type"])
        if "slot" in attributes:
            self.slot_of[name] = as_text(attributes["slot"])
        if "name" in attributes and name in self.slots:
            self.slots[name] = as_text(attributes["name"])
            self.stale = True

    def _remove(self, name, parent, in_shadow):
        """A node taken from where it stood. One that moves into a component, or out of one, may be told of in its new
        place first and taken from the old one after: it stays. One that moved into a private part is told of no more,
        but 0.6.8 went on telling what its shadow root or its frame showed."""
        if name in self.parent and self.parent[name] == parent and in_shadow == (name in self.in_shadow):
            self._forget(name)
            self.gone.add(name)

    def _forget(self, name):
        """What a node was; one that only moved is recorded again."""
        self.stale = self.stale or name in self.private or name in self.in_shadow or name in self.slots
        self.parent.pop(name, None)
        for kept in (self.private, self.edited, self.in_shadow):
            kept.discard(name)
        for kept in (self.values, self.tags, self.slots, self.slot_of):
            kept.pop(name, None)

    def _veil(self):
        """The components that have a private part, with the names of their slots in the replay."""
        if not self.stale:
            return
        self.veiled, self.stale = {}, False
        for box in self.private:
            host = self._host(box)
            if host is not None:
                self.veiled.setdefault(host, set())
        for slot, name in self.slots.items() if self.veiled else ():
            self.veiled.get(self._host(slot), set()).add(name)

    def _host(self, name):
        """The component whose shadow root a node stands in, or None."""
        passed = set()  # an upload may hold any ids: nodes that stand in each other too
        while name is not None and name not in self.in_shadow and name not in passed:
            passed.add(name)
            name = self.parent.get(name)
        return self.parent.get(name) if name in self.in_shadow else None

    def _areas(self, name, known):
        """What a node stands in, itself included: PRIVATE, EDITED, both or 0. known keeps the answers while the page
        stands still."""
        if not (self.private or self.edited or self.gone):
            return 0
        passed = []
        while name is not None and name not in known:
            known[name] = 0  # until it is told below; nodes that stand in each other end the walk
            passed.append(name)
            name = self.parent.get(name)
        areas = known.get(name, 0)
        for each in reversed(passed):
            areas = known[each] = areas | self._own(each)
        return areas

    def _own(self, name):
        areas = EDITED if name in self.edited else 0
        host = self.parent.get(name)
        unseen = host in self.veiled and name not in self.in_shadow \
            and self.slot_of.get(name, "") not in self.veiled[host]
        return areas | PRIVATE if unseen or name in self.private or name in self.gone else areas

    # What is masked

    def _mask_tree(self, node, parent, known):
        """Mask a node rrweb recorded and all it holds; parent: the node it stands in."""
        places, stack = 0, [(node, self.tags.get(parent), self._areas(parent, known))]
        while stack:
            node, tag_around, around = stack.pop()
            name = _id(node.get("id")) if isinstance(node, dict) else None
            if name is None:
                continue
            areas = around | self._own(name) if around or self.private or self.edited else 0
            tag = self.tags.get(name)
            if isinstance(node.get("attributes"), dict):
                # A value that rrweb masks itself is in a snapshot only of a field that was empty.
                mask = nothing if self.values.get(name) == TO_NOTHING else stars
                places += mask_attributes(node["attributes"], tag, self.values.get(name), areas, around, mask)
            elif areas or tag or tag_around:
                places += mask_text(node, "textContent", tag or tag_around, areas)
            stack += [(child, tag, areas) for child in _items(node.get("childNodes"))]
        return places



def _id(value):
    return value if type(value) is int else None  # an upload may hold anything; True is no id


def _frame(frame):
    """A frame of a stack trace as cake.js keeps it (C.traced): without any name and password, without what follows a
    # (Firefox's), and without the secrets in its address."""
    return without_secrets(own_address.FRAGMENT.sub(r"\1", unsigned(frame)[0], count=1))


def _sent_without_own(text, hosts, own):
    """without_own() of a record as cake.js reads one (C.push): as JSON.stringify writes it, each character as it is but
    half of a pair in UTF-16, escaped. One with such a half is stored with every character beyond ASCII escaped
    (upload.record_text), and is stored so again."""
    record = streams.stored_record(text) if text.isascii() and "\\u" in text else None
    if record is None:
        return without_own(text, hosts, own)
    sent = LONE.sub(_escaped, json.dumps(record, separators=(",", ":"), ensure_ascii=False))
    kept, places = without_own(sent, hosts, own)
    return (upload.record_text(json.loads(kept)), places) if places else (text, 0)


def _escaped(found):
    return f"\\u{ord(found[0]):04x}"  # protocol: JSON's escape of a unit of UTF-16 (RFC 8259 7)


def _items(value):
    return value if isinstance(value, list) else ()
