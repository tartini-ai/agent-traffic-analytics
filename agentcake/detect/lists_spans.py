"""How the lists read the address blocks of their ranges (ip_ranges.json) when serve loads them:

    network_span(block) -> (IP version, first address, last address) of a block, as ipaddress.ip_network(block) gives

Apart from lists_ranges.py, which downloads the published ranges and converts them when the lists are built: the
process that serves the pages loads this module and never that one (tests/test_updates_child.py).
"""
import ipaddress
import socket

IPV4, IPV6 = ipaddress.IPv4Address(0).version, ipaddress.IPv6Address(0).version
# IP version -> (socket family, address bits): network_span() reads a block without ipaddress
FAMILIES = {IPV4: (socket.AF_INET, ipaddress.IPV4LENGTH), IPV6: (socket.AF_INET6, ipaddress.IPV6LENGTH)}


def network_span(block):
    """(IP version, first address, last address as integers) of a network block: what ipaddress.ip_network(block)
    gives. A block written the way ipaddress writes one ("<address>/<prefix>", no host bits) is read with inet_pton,
    several times faster, which counts with over 20,000 blocks in a release; any other spelling goes to ipaddress
    itself, so the result and the errors stay its own."""
    span = _written_span(block) if isinstance(block, str) else None
    if span is None:
        network = ipaddress.ip_network(block)
        span = network.version, int(network.network_address), int(network.broadcast_address)
    return span


def _written_span(block):
    """network_span() of a block in ipaddress's own spelling, or None for anything else."""
    text, _, prefix = block.partition("/")
    version = IPV6 if ":" in text else IPV4
    family, bits = FAMILIES[version]
    try:
        packed = socket.inet_pton(family, text)
    except OSError:
        return None
    if not (prefix.isascii() and prefix.isdigit()) or str(int(prefix)) != prefix or int(prefix) > bits:
        return None
    if socket.inet_ntop(family, packed) != text:
        return None
    first, host = int.from_bytes(packed, "big"), (1 << (bits - int(prefix))) - 1
    return None if first & host else (version, first, first | host)
