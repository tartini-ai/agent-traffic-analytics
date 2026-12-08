"""agentcake/intent.py: what a likely intent's reasons say and rest on.

    python3 -I -m unittest discover -s tests -p test_intent_reasons.py -v

A reason names a page by its path, never its query (an order number, a sign-in token), its fragment, or the host and
sign-in of an address no parser takes, and any address Pages visited keeps gives an intent. In a Human + agent session
every actor that took a step is named (someone nobody can tell apart only for a step, a search or a product page no
actor took), each page is credited to an action in its own tab (another tab's only for a tab's first page) in the order
they happened, to the fraction of a millisecond, and a reason that rests on a guessed page type says so: a step it
names, or the next one it says was not reached. A session stays as long as it lasts, not only as long as its pages
were open.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_intent import RULES, act, decide, opened, page, texts  # noqa: E402

SHOP_GUESS = RULES["words"]["guessed"]["shop"]


def in_tab(item, tab):
    return {**item, "tab": tab}


class PathTest(unittest.TestCase):
    def test_a_shop_page_is_said_by_its_path_never_its_query(self):
        result = decide(opened(["/", "/checkout?q=private+term&token=abc"]))
        self.assertEqual(texts(result), ["Reached checkout (/checkout). Didn't open the order confirmation page."])

    def test_the_order_page_is_said_without_its_order_number(self):
        result = decide(opened(["/", "/cart", "/checkout", "/checkout/success?order=BS-1#receipt"]))
        self.assertEqual(texts(result), ["Opened the order confirmation page (/checkout/success)."])

    def test_a_sign_in_page_is_said_without_its_query(self):
        address = "/login?token=abc&next=/account"
        result = decide([page("/", 0, 4000), page(address, 4000, 8000, actions=1)], [act(5000, "type", path=address)])
        self.assertEqual(texts(result)[0], "Typed on a sign-in page (/login).")

    def test_a_path_that_starts_with_two_slashes_is_still_a_path(self):
        result = decide(opened(["/", "//checkout"]))
        self.assertEqual((result["key"], texts(result)[0]),
                         ("shopping", "Reached checkout (//checkout). Didn't open the order confirmation page."))

    def test_an_address_no_parser_takes_still_gives_an_intent(self):
        result = decide(opened(["/", "//[x", "/search?[=1"]))
        self.assertEqual((result["key"], texts(result)), ("collecting", ["Opened 3 pages without using them."]))

    def test_a_full_address_no_parser_takes_is_said_by_its_path_alone(self):
        # Pages visited keeps such an address as it came: its sign-in and its host stay out of the reason
        result = decide(opened(["/", "https://user:secret@[bad/checkout?q=x"]))
        self.assertEqual(texts(result), ["Reached checkout (/checkout). Didn't open the order confirmation page."])


class EveryActorTest(unittest.TestCase):
    def test_each_actor_who_opened_a_shop_step_is_named(self):
        pages = [page("/", 0, 2000), page("/cart", 2000, 2000), page("/", 4000, 2000), page("/cart", 6000, 2000),
                 page("/checkout", 8000, 2000)]
        actions = [act(1000), act(5000, "click", "human"), act(7000, "click", "human")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The agent opened the cart (/cart).", "The human opened the cart (/cart).",
                          "The human reached checkout (/checkout). Didn't open the order confirmation page."])

    def test_each_actor_who_ran_the_same_search_is_named(self):
        pages = [page("/", 0, 2000), page("/search?q=roses", 2000, 2000), page("/", 4000, 2000),
                 page("/search?q=roses", 6000, 2000)]
        actions = [act(1000), act(3000), act(5000, "click", "human")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The agent searched the site once.", "The human searched the site once."])

    def test_each_actor_counts_the_product_pages_it_opened(self):
        pages = [page("/", 0, 2000), page("/product/a", 2000, 2000), page("/product/a", 4000, 2000),
                 page("/product/b", 6000, 2000), page("/product/c", 8000, 2000)]
        actions = [act(1000), act(3000, "click", "human"), act(5000, "click", "human"), act(7000, "click", "human")]
        result = decide(pages, actions, turns="human_agent")
        self.assertEqual((result["key"], texts(result)), ("comparing", ["The agent opened 1 product page.",
                                                                        "The human opened 3 different product pages."]))

    def test_everyone_who_typed_on_a_sign_in_page_is_named(self):
        pages = [page("/", 0, 4000, actions=1), page("/login", 4000, 8000, actions=2)]
        actions = [act(1000), act(5000, "type", path="/login"), act(9000, "type", "human", path="/login")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The agent typed on a sign-in page (/login).", "The human typed on a sign-in page (/login).",
                          RULES["words"]["guessed"]["login"]])

    def test_someone_nobody_can_tell_is_said_only_for_a_step_no_actor_took(self):
        # the person opens the order page; it opens again after an action nobody can tell apart
        pages = [page("/checkout", 0, 2000), page("/checkout/success", 2000, 2000),
                 page("/checkout/success", 4000, 2000)]
        actions = [act(1000, "click", "human"), act(3000, "click", "unsure")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The human reached checkout (/checkout).",
                          "The human opened the order confirmation page (/checkout/success)."])
        actions = [act(1000, "type", "unsure", path="/login"), act(2000, "type", "agent", path="/login")]
        self.assertEqual(texts(decide([page("/login", 0, 3000)], actions, turns="human_agent"))[:-1],
                         ["The agent typed on a sign-in page (/login)."])

    def test_someone_is_not_counted_for_a_search_or_a_product_page_an_actor_opened(self):
        # the agent searches; the same results page opens again after an action nobody can tell apart
        pages = [page("/", 0, 2000), page("/search?q=roses", 2000, 2000), page("/", 4000, 2000),
                 page("/search?q=roses", 6000, 2000)]
        actions = [act(1000), act(5000, "click", "unsure")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")), ["The agent searched the site once."])
        pages = [page("/product/a", 0, 2000), page("/product/b", 2000, 2000), page("/product/c", 4000, 2000),
                 page("/product/a", 6000, 2000)]
        actions = [act(1000), act(3000), act(5000, "click", "unsure")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The agent opened 3 different product pages."])

    def test_in_a_session_of_one_actor_the_first_typing_is_enough(self):
        actions = [act(5000, "type", path="/login"), act(9000, "type", path="/login")]
        result = decide([page("/", 0, 4000), page("/login", 4000, 8000, actions=2)], actions)
        self.assertEqual(texts(result)[:1], ["Typed on a sign-in page (/login)."])


class TabTest(unittest.TestCase):
    def test_a_page_is_credited_to_an_action_in_its_own_tab(self):
        # the agent clicks Checkout in tab a; while it loads, the person scrolls in tab b
        pages = [in_tab(page("/cart", 0, 3000), "a"), in_tab(page("/", 500, 6000), "b"),
                 in_tab(page("/checkout", 3000, 4000), "a")]
        actions = [in_tab(act(2000), "a"), in_tab(act(2500, "scroll", "human"), "b")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent"))[-1],
                         "The agent reached checkout (/checkout). Didn't open the order confirmation page.")

    def test_a_tabs_first_page_is_credited_to_the_click_before_it_in_another_tab(self):
        # the agent clicks a link that opens the cart in a new tab, where the person then clicks
        pages = [in_tab(page("/", 0, 3000), "a"), in_tab(page("/cart", 2000, 4000), "b")]
        actions = [in_tab(act(1000), "a"), in_tab(act(3000, "click", "human"), "b")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The agent opened the cart (/cart). Didn't reach checkout."])

    def test_a_page_no_action_came_before_takes_the_first_one_after_it_in_its_tab(self):
        pages = [in_tab(page("/cart", 0, 4000), "b"), in_tab(page("/", 500, 3000), "a")]
        actions = [in_tab(act(1000), "a"), in_tab(act(3000, "click", "human"), "b")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The human opened the cart (/cart). Didn't reach checkout."])

    def test_a_later_page_no_action_in_its_tab_came_before_takes_the_first_one_after_it(self):
        # tab a's second page opens before anyone acted in tab a: a scroll in tab b opens no page in tab a
        pages = [in_tab(page("/", 0, 3000), "a"), in_tab(page("/", 500, 5500), "b"),
                 in_tab(page("/checkout", 3000, 3000), "a")]
        actions = [in_tab(act(1000, "scroll"), "b"), in_tab(act(4000, "click", "human"), "a")]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The human reached checkout (/checkout). Didn't open the order confirmation page."])

    def test_an_action_a_moment_after_a_page_opened_did_not_open_it(self):
        # in one millisecond: the page opened at 2000.1 ms, the person clicked at 2000.4 ms (t: the unrounded time)
        pages = [page("/", 0, 2000), {**page("/checkout", 2000, 3000), "t": 2000.1}]
        actions = [{**act(1900), "t": 1900.0}, {**act(2000, "click", "human"), "t": 2000.4}]
        self.assertEqual(texts(decide(pages, actions, turns="human_agent")),
                         ["The agent reached checkout (/checkout). Didn't open the order confirmation page."])


class StayTest(unittest.TestCase):
    def test_the_stay_is_the_whole_session_not_only_its_pages(self):
        # the recording began six seconds before its one page opened
        self.assertEqual(decide([page("/", 6000, 1000)], [act(6500)], length_ms=7000)["key"], "browsing")

    def test_an_idle_page_is_said_with_the_whole_stay(self):
        result = decide([page("/", 2500, 500)], length_ms=3000)
        self.assertEqual((result["key"], texts(result)),
                         ("collecting", ["Opened one page and left after 3 seconds without using it."]))


class GuessTest(unittest.TestCase):
    def test_a_reason_that_rests_on_a_guessed_step_says_so(self):
        # the shop names its checkout /pay and leaves out its order page, which is /receipt/7
        result = decide(opened(["/basket", "/pay", "/receipt/7"]), parts={"checkout": ("/pay",)})
        self.assertEqual(texts(result), ["Reached checkout (/pay). Didn't open the order confirmation page.", SHOP_GUESS])
        self.assertTrue(result["guessed"])

    def test_a_reason_that_rests_only_on_named_steps_is_not_marked(self):
        result = decide(opened(["/basket", "/pay"]), parts={"checkout": ("/pay",), "order": ("/receipt",)})
        self.assertEqual(texts(result), ["Reached checkout (/pay). Didn't open the order confirmation page."])
        self.assertFalse(result["guessed"])

    def test_a_reason_rests_on_the_next_step_it_says_was_not_reached_not_on_later_ones(self):
        # "Didn't reach checkout" says nothing of the order page, which the settings leave out
        result = decide(opened(["/", "/cart"]), parts={"cart": ("/cart",), "checkout": ("/checkout",)})
        self.assertEqual(texts(result), ["Opened the cart (/cart). Didn't reach checkout."])
        self.assertFalse(result["guessed"])

    def test_in_a_human_and_agent_session_every_step_named_counts(self):
        pages = [page("/basket", 0, 3000), page("/pay", 3000, 3000)]
        actions = [act(1000), act(2000)]
        result = decide(pages, actions, turns="human_agent", parts={"checkout": ("/pay",), "order": ("/receipt",)})
        self.assertEqual(texts(result)[-1], SHOP_GUESS, "the cart it names was guessed")


if __name__ == "__main__":
    unittest.main()
