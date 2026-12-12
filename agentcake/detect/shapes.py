"""The shapes of recorded values as the judge's readers take them.

Collect keeps whatever an upload held (any object with a time: upload.py), and cake.js copies what the browser
reports, which a page's own script can redefine (navigator.languages as a number, say). So a reader takes a value of
another shape than cake.js sends as not recorded, never as an error that stops the judgement.

    object_of(value) -> the value when it is an object, else {}
    list_of(value) -> the value when it is a list, else []
    is_finite(value) -> whether it is a number a float holds: not true or false, not NaN or infinite, and not an
                        integer too large for a float
    count(value) -> the value when is_finite(), else 0
    is_measure(value) -> is_finite() and at most MAX_SAFE_INTEGER either way (upload.py): a place, a size or a count as
                         a JavaScript number holds it, whose sums and differences a float holds too
    distinct(values) -> the values in their first order, each once (==); its callers pass text, and numbers
                        is_measure() takes
"""
import math

from agentcake.upload import MAX_SAFE_INTEGER


def object_of(value):
    return value if isinstance(value, dict) else {}


def list_of(value):
    return value if isinstance(value, list) else []


def is_finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer too large for a float
        return False


def count(value):
    return value if is_finite(value) else 0


def is_measure(value):
    return is_finite(value) and abs(value) <= MAX_SAFE_INTEGER


def distinct(values):
    out, seen = [], set()
    for value in values:
        try:
            if value in seen:
                continue
            seen.add(value)
        except TypeError:  # unhashable
            if value in out:
                continue
        out.append(value)
    return out
