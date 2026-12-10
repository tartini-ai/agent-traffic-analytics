"""How long a client may take to send its request to a listener of server.py, and to take its answer: a client that
sent a byte now and then (slowloris) used to hold a thread, and its connection, for as long as it liked.

A request's line and headers are due within header_s of when they began to be read, and its body within body_idle_s of
when its reading began, plus a second for every body_min_rate_bytes_per_s bytes it has sent since; no read waits longer
than wait_s, and the client must take each answer within wait_s (data/listener.json says where each number comes from).
Deadline is the reading end of a connection, read against those deadlines; Sender is its writing end. Both raise
TooSlow for a client too slow, which the listener drops without an answer or a line in the log. Deadlines is the part
of every listener's handler (server.LocalHandler, which the others subclass) that puts them in place and sets each
request's deadlines: a body read other than with read_body would be read under its headers' deadline.
"""
import io
from time import monotonic

from agentcake.datafiles import load


class TooSlow(TimeoutError):
    """A client too slow to send its request or to take its answer. A TimeoutError, so that http.server drops one too
    slow with its request line or headers as it drops any read that timed out; a class of its own, so that the listener
    does not take a view's own timeout (a call that waited too long on something else) for the client's."""


class Deadline(io.RawIOBase):
    """The reading end of a connection, read against the request's deadline: each read waits no longer than what is
    left of it, nor than wait_s, and one due past it, or whose wait runs out, raises TooSlow. begin(seconds) sets a fixed
    deadline (a request's line and headers); begin(seconds, rate) one that moves a second later for every rate bytes
    read since it began (a body: a slow but steady client is read whole, one that sends a byte now and then is not)."""

    def __init__(self, connection, wait_s):
        super().__init__()
        self.connection, self.wait_s = connection, wait_s
        self.until, self.rate, self.read_since = None, None, 0

    def readable(self):
        return True

    def begin(self, seconds, rate=None):
        self.until, self.rate, self.read_since = monotonic() + seconds, rate, 0

    def readinto(self, buffer):
        left = self.wait_s
        if self.until is not None:
            left = self.until + (self.read_since / self.rate if self.rate else 0) - monotonic()
            if left <= 0:
                raise TooSlow("the request did not arrive in time")
        self.connection.settimeout(min(left, self.wait_s))
        try:
            read = self.connection.recv_into(buffer)
        except TimeoutError as waited:
            raise TooSlow(*waited.args) from waited
        finally:
            self.connection.settimeout(self.wait_s)
        self.read_since += read
        return read


class Sender(io.BufferedIOBase):
    """The writing end of a connection: each answer goes out in one sendall, which the connection's timeout (wait_s)
    bounds as a whole, so the client must take it within wait_s or the write raises TooSlow. A client gone stays a
    ConnectionError. (http.server's own writing end, socketserver's _SocketWriter, writes the same way.)"""

    def __init__(self, connection):
        super().__init__()
        self.connection = connection

    def writable(self):
        return True

    def write(self, data):
        try:
            self.connection.sendall(data)
        except TimeoutError as waited:
            raise TooSlow(*waited.args) from waited
        with memoryview(data) as view:
            return view.nbytes

    def fileno(self):
        return self.connection.fileno()


class Deadlines:
    """For a BaseHTTPRequestHandler, before it among the bases: the connection's two ends a Deadline and a Sender, and
    each request's line and headers, then its body (read_body), read against their deadlines."""

    def setup(self):
        """The connection, no wait on it longer than wait_s, its requests read through a Deadline and its answers
        written through a Sender, so that a client too slow either way raises TooSlow."""
        wait_s = load("data/listener.json")["wait_s"]
        self.timeout = wait_s  # StreamRequestHandler.setup sets it on the connection: each read and each answer
        super().setup()
        self.rfile.close()  # the files http.server made, replaced
        self.wfile.close()
        self.reader = Deadline(self.connection, wait_s)
        self.rfile, self.wfile = io.BufferedReader(self.reader), Sender(self.connection)

    def handle_one_request(self):
        """One request, its line and headers due within header_s (TooSlow, a TimeoutError, which http.server answers
        by dropping the connection without a word)."""
        self.reader.begin(load("data/listener.json")["header_s"])
        super().handle_one_request()

    def read_body(self, n):
        """The request's body, n bytes, due within body_idle_s and then at body_min_rate_bytes_per_s."""
        limits = load("data/listener.json")
        self.reader.begin(limits["body_idle_s"], limits["body_min_rate_bytes_per_s"])
        return self.rfile.read(n)
