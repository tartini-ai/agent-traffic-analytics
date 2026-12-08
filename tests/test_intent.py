"""agentcake/intent.py: a session's likely intent from its pages and actions, one of six, the first rule that holds.

    python3 -I -m unittest discover -s tests -v

The rules read only what the session page lists (Pages visited, All actions): the pages' addresses, how long each was
open and who acted on it, and the actions' kinds, actors and pages; never what was typed or searched for. A reason
names a page by its path (test_intent_reasons.py).
"""
import copy
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import intent  # noqa: E402

PARTS = {"product": ("/product/",), "cart": ("/cart",), "checkout": ("/checkout",), "order": ("/checkout/success",)}
RULES = intent.load_rules()


def page(path, at_ms=0, duration_ms=5000, actions=0, who=None):
    return {"path": path, "at_ms": at_ms, "duration_ms": duration_ms, "actions": actions, "who": who}


def act(at_ms, kind="click", who="agent", path="/"):
    return {"at_ms": at_ms, "kind": kind, "who": who, "path": path}


def opened(paths, step_ms=5000, who=None):
    """Pages opened one after another, each step_ms long, none acted on."""
    return [page(path, at_ms=i * step_ms, duration_ms=step_ms, who=who) for i, path in enumerate(paths)]


def decide(pages, actions=(), verdict="agent", turns="agent_only", parts=PARTS, rules=None, length_ms=None):
    """intent.decide; length_ms, when a test gives one: how long the session lasted."""
    length = {} if length_ms is None else {"length_ms": length_ms}
    return intent.decide(pages, list(actions), verdict, turns, parts, rules, **length)


def texts(result):
    return [reason["text"] for reason in result["reasons"]]


class ShoppingTest(unittest.TestCase):
    def test_the_order_confirmation_page_is_shopping_and_says_so(self):
        result = decide(opened(["/", "/product/rose", "/cart", "/checkout", "/checkout/success?order=7"]))
        self.assertEqual((result["key"], result["label"]), ("shopping", "Shopping"))
        self.assertEqual(texts(result)[0], "Opened the order confirmation page (/checkout/success).")
        self.assertFalse(result["guessed"])

    def test_checkout_without_the_order_page_says_how_far_it_got(self):
        result = decide(opened(["/", "/cart", "/checkout"]))
        self.assertEqual((result["key"], texts(result)[0]),
                         ("shopping", "Reached checkout (/checkout). Didn't open the order confirmation page."))

    def test_the_cart_alone_is_shopping(self):
        result = decide(opened(["/", "/cart"]))
        self.assertEqual((result["key"], texts(result)[0]),
                         ("shopping", "Opened the cart (/cart). Didn't reach checkout."))

    def test_a_product_page_alone_is_not_shopping(self):
        self.assertNotEqual(decide(opened(["/", "/product/rose"]))["key"], "shopping")

    def test_a_page_type_reads_the_path_not_the_query(self):
        # a login wall: /checkout sends a visitor who is not signed in to /login?redirect=/checkout
        self.assertNotEqual(decide(opened(["/", "/login?redirect=/checkout"]))["key"], "shopping")

    def test_the_longest_part_names_the_page(self):
        result = decide(opened(["/checkout/success"]))
        self.assertTrue(texts(result)[0].startswith("Opened the order confirmation page"))

    def test_a_kind_the_settings_name_is_never_guessed(self):
        # the owner named the order page /done: /thank-you is no order page here, though shops often use it
        self.assertNotEqual(decide(opened(["/", "/thank-you"]), parts={"order": ("/done",)})["key"], "shopping")

    def test_a_kind_the_settings_leave_out_is_guessed_and_marked(self):
        result = decide(opened(["/", "/basket"]), parts={"order": ("/done",)})
        self.assertEqual((result["key"], result["guessed"]), ("shopping", True))
        self.assertIn(RULES["words"]["guessed"]["shop"], texts(result))

    def test_a_shop_page_typed_by_the_settings_is_not_marked_as_guessed(self):
        self.assertNotIn(RULES["words"]["guessed"]["shop"], texts(decide(opened(["/", "/cart"]))))

    def test_without_any_setting_every_kind_is_guessed(self):
        result = decide(opened(["/", "/products/rose", "/cart", "/order-received/12"]), parts={})
        self.assertEqual((result["key"], result["guessed"]), ("shopping", True))
        self.assertTrue(texts(result)[0].startswith("Opened the order confirmation page"))


class QuickVisitTest(unittest.TestCase):
    def test_an_agent_on_one_page_for_under_three_seconds_without_acting_is_a_quick_visit(self):
        result = decide([page("/blog/roses", duration_ms=2400)])
        self.assertEqual((result["key"], result["label"]), ("quick_visit", "Quick visit"))
        self.assertEqual(texts(result), ["Opened one page and left after 2 seconds without using it."])

    def test_one_action_besides_opening_the_page_is_still_a_quick_visit(self):
        result = decide([page("/blog/roses", duration_ms=1200, actions=1, who="agent")], [act(100)])
        self.assertEqual((result["key"], texts(result)),
                         ("quick_visit", ["Opened one page, took one action and left after 1 second."]))

    def test_no_page_at_all_is_a_quick_visit(self):
        result = decide([], verdict="bot", turns=None)
        self.assertEqual((result["key"], texts(result)), ("quick_visit", ["No page was recorded."]))

    def test_a_stay_under_a_second_is_said_as_such(self):
        self.assertEqual(texts(decide([page("/", duration_ms=400)])),
                         ["Opened one page and left after less than a second without using it."])

    def test_two_actions_on_one_page_are_browsing(self):
        result = decide([page("/blog/roses", duration_ms=2000, actions=2, who="agent")], [act(100), act(200)])
        self.assertEqual((result["key"], texts(result)), ("browsing", ["Opened one page and took 2 actions."]))

    def test_three_seconds_on_one_page_without_acting_is_collecting(self):
        result = decide([page("/blog/roses", duration_ms=3000)])
        self.assertEqual((result["key"], texts(result)),
                         ("collecting", ["Opened one page and left after 3 seconds without using it."]))

    def test_three_seconds_on_one_page_with_one_action_is_browsing(self):
        result = decide([page("/blog/roses", duration_ms=8000, actions=1)], [act(100, "scroll")])
        self.assertEqual((result["key"], texts(result)), ("browsing", ["Opened one page and took one action."]))

    def test_a_human_on_one_page_is_browsing(self):
        result = decide([page("/", duration_ms=1000)], verdict="human", turns=None)
        self.assertEqual((result["key"], texts(result)),
                         ("browsing", ["Opened one page and left after 1 second without using it."]))

    def test_a_session_judged_not_sure_is_judged_as_a_human_is(self):
        self.assertEqual(decide([page("/", duration_ms=1000)], verdict="unsure", turns=None)["key"], "browsing")


class CollectingTest(unittest.TestCase):
    def test_many_different_pages_quickly_and_without_typing_is_collecting(self):
        pages = opened([f"/flowers/{i}" for i in range(20)], step_ms=4000)
        result = decide(pages, [act(1000, "scroll")])
        self.assertEqual((result["key"], result["label"]), ("collecting", "Collecting content"))
        self.assertEqual(texts(result), ["Opened 20 different pages, about 4 seconds each, without typing."])

    def test_typing_once_is_not_collecting(self):
        pages = opened([f"/flowers/{i}" for i in range(20)], step_ms=4000)
        self.assertEqual(decide(pages, [act(1000, "type")])["key"], "browsing")

    def test_a_median_stay_of_ten_seconds_or_more_is_not_collecting_many_pages(self):
        pages = opened([f"/flowers/{i}" for i in range(20)], step_ms=10000)
        self.assertEqual(decide(pages, [act(1000, "scroll")])["key"], "browsing")

    def test_nineteen_different_pages_are_not_enough(self):
        pages = opened([f"/flowers/{i}" for i in range(19)], step_ms=4000)
        self.assertEqual(decide(pages, [act(1000, "scroll")])["key"], "browsing")

    def test_the_same_page_opened_again_is_not_a_different_page(self):
        pages = opened(["/flowers/1", "/flowers/2"] * 10, step_ms=4000)
        self.assertEqual(decide(pages, [act(1000, "scroll")])["key"], "browsing")

    def test_an_agent_that_opens_pages_without_using_them_is_collecting(self):
        result = decide(opened(["/", "/about", "/product/rose"]))
        self.assertEqual((result["key"], texts(result)), ("collecting", ["Opened 3 pages without using them."]))

    def test_one_page_is_one_page_view_as_the_list_counts_pages(self):
        result = decide([page("/", 0, 2000), page("/", 2000, 1000)])
        self.assertEqual((result["key"], texts(result)), ("collecting", ["Opened 2 pages without using them."]))

    def test_a_human_is_never_collecting(self):
        pages = opened([f"/flowers/{i}" for i in range(20)], step_ms=4000)
        result = decide(pages, verdict="human", turns=None)
        self.assertEqual((result["key"], texts(result)), ("browsing", ["Opened 20 pages without using them."]))


class ComparingTest(unittest.TestCase):
    def test_a_search_in_the_address_is_comparing(self):
        result = decide(opened(["/", "/search?q=red+roses", "/search?q=white+roses"]))
        self.assertEqual((result["key"], result["label"], texts(result)[0]),
                         ("comparing", "Comparing products", "Searched the site 2 times."))

    def test_only_the_name_of_a_query_key_counts_never_its_value(self):
        self.assertNotEqual(decide(opened(["/", "/flowers?utm_source=search"]))["key"], "comparing")

    def test_three_different_product_pages_are_comparing(self):
        result = decide(opened(["/", "/product/rose", "/product/tulip", "/product/lily"]))
        self.assertEqual((result["key"], texts(result)[0]), ("comparing", "Opened 3 different product pages."))

    def test_one_product_page_three_times_is_not(self):
        self.assertNotEqual(decide(opened(["/", "/product/rose"] * 3))["key"], "comparing")

    def test_a_human_who_searched_is_comparing_too(self):
        self.assertEqual(decide(opened(["/", "/search?q=roses"]), verdict="human", turns=None)["key"], "comparing")


class LoginTest(unittest.TestCase):
    def test_typing_on_a_sign_in_page_is_login_and_the_page_is_guessed(self):
        pages = [page("/", 0, 4000), page("/login", 4000, 8000, actions=1)]
        result = decide(pages, [act(5000, "type", path="/login")])
        self.assertEqual((result["key"], result["label"], result["guessed"]), ("login", "Login", True))
        self.assertEqual(texts(result), ["Typed on a sign-in page (/login).", RULES["words"]["guessed"]["login"]])

    def test_the_sign_in_page_is_read_and_said_by_its_path(self):
        pages = [page("/", 0, 4000), page("/account/login?redirect=/orders", 4000, 8000, actions=1)]
        result = decide(pages, [act(5000, "type", path="/account/login?redirect=/orders")])
        self.assertEqual(texts(result)[0], "Typed on a sign-in page (/account/login).")

    def test_clicking_on_a_sign_in_page_without_typing_is_browsing(self):
        pages = [page("/", 0, 4000), page("/login", 4000, 8000, actions=1)]
        self.assertEqual(decide(pages, [act(5000, path="/login")])["key"], "browsing")

    def test_typing_on_another_page_is_browsing(self):
        pages = [page("/", 0, 4000), page("/contact", 4000, 8000, actions=1)]
        self.assertEqual(decide(pages, [act(5000, "type", path="/contact")])["key"], "browsing")

    def test_a_human_who_types_on_a_sign_in_page_is_login_too(self):
        pages = [page("/", 0, 4000), page("/signin", 4000, 8000, actions=1)]
        result = decide(pages, [act(5000, "type", who="human", path="/signin")], verdict="human", turns=None)
        self.assertEqual(result["key"], "login")

    def test_in_a_human_and_agent_session_it_says_who_typed(self):
        pages = [page("/", 0, 4000, actions=1), page("/login", 4000, 8000, actions=1)]
        actions = [act(1000, who="agent"), act(5000, "type", who="human", path="/login")]
        result = decide(pages, actions, turns="human_agent")
        self.assertEqual(texts(result)[0], "The human typed on a sign-in page (/login).")


class OrderTest(unittest.TestCase):
    def test_the_intents_in_the_order_their_rules_are_tried(self):
        self.assertEqual(intent.keys(), ("shopping", "quick_visit", "collecting", "comparing", "login", "browsing"))
        self.assertEqual(set(RULES["names"]), set(intent.keys()))

    def test_shopping_comes_before_a_quick_visit(self):
        self.assertEqual(decide([page("/cart", duration_ms=1000)])["key"], "shopping")

    def test_shopping_comes_before_collecting(self):
        pages = opened([f"/flowers/{i}" for i in range(24)] + ["/cart"], step_ms=3000)
        self.assertEqual(decide(pages)["key"], "shopping")

    def test_collecting_many_pages_comes_before_comparing(self):
        # a crawler that searched once is collecting, not comparing
        pages = opened(["/search?q=roses"] + [f"/flowers/{i}" for i in range(20)], step_ms=3000)
        self.assertEqual(decide(pages)["key"], "collecting")

    def test_a_quick_visit_comes_before_login(self):
        self.assertEqual(decide([page("/login", duration_ms=2000, actions=1)], [act(500, "type", path="/login")])["key"],
                         "quick_visit")

    def test_shopping_and_comparing_come_before_login(self):
        pages = [page("/login", 0, 6000, actions=1), page("/cart", 6000, 4000)]
        self.assertEqual(decide(pages, [act(1000, "type", path="/login")])["key"], "shopping")
        pages = [page("/login", 0, 6000, actions=1), page("/search?q=roses", 6000, 4000)]
        self.assertEqual(decide(pages, [act(1000, "type", path="/login")])["key"], "comparing")


class WhoTest(unittest.TestCase):
    def test_in_a_human_and_agent_session_each_step_says_who_took_it(self):
        # Muse picks the flowers and goes to checkout; the person takes over, pays and places the order: a step is
        # whoever opened its page (the action that led there), not whoever acted on it afterwards
        pages = [page("/", 0, 4000, actions=1, who="agent"), page("/cart", 4000, 6000, actions=1, who="agent"),
                 page("/checkout", 10000, 20000, actions=5, who="human"), page("/checkout/success", 30000, 4000)]
        actions = [act(1000), act(5000), act(12000, "type", "human"), act(29000, "click", "human")]
        result = decide(pages, actions, turns="human_agent")
        self.assertEqual(result["key"], "shopping")
        self.assertEqual(texts(result), ["The agent opened the cart (/cart).",
                                         "The agent reached checkout (/checkout).",
                                         "The human opened the order confirmation page (/checkout/success)."])

    def test_the_last_step_says_what_did_not_follow_as_in_any_session(self):
        pages = [page("/cart", 0, 6000, actions=2, who="agent"), page("/checkout", 6000, 3000)]
        result = decide(pages, [act(1000), act(5000)], turns="human_agent")
        self.assertEqual(texts(result), ["The agent opened the cart (/cart).",
                                         "The agent reached checkout (/checkout). Didn't open the order confirmation page."])

    def test_each_actor_says_how_often_it_searched(self):
        pages = [page("/", 0, 3000), page("/search?q=a", 3000, 3000), page("/search?q=b", 6000, 3000),
                 page("/search?q=c", 9000, 3000)]
        actions = [act(2000), act(5000), act(8000, "click", "human")]
        result = decide(pages, actions, turns="human_agent")
        self.assertEqual(texts(result), ["The agent searched the site 2 times.", "The human searched the site once."])

    def test_a_step_nobody_can_be_told_from_says_so(self):
        result = decide([page("/", 0, 3000), page("/cart", 3000, 3000)], [act(2000, "click", "unsure")],
                        turns="human_agent")
        self.assertEqual(texts(result), ["Someone opened the cart (/cart). Didn't reach checkout."])

    def test_a_page_nobody_acted_on_is_the_one_whose_action_led_there(self):
        pages = [page("/product/rose", 0, 5000, actions=1, who="human"), page("/cart", 5000, 3000)]
        result = decide(pages, [act(4000, "click", "human")], turns="human_agent")
        self.assertEqual(texts(result), ["The human opened the cart (/cart). Didn't reach checkout."])


class DataFileTest(unittest.TestCase):
    def test_the_thresholds_come_from_the_data_file(self):
        rules = copy.deepcopy(RULES)
        rules["thresholds"]["product_pages"] = 2
        self.assertEqual(decide(opened(["/", "/product/rose", "/product/tulip"]), rules=rules)["key"], "comparing")
        rules["thresholds"]["quick_visit_stay_s"] = 1
        self.assertEqual(decide([page("/", duration_ms=2000)], rules=rules)["key"], "collecting")

    def test_a_name_comes_from_the_data_file(self):
        rules = copy.deepcopy(RULES)
        rules["names"]["comparing"] = "Researching products"
        result = decide(opened(["/", "/search?q=roses"]), rules=rules)
        self.assertEqual((result["key"], result["label"]), ("comparing", "Researching products"))
        self.assertEqual(intent.named("quick_visit"), {"key": "quick_visit", "label": "Quick visit"})


if __name__ == "__main__":
    unittest.main()
