"""Connect only to the public internet when a *user* chooses the address.

"Add from job link" fetches a URL the user pasted, and IMAP sync connects to a
mail server the user named. Without care, either could be pointed at
http://169.254.169.254 (cloud metadata), localhost or the private network the
server runs in (server-side request forgery, SSRF).

resolve_public() resolves the host name once, refuses it unless *every* address
is public, and returns the address to connect to. Callers then connect to that
exact IP (not the name again), so a DNS answer that changes between the check
and the connection ("DNS rebinding") can't sneak past the check.
"""

import ipaddress
import re
import socket

# A host name made of letters, digits and hyphens, with at least one dot (no bare "localhost").
_HOSTNAME = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$", re.I)


class BlockedAddressError(Exception):
    """The host is not on the public internet, or could not be resolved."""


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is loopback in disguise
    return ip.is_global and not ip.is_multicast


def resolve_public(host: str, port: int) -> str:
    """Return a public IP address for host, or raise BlockedAddressError."""
    host = host.strip().rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal = None
    if literal is None and not _HOSTNAME.match(host):
        raise BlockedAddressError(f"{host!r} is not a valid host name")
    try:
        infos = socket.getaddrinfo(host.strip("[]"), port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise BlockedAddressError(f"Could not find {host}") from None
    addresses = [str(info[4][0]) for info in infos]
    if not addresses or not all(is_public_ip(address) for address in addresses):
        raise BlockedAddressError(f"{host} is not a public internet address")
    return addresses[0]
