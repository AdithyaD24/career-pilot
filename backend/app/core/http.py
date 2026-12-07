"""Tiny JSON-over-HTTP client on the standard library (no extra dependency).

Used to call Google (OAuth, Gmail) and Ollama. Tests replace `request_json`.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class HttpError(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


def request_json(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    form: dict[str, str] | None = None,
    json_body: Any = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20,
) -> Any:
    """Send a request and decode the JSON reply. Raises HttpError (4xx/5xx) or OSError (network)."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    data = None
    all_headers = {"Accept": "application/json", **(headers or {})}
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        all_headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif json_body is not None:
        data = json.dumps(json_body).encode()
        all_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=all_headers, method=method)  # noqa: S310 (https/http only)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:  # noqa: S310
            body = response.read().decode()
    except urllib.error.HTTPError as exc:
        raise HttpError(exc.code, exc.read().decode(errors="replace")) from None
    return json.loads(body) if body else None
