"""The bounded-time tests' measures: a step that reads what anyone can send (a page's report, a request, a log line)
is given an input far longer than a real one and must return within LONG_INPUT_S. Each such test is named
test_..._bounded_time_on_long_input; it takes milliseconds when the step reads a bounded part, or reads in one pass.
"""
import time

LONG_INPUT_S = 2.0  # the most one step may take on a long input
LONG_CHARS = 1 << 19  # characters in a long input: far more than a real field, less than a page's largest record


def seconds(function, *args):
    """(function(*args), the seconds it took)."""
    start = time.perf_counter()
    result = function(*args)
    return result, time.perf_counter() - start


def repeated(text, chars=LONG_CHARS):
    """text over and over, cut to chars characters."""
    return (text * (chars // len(text) + 1))[:chars]
