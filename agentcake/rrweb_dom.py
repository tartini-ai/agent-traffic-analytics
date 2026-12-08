"""The texts an rrweb recording shows at a moment: its last full snapshot with the mutations after it applied.

shop_dom.py reads a shop page's total from it. rrweb 2.0.0-alpha.18 (MIT, bundled in agentcake/static,
THIRD_PARTY.md) records a page as a full snapshot (EventType.FullSnapshot: the serialized document, every node with
an id) and then mutations (IncrementalSnapshot with IncrementalSource.Mutation: removes, adds, texts, attributes).
They are applied in the order of rrweb's replayer (packages/rrweb/src/replay/index.ts, applyMutation): removes, then
adds, each placed before its next sibling (nextId) once its parent and that sibling are there (an add waits for them
within its mutation, as the replayer's queue does, and one that never finds them is dropped, as the replayer drops
it), then texts. The recorder adds each node on its own (skipChild), its children after it, and the replayer builds
an added node alone (buildNodeWithSN with skipChild), so children written inside an add are not built either; a node
added again that the document already has is moved, with everything inside it, as the replayer moves the node its
mirror holds (rrweb-snapshot buildNodeWithSN); nothing goes inside itself, nor inside a text, a comment or a doctype
(the browser refuses both, and rrweb builds no children for those kinds). A frame's document comes as an add to the
frame (the replayer's attachDocumentToIframe): it is built with what is inside it and takes the place of the document
the frame showed before (the replayer opens the frame's document anew); anything else added to a frame shows nowhere.
Only the tree and its texts are kept: attributes hold no text a page shows, and the inside of head, script, style,
noscript and template is no page text, so it is not kept at all (those elements stay, empty, in their place). cake.js
masks every input and records private elements empty (data/privacy.json), so the texts are the page's own, never what
a visitor typed. An entry of another shape than rrweb sends is skipped (a recording holds what was uploaded): a node's
id, an add's parentId and nextId and a text change's id are whole numbers, or the entry is not applied.

    Dom(budget=None, max_nodes=None)
                                  budget: how much work it may do (each node placed, removed or looked at, each sibling
                                  counted for a position, each add that waits a pass, each text change); max_nodes: how
                                  many nodes the document may hold. Past either, apply() changes nothing more (an event
                                  it was applying stops where it is), the walks (texts, texts_after, position, a move's
                                  look at where it goes) stop where they are, and Dom.spent is true: a recording
                                  uploaded to be slow or big to rebuild is rebuilt only that far, and no walk goes on
                                  without end whatever the document became. Siblings are linked to each other, so
                                  placing or removing a node takes the same work in a list of any length.
    Dom().apply(event) -> bool    whether the event changed the document: a full snapshot, or a mutation after one
    Dom.touched                   the ids of the texts the last apply() added, changed or moved
    Dom.placed                    those of them it added or moved, or turned from empty to not or back: where they are
                                  among the texts with something in them may have changed
    Dom.removed                   the ids of the texts the last apply() took away
    Dom.text(node_id)             the text of a text node in the document, or None
    Dom.texts()                   (id, text) of the texts in document order, stripped, the empty ones left out
    Dom.texts_after(node_id, n)   the next n texts after a node in document order, as texts() gives them
    Dom.position(node_id)         a key that orders the nodes of the document as it does
"""
FULL_SNAPSHOT = 2  # protocol: rrweb EventType.FullSnapshot
INCREMENTAL = 3  # protocol: rrweb EventType.IncrementalSnapshot
MUTATION = 0  # protocol: rrweb IncrementalSource.Mutation
ELEMENT, TEXT = 2, 3  # protocol: rrweb NodeType.Element and NodeType.Text
DOCUMENT = 0  # protocol: rrweb NodeType.Document
OTHER_KINDS = {DOCUMENT: "#document", 1: "#doctype", 4: "#cdata", 5: "#comment"}  # protocol: rrweb NodeType, the rest
FRAME = "iframe"  # protocol: the element rrweb attaches a frame's document to (isSerializedIframe)
UNSHOWN = frozenset(("head", "script", "style", "noscript", "template"))  # elements whose text is not page text
LEAVES = frozenset(("", "#doctype", "#cdata", "#comment"))  # nodes that hold no children (a text's tag is "")


class Node:
    """A node of the document: its tag ("" for a text, whose text it holds), its parent's id, its first and last
    child's ids and its previous and next sibling's ids (None: none)."""
    __slots__ = ("tag", "text", "parent", "first", "last", "prev", "next")

    def __init__(self, tag, text, parent):
        self.tag, self.text, self.parent = tag, text, parent
        self.first = self.last = self.prev = self.next = None


class Dom:
    def __init__(self, budget=None, max_nodes=None):
        self.nodes, self.inner, self.root = {}, set(), None
        self.touched, self.placed, self.removed = set(), set(), set()
        self.work, self.budget, self.max_nodes = 0, budget, max_nodes

    @property
    def spent(self):
        return ((self.budget is not None and self.work > self.budget)
                or (self.max_nodes is not None and len(self.nodes) + len(self.inner) > self.max_nodes))

    def apply(self, event):
        self.touched, self.placed, self.removed = set(), set(), set()
        if self.spent or not isinstance(event, dict) or not isinstance(event.get("data"), dict):
            return False
        data = event["data"]
        if event.get("type") == FULL_SNAPSHOT:
            self.nodes, self.inner, self.root = {}, set(), None
            self.root = self._build(data.get("node"), None, None)
            return self.root is not None
        if event.get("type") == INCREMENTAL and data.get("source") == MUTATION and self.root is not None:
            return self._mutate(data)
        return False

    def _build(self, serialized, parent_id, before_id, deep=True):
        """Add a serialized node under parent_id, before before_id (None: last), with its children when deep; the
        node's id, or None when it was not added."""
        top, stack = None, [(serialized, parent_id, before_id)]
        while stack and not self.spent:
            item, parent, before = stack.pop()
            node_id = item.get("id") if isinstance(item, dict) else None
            if type(node_id) is not int or node_id in self.nodes or node_id in self.inner:
                continue  # not a node, or one already placed: a repeated id would join two places of the document
            kind, tag = item.get("type"), None
            if kind == ELEMENT and isinstance(item.get("tagName"), str):
                tag = item["tagName"].lower()
            elif kind == TEXT:
                tag = ""
            elif type(kind) is int and kind in OTHER_KINDS:
                tag = OTHER_KINDS[kind]
            if tag is None or (parent is not None and parent not in self.inner
                               and (parent not in self.nodes or self.nodes[parent].tag in LEAVES)):
                continue  # not a kind of node; its parent not in the document (any more), or one that holds nothing
            if parent is not None and (parent in self.inner or self.nodes[parent].tag in UNSHOWN):
                self.inner.add(node_id)  # inside head, a script or the like: not kept
                top = top if top is not None else node_id
                continue
            text = item.get("textContent") if tag == "" else None
            node = self.nodes[node_id] = Node(tag, text if isinstance(text, str) else "", parent)
            self.work += 1
            if tag == "":
                self.touched.add(node_id)
                self.placed.add(node_id)
            if parent is not None:
                self._link(node_id, node, parent, before)
            top = top if top is not None else node_id
            children = item.get("childNodes")  # a frame's own are its fallback, never shown: it shows its document
            if deep and isinstance(children, list) and tag not in UNSHOWN and tag not in LEAVES and tag != FRAME:
                stack.extend((child, node_id, None) for child in reversed(children))
        return top

    def _link(self, node_id, node, parent_id, before_id):
        """Place a node among its parent's children: before before_id when that is one of them, else last."""
        parent = self.nodes[parent_id]
        before = self.nodes.get(before_id) if before_id is not None and before_id != node_id else None
        if before is not None and before.parent == parent_id:
            node.prev, node.next = before.prev, before_id
            before.prev = node_id
        else:
            node.prev, node.next = parent.last, None
            parent.last = node_id
        if node.prev is None:
            parent.first = node_id
        else:
            self.nodes[node.prev].next = node_id

    def _unlink(self, node):
        parent = self.nodes.get(node.parent)
        if parent is None:
            return
        if node.prev is None:
            parent.first = node.next
        else:
            self.nodes[node.prev].next = node.next
        if node.next is None:
            parent.last = node.prev
        else:
            self.nodes[node.next].prev = node.prev
        node.prev = node.next = None

    def _children(self, node):
        child = node.first
        while child is not None:
            yield child
            child = self.nodes[child].next

    def _remove(self, node_id):
        if node_id in self.inner:
            self.inner.discard(node_id)
            return True
        node = self.nodes.get(node_id)
        if node is None:
            return False
        self._unlink(node)
        gone = self._subtree(node_id)
        for current in gone:  # after the walk: it follows the links of the nodes it takes away
            if self.nodes.pop(current).tag == "":
                self.removed.add(current)
        return True

    def _subtree(self, node_id):
        """The ids of a node of the document and of the nodes inside it."""
        stack, found = [node_id], []
        while stack:
            current = stack.pop()
            found.append(current)
            self.work += 1
            stack.extend(self._children(self.nodes[current]))
        return found

    def _move(self, node_id, parent_id, before_id):
        """Move a node of the document, with what is inside it, under parent_id before before_id; whether it moved."""
        node = self.nodes[node_id]
        if parent_id in self.nodes and self.nodes[parent_id].tag in LEAVES:
            return False  # into a text or a comment: the browser refuses it
        ancestor = parent_id if parent_id in self.nodes else None
        while ancestor is not None:
            self.work += 1
            if ancestor == node_id or self.spent:
                return False  # inside itself: the browser refuses it, so a recording can't hold it (or out of work)
            ancestor = self.nodes[ancestor].parent
        if parent_id in self.inner or self.nodes[parent_id].tag in UNSHOWN:
            self._remove(node_id)  # into head, a script or the like: no page text any more
            self.inner.add(node_id)
            return True
        self._unlink(node)
        node.parent = parent_id
        self._link(node_id, node, parent_id, before_id)
        moved = [current for current in self._subtree(node_id) if self.nodes[current].tag == ""]
        self.touched.update(moved)
        self.placed.update(moved)
        return True

    def _placed(self, node_id):
        return type(node_id) is int and (node_id in self.nodes or node_id in self.inner)

    def _ready(self, entry):
        """Whether an add's parent, and its next sibling when it names one, are in the document."""
        next_id = entry.get("nextId")
        return self._placed(entry.get("parentId")) and (next_id is None or self._placed(next_id))

    def _mutate(self, data):
        changed = False
        removes, adds, texts = data.get("removes"), data.get("adds"), data.get("texts")
        for entry in removes if isinstance(removes, list) else ():
            if isinstance(entry, dict) and type(entry.get("id")) is int:
                changed = self._remove(entry["id"]) or changed
        pending = [entry for entry in (adds if isinstance(adds, list) else ())
                   if isinstance(entry, dict) and isinstance(entry.get("node"), dict)]
        while pending and not self.spent:
            self.work += len(pending)
            waiting = []
            for entry in pending:
                if self.spent:
                    break
                if not self._ready(entry):
                    waiting.append(entry)
                    continue
                changed = self._add(entry["node"], entry["parentId"], entry.get("nextId")) or changed
            if len(waiting) == len(pending):
                break
            pending = waiting
        for entry in texts if isinstance(texts, list) else ():
            if self.spent:
                break
            self.work += 1
            node_id = entry.get("id") if isinstance(entry, dict) else None
            node = self.nodes.get(node_id) if type(node_id) is int else None
            if node is not None and node.tag == "" and isinstance(entry.get("value"), str):
                if bool(node.text.strip()) != bool(entry["value"].strip()):
                    self.placed.add(node_id)
                node.text = entry["value"]
                self.touched.add(node_id)
                changed = True
        return changed

    def _add(self, node, parent_id, next_id):
        """Apply an add whose parent (and next sibling) is there; whether the document changed."""
        node_id = node.get("id")
        if parent_id in self.nodes and self.nodes[parent_id].tag == FRAME:
            return self._attach(node, parent_id)
        if type(node_id) is int and node_id in self.nodes:
            return self._move(node_id, parent_id, next_id)
        if type(node_id) is int:
            self.inner.discard(node_id)  # not kept before (inside a script or the like): built where it goes
        return self._build(node, parent_id, next_id, deep=False) is not None

    def _attach(self, node, frame_id):
        """A frame's document, built with what is inside it, in place of the one the frame showed before."""
        if node.get("type") != DOCUMENT:
            return False
        for child in list(self._children(self.nodes[frame_id])):
            self._remove(child)
        return self._build(node, frame_id, None) is not None

    def text(self, node_id):
        node = self.nodes.get(node_id)
        return node.text if node is not None and node.tag == "" else None

    def _walk(self, stack):
        """(id, text) of the texts in the subtrees of the ids on the stack, the last one's first, in document order. A
        node's children are taken one at a time as the walk comes to them, each counted as work: a wide node costs what
        is read of it (texts_after reads a few texts), not all of its children on every read."""
        pending = [iter(reversed(stack))]
        while pending and not self.spent:
            node_id = next(pending[-1], None)
            if node_id is None:
                pending.pop()
                continue
            node = self.nodes.get(node_id)
            self.work += 1
            if node is None:
                continue
            if node.tag == "":
                text = node.text.strip()
                if text:
                    yield node_id, text
            else:
                pending.append(self._children(node))

    def texts(self):
        return self._walk([self.root] if self.root is not None else [])

    def texts_after(self, node_id, n):
        found, current = [], node_id
        while len(found) < n and not self.spent and current in self.nodes and self.nodes[current].parent in self.nodes:
            self.work += 1
            sibling = self.nodes[current].next
            while sibling is not None and len(found) < n and not self.spent:
                found.extend(shown for _, shown in zip(range(n - len(found)), self._walk([sibling])))
                sibling = self.nodes[sibling].next
            current = self.nodes[current].parent
        return found

    def position(self, node_id):
        key = []
        while not self.spent and node_id in self.nodes and self.nodes[node_id].parent is not None:
            index, sibling = 0, self.nodes[node_id].prev
            while sibling is not None:
                index, sibling = index + 1, self.nodes[sibling].prev
            self.work += index + 1
            key.append(index)
            node_id = self.nodes[node_id].parent
        return tuple(reversed(key))
