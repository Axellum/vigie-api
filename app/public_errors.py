"""What an error message may say in a public answer: no request, no position, no host of a private network.

An error of a source reaches everybody: ``last_error`` of ``GET /v1/health`` and ``GET /v1/providers``, the hours and the month of
a source (``GET /v1/providers/{id}/history``, ``/v1/providers/month``), ``GET /v1/scheduler/status``, and the ``detail`` of a 503.
The exceptions of ``httpx`` carry the whole URL asked: the query holds the position of a client (``lat=48.85&lon=2.35``), and the host
can be one of a private network (the Météo-France gateway, a self-hosted Open-Meteo). ``public_error`` keeps what tells what happened,
the type of the error and the HTTP status (``HTTPStatusError: Server error '503 Service Unavailable' for url ...``), and leaves out:

* the path, the query and the port of every URL; its host stays only when it is a public name (``https://api.open-meteo.com``),
  else ``[internal host]``: an address, a name without a dot (a container), a name of a private network (``.lan``, ``.internal``,
  ``.home.arpa``…), or the host of an address given to the API (a ``VIGIE_..._URL`` variable: the gateway, a self-hosted instance);
* an address or a ``host:port`` written outside a URL;
* a position: two numbers side by side (``48.85,2.35``) or one named as a latitude or a longitude (``lat=48.85``), as in
  ``kept.POSITION_KEY``;
* the line of ``httpx`` that points to the documentation of the status.

The logs of the instance are not public and keep the whole message.
"""

from __future__ import annotations

import os
import re
from typing import Annotated, Optional
from urllib.parse import urlsplit

from pydantic import AfterValidator

INTERNAL_HOST = "[internal host]"
ADDRESS = "[address]"
POSITION = "[position]"

_MORE_INFORMATION = re.compile(r"\s*For more information check:\s*\S+", re.IGNORECASE)
_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>()\[\]{}]*(?:\[[0-9a-fA-F:.]+\][^\s'\"<>(){}]*)?")
_IPV6 = re.compile(r"\[[0-9a-fA-F:.]*:[0-9a-fA-F:.]*\](?::\d+)?")
_IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?(?![\d.])")
_HOST_PORT = re.compile(r"\b[a-zA-Z][a-zA-Z0-9-]*(?:\.[a-zA-Z0-9-]+)*:\d{2,5}\b")
# The same as ``kept.POSITION_KEY``: a number as the code writes a coordinate, two of them side by side, or one named as a position.
_NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
_POSITION = re.compile(
    rf"{_NUMBER}\s*[,;]\s*{_NUMBER}|\b(?:lat|latitude|lon|lng|longitude)\s*[=:]\s*{_NUMBER}", re.IGNORECASE
)
_PRIVATE_SUFFIXES = (
    ".local", ".lan", ".internal", ".intranet", ".home", ".home.arpa", ".localdomain", ".localhost", ".corp", ".private",
    ".docker", ".test", ".invalid", ".ts.net",
)


def _configured_hosts() -> set[str]:
    """The hosts of the addresses given to the API (``VIGIE_..._URL``: the gateway, a self-hosted Open-Meteo): never published."""
    hosts: set[str] = set()
    for name, value in os.environ.items():
        if name.startswith("VIGIE_") and "URL" in name and value:
            for part in re.split(r"[\s,;]+", value):
                host = urlsplit(part.strip()).hostname if "://" in part else None
                if host:
                    hosts.add(host.lower())
    return hosts


def _public_host(host: Optional[str], configured: set[str]) -> bool:
    """Whether ``host`` is a public name that may be shown (not an address, a container, a private network or a configured host)."""
    if not host or ":" in host or "." not in host:
        return False
    host = host.lower().rstrip(".")
    if host in configured or host == "localhost" or host.endswith(_PRIVATE_SUFFIXES):
        return False
    labels = host.split(".")
    return labels[-1].isalpha() and len(labels[-1]) >= 2


def public_error(text: Optional[str]) -> Optional[str]:
    """``text`` as it may be published: the type of the error and its HTTP status, no request, position or private host."""
    if not text:
        return text
    configured = _configured_hosts()

    def url(match: re.Match[str]) -> str:
        found = match.group(0)
        try:
            parts = urlsplit(found)
            host = parts.hostname
        except ValueError:
            return INTERNAL_HOST
        return f"{parts.scheme}://{host}" if _public_host(host, configured) else INTERNAL_HOST

    text = _MORE_INFORMATION.sub("", text)
    text = _URL.sub(url, text)
    text = _IPV6.sub(ADDRESS, text)
    text = _IPV4.sub(ADDRESS, text)
    text = _POSITION.sub(POSITION, text)  # before the names with a port: ``ensemble:48.85,2.35`` is a position, not a host
    text = _HOST_PORT.sub(INTERNAL_HOST, text)
    return text


# A field of a public answer that holds an error message: cleaned when the answer is made, whatever wrote it (a row of the hours
# of a source written before this cleaning existed, too).
PublicErrorText = Annotated[Optional[str], AfterValidator(public_error)]
