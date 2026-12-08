"""Fetch a web page a user linked to, safely.

Used by "Add from job link". The URL comes from the user, so:
- only http(s) on the standard ports, no user:password@ in the URL;
- every hop (including each redirect) must resolve to a public address, and the
  connection goes to that checked address (see app/core/netguard.py);
- size, time and redirect limits, so a hostile page can't tie up the server.
"""

import gzip
import http.client
import re
import socket
import ssl
import time
import zlib
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from app.core.netguard import BlockedAddressError, resolve_public

MAX_BYTES = 2_000_000
TIMEOUT = 8  # seconds per network operation
DEADLINE = 15  # seconds for the whole fetch, redirects included
MAX_REDIRECTS = 5
USER_AGENT = "Mozilla/5.0 (compatible; CareerPilot/2.3; job link preview)"
_TEXT_TYPES = ("text/html", "application/xhtml+xml", "application/json", "application/ld+json", "text/plain")


class FetchError(Exception):
    """The page could not be fetched; the message is safe to show to the user."""


@dataclass
class Page:
    url: str  # after redirects
    content_type: str
    text: str


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, address: str, port: int) -> None:
        super().__init__(host, port, timeout=TIMEOUT)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to a pre-checked address; the certificate is still verified against the host name."""

    def __init__(self, host: str, address: str, port: int) -> None:
        super().__init__(host, port, timeout=TIMEOUT, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)  # type: ignore[attr-defined]


def _read_body(response: http.client.HTTPResponse) -> bytes:
    raw = response.read(MAX_BYTES + 1)[:MAX_BYTES]
    encoding = (response.getheader("Content-Encoding") or "").lower()
    if encoding in ("gzip", "x-gzip", "deflate"):
        # Bounded decompression: a tiny "zip bomb" can't expand past MAX_BYTES.
        wbits = 16 + zlib.MAX_WBITS if "gzip" in encoding else zlib.MAX_WBITS
        try:
            return zlib.decompressobj(wbits).decompress(raw, MAX_BYTES)
        except (zlib.error, gzip.BadGzipFile):
            raise FetchError("The page could not be decoded") from None
    return raw


def _charset(content_type: str, body: bytes) -> str:
    match = re.search(r"charset=([\w-]+)", content_type, re.I) or re.search(
        rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I
    )
    if match:
        name = match.group(1)
        name = name.decode("ascii", "ignore") if isinstance(name, bytes) else name
        try:
            "".encode(name)
            return name
        except LookupError:
            pass
    return "utf-8"


def fetch_page(url: str, accept: str = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5") -> Page:
    started = time.monotonic()
    for _ in range(MAX_REDIRECTS + 1):
        if time.monotonic() - started > DEADLINE:
            raise FetchError("The site took too long to answer")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise FetchError("Only http and https links can be read")
        if parts.username or parts.password:
            raise FetchError("Links with a username or password can't be read")
        try:
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            raise FetchError("That link has an invalid port") from None
        if port not in (80, 443):
            raise FetchError("Only links on the standard web ports can be read")
        try:
            address = resolve_public(parts.hostname, port)
        except BlockedAddressError as exc:
            raise FetchError(str(exc)) from None

        cls = _PinnedHTTPSConnection if parts.scheme == "https" else _PinnedHTTPConnection
        connection = cls(parts.hostname, address, port)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        try:
            connection.request(
                "GET",
                target,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": accept,
                    "Accept-Language": "en-IN,en;q=0.9",
                    "Accept-Encoding": "gzip",
                },
            )
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FetchError("The site redirected nowhere")
                url = urljoin(url, location)
                continue
            if response.status in (401, 403, 429, 999):  # 999: LinkedIn's "no bots"
                raise FetchError("The site didn't let CareerPilot read this page")
            if response.status >= 400:
                raise FetchError(f"The page answered with an error (HTTP {response.status})")
            content_type = response.getheader("Content-Type") or ""
            if content_type and not content_type.lower().startswith(_TEXT_TYPES):
                raise FetchError("That link isn't a web page")
            body = _read_body(response)
        except (OSError, http.client.HTTPException) as exc:
            if isinstance(exc, ssl.SSLCertVerificationError):
                raise FetchError("The site's security certificate is invalid") from None
            raise FetchError("Could not reach the site") from None
        finally:
            connection.close()
        return Page(
            url=url, content_type=content_type, text=body.decode(_charset(content_type, body), "replace")
        )
    raise FetchError("The link redirected too many times")
