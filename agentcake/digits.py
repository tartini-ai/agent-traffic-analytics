"""A number written in decimal digits by someone else (in a header, a query, a log line or a command's argument), read
without trusting its length or its script.

int() refuses a string of more digits than sys.get_int_max_str_digits() (4,300 since Python 3.11) with ValueError, so a
number anyone can send must not reach it unread. It also reads other scripts' digits (int("٣") is 3) and underscores
(int("1_000") is 1000), and str.isdigit() passes superscripts that int() refuses ("²", which a header read as Latin-1
can hold). A protocol's number is ASCII 0-9 only (1*DIGIT, RFC 5234 B.1). value() reads one as text first: the zeros
before its first other digit are dropped (00005 is 5, as HTTP reads a Content-Length), a number of more digits than
the bound has is over it without int(), and int() reads only what fits.

    DIGITS             one or more ASCII digits, for re's fullmatch: a caller that answers "not a number" apart from
                       "too large" checks it first
    value(text, most)  the number text names, or None when text is not ASCII digits or names more than most
"""
import re

DIGITS = re.compile("[0-9]+")  # protocol: 1*DIGIT (RFC 5234 B.1), ASCII digits only


def value(text, most):
    """The number the ASCII digits text names, or None for any other text (or no text) and for a number over most."""
    if not isinstance(text, str) or not DIGITS.fullmatch(text):
        return None
    significant = text.lstrip("0") or "0"
    if len(significant) > len(str(most)):
        return None
    number = int(significant)
    return number if number <= most else None
