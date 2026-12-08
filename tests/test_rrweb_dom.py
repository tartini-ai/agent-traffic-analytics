"""The texts an rrweb recording shows (agentcake/rrweb_dom.py): a full snapshot, then its mutations, as rrweb's
replayer rebuilds the page (rrweb 2.0.0-alpha.18: removes, then adds placed before their next sibling, then texts).
The recorder adds each node on its own (skipChild), as the adds here do.

    python3 -I -m unittest discover -s tests -p test_rrweb_dom.py -v
"""
import threading
import unittest
from unittest import mock

from agentcake.rrweb_dom import Dom

FULL, INCREMENTAL, MUTATION, MOUSE_MOVE = 2, 3, 0, 1


def element(node_id, tag, children=(), **attributes):
    return {"type": 2, "id": node_id, "tagName": tag, "attributes": attributes, "childNodes": list(children)}


def text(node_id, value):
    return {"type": 3, "id": node_id, "textContent": value}


def page(*body):
    head = element(3, "head", [element(4, "style", [text(5, "dt { color: red }")]),
                               element(6, "title", [text(7, "Shop")])])
    return {"type": FULL, "timestamp": 1, "data": {"node": {"type": 0, "id": 1, "childNodes": [
        element(2, "html", [head, element(8, "body", list(body))])]}}}


def mutation(adds=(), removes=(), texts=(), attributes=()):
    return {"type": INCREMENTAL, "timestamp": 2, "data": {"source": MUTATION, "adds": list(adds),
                                                          "removes": list(removes), "texts": list(texts),
                                                          "attributes": list(attributes)}}


def add(parent, node, next_id=None):
    return {"parentId": parent, "nextId": next_id, "node": node}


class Snapshot(unittest.TestCase):
    def test_texts_in_document_order_without_head_script_or_style(self):
        dom = Dom()
        dom.apply(page(element(10, "p", [text(11, "Total")]), element(12, "script", [text(13, "var x")]),
                       element(14, "p", [text(15, "$9.00")])))
        self.assertEqual([value for _, value in dom.texts()], ["Total", "$9.00"])

    def test_a_new_full_snapshot_replaces_the_document(self):
        dom = Dom()
        dom.apply(page(element(10, "p", [text(11, "Cart")])))
        dom.apply(page(element(10, "p", [text(11, "Checkout")])))
        self.assertEqual([value for _, value in dom.texts()], ["Checkout"])

    def test_other_events_change_nothing(self):
        dom = Dom()
        dom.apply(page(element(10, "p", [text(11, "Cart")])))
        moved = {"type": INCREMENTAL, "timestamp": 3, "data": {"source": MOUSE_MOVE, "positions": []}}
        self.assertFalse(dom.apply(moved))
        self.assertFalse(dom.apply({"type": 4, "timestamp": 3, "data": {"href": "https://shop.example/"}}))


class Mutations(unittest.TestCase):
    def setUp(self):
        self.dom = Dom()
        self.dom.apply(page(element(10, "p", [text(11, "Subtotal")]), element(12, "p", [text(13, "$9.00")])))

    def shown(self):
        return [value for _, value in self.dom.texts()]

    def test_an_added_node_goes_before_its_next_sibling(self):
        added = mutation(adds=[add(8, element(20, "p"), next_id=12), add(20, text(21, "Total"))])
        self.assertTrue(self.dom.apply(added))
        self.assertEqual(self.shown(), ["Subtotal", "Total", "$9.00"])

    def test_an_add_waits_for_its_parent_and_its_next_sibling_in_the_same_mutation(self):
        """An add can come before the node it goes in, or before its next sibling, in the list of one mutation."""
        self.dom.apply(mutation(adds=[add(20, text(21, "Total")), add(8, element(22, "p", []), next_id=None),
                                      add(8, element(20, "p"), next_id=22), add(22, text(23, "$12.00"))]))
        self.assertEqual(self.shown(), ["Subtotal", "$9.00", "Total", "$12.00"])

    def test_a_removed_node_takes_its_children(self):
        self.dom.apply(mutation(removes=[{"parentId": 8, "id": 10}]))
        self.assertEqual(self.shown(), ["$9.00"])
        self.assertNotIn(11, self.dom.nodes)

    def test_a_text_change(self):
        self.assertTrue(self.dom.apply(mutation(texts=[{"id": 13, "value": "$12.00"}])))
        self.assertEqual(self.shown(), ["Subtotal", "$12.00"])
        self.assertEqual(self.dom.touched, {13})

    def test_attributes_hold_no_text(self):
        self.assertFalse(self.dom.apply(mutation(attributes=[{"id": 12, "attributes": {"class": "total"}}])))

    def test_what_is_inside_a_script_or_style_is_not_kept(self):
        self.dom.apply(mutation(adds=[add(8, element(30, "script", [text(31, "var total = 1")]), next_id=12),
                                      add(30, text(32, "more code")), add(4, text(33, "dd { color: blue }"))]))
        self.assertEqual(self.shown(), ["Subtotal", "$9.00"])
        self.assertNotIn(31, self.dom.nodes)
        self.dom.apply(mutation(adds=[add(8, element(34, "p"), next_id=30), add(34, text(35, "Total"))]))
        self.assertEqual(self.shown(), ["Subtotal", "Total", "$9.00"], "before the script, which keeps its place")

    def test_a_mutation_before_any_snapshot_changes_nothing(self):
        dom = Dom()
        self.assertFalse(dom.apply(mutation(adds=[add(8, element(20, "p"))])))
        self.assertEqual(list(dom.texts()), [])

    def test_the_texts_after_a_node_in_document_order(self):
        self.dom.apply(mutation(adds=[add(12, text(20, "incl. tax")), add(8, element(21, "div")),
                                      add(21, element(22, "span")), add(22, text(23, "Pay")),
                                      add(21, element(24, "span")), add(24, text(25, "now"))]))
        self.assertEqual(self.dom.texts_after(11, 3), [(13, "$9.00"), (20, "incl. tax"), (23, "Pay")])
        self.assertEqual(self.dom.texts_after(23, 5), [(25, "now")])
        self.assertEqual(self.dom.texts_after(99, 2), [], "a node not in the document")

    def test_positions_order_nodes_as_the_document_does(self):
        self.assertLess(self.dom.position(11), self.dom.position(13))
        self.assertLess(self.dom.position(10), self.dom.position(11))

    def test_an_add_is_its_node_alone(self):
        """The replayer builds an added node without what is written inside it (skipChild): only a frame's document
        comes whole."""
        self.assertTrue(self.dom.apply(mutation(adds=[add(8, element(20, "p", [text(21, "Total $5.00")]))])))
        self.assertEqual(self.shown(), ["Subtotal", "$9.00"])
        self.assertIn(20, self.dom.nodes)
        self.assertNotIn(21, self.dom.nodes)

    def test_a_frames_new_document_takes_the_place_of_the_old(self):
        def document(node_id, *body):
            return {"type": 0, "id": node_id, "childNodes": [element(node_id + 1, "html", [
                element(node_id + 2, "body", list(body))])]}
        self.dom.apply(mutation(adds=[add(8, element(30, "iframe"))]))
        self.dom.apply(mutation(adds=[add(30, document(40, element(43, "p", [text(44, "Total $5.00")])))]))
        self.assertEqual(self.shown(), ["Subtotal", "$9.00", "Total $5.00"], "a frame's document comes whole")
        self.dom.apply(mutation(adds=[add(30, document(50))]))
        self.assertEqual(self.shown(), ["Subtotal", "$9.00"], "the frame shows its new document only")
        self.assertEqual(self.dom.removed, {44})
        self.assertFalse(self.dom.apply(mutation(adds=[add(30, element(60, "p", [text(61, "Total $7.00")]))])),
                         "anything else added to a frame shows nowhere")
        self.assertEqual(self.shown(), ["Subtotal", "$9.00"])

    def test_removed_texts_are_listed(self):
        self.dom.apply(mutation(removes=[{"parentId": 8, "id": 10}]))
        self.assertEqual(self.dom.removed, {11})
        self.dom.apply(mutation(texts=[{"id": 13, "value": "$12.00"}]))
        self.assertEqual(self.dom.removed, set(), "only the last apply()'s")


class Moves(unittest.TestCase):
    """The recorder adds each node on its own (skipChild): a node it adds again that the page already has has moved,
    with everything inside it, as the replayer moves the node its mirror holds."""

    def setUp(self):
        self.dom = Dom()
        self.dom.apply(page(element(10, "div", [element(11, "dt", [text(12, "Total")]),
                                                element(13, "dd", [text(14, "$9.00")])]),
                            element(15, "p", [text(16, "Thanks")])))

    def shown(self):
        return [value for _, value in self.dom.texts()]

    def test_a_node_added_again_moves_with_what_is_inside_it(self):
        self.assertTrue(self.dom.apply(mutation(adds=[add(8, element(10, "div"), next_id=None)])))
        self.assertEqual(self.shown(), ["Thanks", "Total", "$9.00"])
        self.assertEqual(self.dom.touched, {12, 14}, "the texts it moved")
        self.dom.apply(mutation(texts=[{"id": 14, "value": "$12.00"}]))
        self.assertEqual(self.shown(), ["Thanks", "Total", "$12.00"])

    def test_nodes_added_one_by_one_in_any_order(self):
        """Children can come before the nodes they go in, in the list of one mutation."""
        self.dom.apply(mutation(adds=[add(23, text(24, "$12.00")), add(20, element(23, "dd")),
                                      add(21, text(22, "Grand total")), add(20, element(21, "dt"), next_id=23),
                                      add(8, element(20, "div"), next_id=15)]))
        self.assertEqual(self.shown(), ["Total", "$9.00", "Grand total", "$12.00", "Thanks"])

    def test_a_node_is_never_moved_inside_itself(self):
        self.assertFalse(self.dom.apply(mutation(adds=[add(13, element(10, "div"))])))
        self.assertEqual(self.shown(), ["Total", "$9.00", "Thanks"])

    def test_a_node_never_becomes_its_own_parent(self):
        """Found by a random run: head moved into itself, then added again under itself."""
        self.dom.apply(mutation(adds=[add(3, element(3, "head"), next_id=3), add(3, element(3, "head"))]))
        self.dom.apply(mutation(adds=[add(13, element(10, "div")), add(10, element(10, "div"))]))
        for node_id, node in self.dom.nodes.items():
            ancestor = node.parent
            while ancestor is not None:
                self.assertNotEqual(ancestor, node_id)
                ancestor = self.dom.nodes[ancestor].parent
        self.assertEqual(self.shown(), ["Total", "$9.00", "Thanks"])

    def test_nothing_goes_inside_a_text(self):
        """A browser puts nothing inside a text (rrweb's replayer fails the add), so a total added or moved there is no
        text the page shows; nor are the children a snapshot gives a text."""
        self.dom.apply(mutation(adds=[add(14, element(40, "span", [text(41, "Order total")])),
                                      add(14, text(42, "$5"))]))
        self.dom.apply(mutation(adds=[add(16, element(10, "div"))]))
        self.assertEqual(self.shown(), ["Total", "$9.00", "Thanks"])
        self.assertEqual([self.dom.text(node_id) for node_id in (41, 42)], [None, None])
        dom = Dom()
        dom.apply(page({"type": 3, "id": 10, "textContent": "Pay", "childNodes": [text(11, "Total"), text(12, "$5")]}))
        self.assertEqual([value for _, value in dom.texts()], ["Pay"])
        self.assertEqual(set(dom.nodes) & {11, 12}, set())

    def test_a_node_moved_into_a_script_shows_nothing_more(self):
        self.dom.apply(mutation(adds=[add(8, element(30, "script"))]))
        self.dom.apply(mutation(adds=[add(30, element(10, "div"))]))
        self.assertEqual(self.shown(), ["Thanks"])
        self.assertEqual(self.dom.removed, {12, 14})


class Untrusted(unittest.TestCase):
    """A recording holds what was uploaded: an entry of another shape than rrweb sends is skipped."""

    def test_ids_that_are_not_whole_numbers_are_skipped(self):
        dom = Dom()
        dom.apply(page(element(10, "p", [text(11, "Total")]), element(12, "p", [text(13, "$9.00")])))
        for odd in ([10], {"id": 10}, "10", 10.0, True):  # (a nextId of None is rrweb's: the last child)
            with self.subTest(odd=odd):
                changed = dom.apply(mutation(
                    adds=[add(odd, element(20, "p")), add(8, element(odd, "p")), add(8, text(21, "x"), next_id=odd)],
                    removes=[{"parentId": 8, "id": odd}], texts=[{"id": odd, "value": "$1.00"}]))
                self.assertFalse(changed)
                self.assertEqual([value for _, value in dom.texts()], ["Total", "$9.00"])
        self.assertFalse(dom.apply(mutation(adds=[add(None, element(20, "p")), add(8, element(None, "p"))],
                                            removes=[{"parentId": 8, "id": None}], texts=[{"id": None}])))

    def test_a_node_of_another_kind_is_skipped(self):
        dom = Dom()
        self.assertFalse(dom.apply({"type": FULL, "data": {"node": {"type": [0], "id": 1, "childNodes": []}}}))
        dom.apply(page(element(10, "p", [text(11, "Total")])))
        for node in ({"type": [2], "id": 20, "tagName": "p"}, {"type": 2, "id": 20, "tagName": 5},
                     {"type": {"a": 1}, "id": 20}, {"type": 3, "id": 20, "textContent": ["$1.00"]}):
            with self.subTest(node=node):
                dom.apply(mutation(adds=[add(8, node)]))
                self.assertEqual([value for _, value in dom.texts()], ["Total"])
                dom.apply(mutation(removes=[{"parentId": 8, "id": 20}]))

    def test_a_deep_document_is_built_and_read_without_recursion(self):
        node = text(100_001, "Total $9.00")
        for node_id in range(100_000, 10, -1):
            node = element(node_id, "div", [node])
        dom = Dom()
        self.assertTrue(dom.apply(page(node)))
        self.assertEqual(list(dom.texts()), [(100_001, "Total $9.00")])
        self.assertEqual(len(dom.position(100_001)), 99_993)

    def test_past_its_budget_a_document_changes_no_more(self):
        dom = Dom(budget=20)
        dom.apply(page(*(element(10 + n, "p", [text(100 + n, f"line {n}")]) for n in range(20))))
        self.assertTrue(dom.spent)
        self.assertFalse(dom.apply(mutation(texts=[{"id": 100, "value": "Total $9.00"}])))
        self.assertEqual(dom.text(100), "line 0")

    def test_past_its_budget_a_snapshot_is_built_no_further(self):
        dom = Dom(budget=100)
        dom.apply(page(*(element(10 + n, "p") for n in range(10_000))))
        self.assertTrue(dom.spent)
        self.assertLess(len(dom.nodes), 200)

    def test_past_its_budget_a_frames_document_is_built_no_further(self):
        dom = Dom(budget=100)
        dom.apply(page(element(30, "iframe")))
        frame = {"type": 0, "id": 40, "childNodes": [element(41, "html", [element(42, "body", [
            element(100 + n, "p") for n in range(10_000)])])]}
        dom.apply(mutation(adds=[add(30, frame)]))
        self.assertTrue(dom.spent)
        self.assertLess(len(dom.nodes), 200)

    def test_each_text_change_is_work(self):
        """A mutation of many text changes is applied only as far as the budget goes (they used to cost nothing)."""
        dom = Dom(budget=100)
        dom.apply(page(element(10, "p", [text(11, "Updated")])))
        dom.apply(mutation(texts=[{"id": 11, "value": f"Updated {n}"} for n in range(1_000)]))
        self.assertTrue(dom.spent)
        self.assertNotEqual(dom.text(11), "Updated 999")

    def test_past_its_node_count_a_document_changes_no_more(self):
        dom = Dom(max_nodes=30)
        dom.apply(page(*(element(10 + n, "p", [text(100 + n, f"line {n}")]) for n in range(20))))
        self.assertTrue(dom.spent)
        self.assertFalse(dom.apply(mutation(texts=[{"id": 100, "value": "Total $9.00"}])))

    def test_a_wide_node_costs_what_is_read_of_it(self):
        """texts_after() stops after a few texts: the walk takes a node's children one at a time as it reaches them, so
        a container of 50,000 children after a label is not listed whole on every read."""
        dom = Dom()
        wide = element(20, "div", [element(100 + n, "span", [text(100_000 + n, f"${n}.00")]) for n in range(50_000)])
        dom.apply(page(element(10, "p", [text(11, "Total")]), wide))
        listed = []
        children = Dom._children

        def counted(self, node):
            for child in children(self, node):
                listed.append(child)
                yield child

        with mock.patch.object(Dom, "_children", counted):
            self.assertEqual([value for _, value in dom.texts_after(11, 3)], ["$0.00", "$1.00", "$2.00"])
        self.assertLess(len(listed), 100)

    def test_what_is_written_inside_a_frame_element_is_no_page_text(self):
        """A browser never shows an iframe element's own children (its fallback); a frame shows the document attached
        to it, which rrweb sends on its own."""
        dom = Dom()
        dom.apply(page(element(10, "p", [text(11, "Total $20.00")]),
                       element(30, "iframe", [element(31, "p", [text(32, "Total $30.00")])])))
        self.assertEqual([value for _, value in dom.texts()], ["Total $20.00"])

    def test_past_its_budget_every_walk_ends(self):
        """However the document came to be, a walk stops once the work is spent: loops of parents and of children,
        which no recording can make (the browser refuses them), are put in by hand here."""
        def looped():
            dom = Dom(budget=1000)
            dom.apply(page(element(10, "div", [element(11, "p", [text(12, "Total")])])))
            dom.nodes[10].parent = 11
            dom.nodes[11].first = dom.nodes[11].last = 10
            return dom
        for walk in (lambda dom: dom.position(12), lambda dom: dom.texts_after(12, 3), lambda dom: list(dom.texts()),
                     lambda dom: dom.apply(mutation(adds=[add(11, element(8, "body"))]))):
            dom = looped()
            worker = threading.Thread(target=walk, args=(dom,), daemon=True)  # a walk without end fails, not hangs
            worker.start()
            worker.join(10)
            self.assertFalse(worker.is_alive())
            self.assertTrue(dom.spent)


if __name__ == "__main__":
    unittest.main()
