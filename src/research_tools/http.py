"""Bounded HTTP requests, provider pacing, retry handling and safe PDF fetching."""
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import json
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit

import requests

from .models import ToolError


class ToolFailure(Exception):
    def __init__(self, code, message, source=None, retryable=False):
        self.error = ToolError(code, message, source, retryable)
        super().__init__(message)


class HttpClient:
    # All instances in this process share provider pacing and serialization.
    _lock = threading.Lock()
    _last_request: dict[str, float] = {}

    def __init__(self, *, email=None, timeout=30, retries=2):
        if timeout <= 0 or not 0 <= retries <= 5:
            raise ValueError("timeout must be positive; retries must be between 0 and 5")
        self.email = email
        self.timeout = timeout
        self.retries = retries
        self.session = requests.Session()
        self.session.headers["User-Agent"] = (
            "AIResearchTools/0.1" + (f" (mailto:{email})" if email else "")
        )

    def close(self):
        self.session.close()

    def _pace(self, source):
        interval = {"arxiv": 3.1, "crossref": 1.0}.get(source, 0)
        delay = interval - (time.monotonic() - self._last_request.get(source, 0))
        if delay > 0:
            time.sleep(delay)
        self._last_request[source] = time.monotonic()

    def _retry_delay(self, response, attempt):
        value = response.headers.get("Retry-After", "") if response is not None else ""
        try:
            return max(0, float(value))
        except ValueError:
            try:
                return max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                return min(2 ** attempt, 8)

    @contextmanager
    def response(self, url, *, source, params=None, public_only=False):
        # Serialize requests including response consumption (arXiv asks for one connection).
        with self._lock:
            for attempt in range(self.retries + 1):
                response = None
                try:
                    current = url
                    for redirect in range(6):
                        if public_only:
                            validate_public_url(current)
                        self._pace(source)
                        request_kwargs = {
                            "params": params if redirect == 0 else None,
                            "timeout": (min(self.timeout, 10), self.timeout),
                            "stream": True,
                            "allow_redirects": False,
                        }
                        if source == "searxng":
                            request_kwargs["proxies"] = {"http": None, "https": None}
                        response = self.session.get(current, **request_kwargs)
                        if response.status_code in (301, 302, 303, 307, 308):
                            location = response.headers.get("Location")
                            response.close()
                            if not location or redirect == 5:
                                raise ToolFailure("redirect_error", "Missing or excessive redirects", source)
                            current = urljoin(response.url, location)
                            continue
                        break
                    status = response.status_code
                    if status == 429 or 500 <= status <= 599:
                        delay = self._retry_delay(response, attempt)
                        response.close()
                        # Do not retry sooner than a long provider-requested delay.
                        if attempt < self.retries and delay <= 60:
                            time.sleep(delay)
                            continue
                        raise ToolFailure("rate_limited" if status == 429 else "upstream_error",
                                          f"HTTP {status}; retry later", source, True)
                    if status >= 400:
                        response.close()
                        raise ToolFailure("not_found" if status == 404 else "http_error",
                                          f"HTTP {status} for {current}", source)
                    break
                except requests.RequestException as exc:
                    if response is not None:
                        response.close()
                    if attempt < self.retries and not (source == "searxng" and isinstance(exc, requests.ConnectionError)):
                        time.sleep(min(2 ** attempt, 8))
                        continue
                    raise ToolFailure("network_error", self._friendly_network_error(source, exc), source, True) from exc
            try:
                yield response
            except requests.RequestException as exc:
                # Streaming failures are surfaced; callers can retry the whole operation.
                raise ToolFailure("network_error", self._friendly_network_error(source, exc), source, True) from exc
            finally:
                response.close()

    @staticmethod
    def _friendly_network_error(source: str, exc: requests.RequestException) -> str:
        if source == "searxng":
            if isinstance(exc, requests.Timeout):
                return "Local SearXNG timed out while querying external search engines."
            return "Local SearXNG is not reachable. Start it in Device Compatibility or check its service status."
        label = {"arxiv": "arXiv", "crossref": "Crossref"}.get(source, source or "Remote service")
        if isinstance(exc, requests.Timeout):
            return f"{label} timed out. Check your internet connection or try again."
        if isinstance(exc, requests.ConnectionError):
            return f"Could not connect to {label}. Check your internet connection."
        return f"{label} request failed: {exc}"

    def read(self, url, *, source, params=None, max_bytes=8 * 1024 * 1024):
        with self.response(url, source=source, params=params) as response:
            return read_bounded(response, max_bytes)

    def post_json(self, url, *, source, payload, headers=None, max_bytes=8 * 1024 * 1024):
        """POST JSON with bounded response, provider pacing and retry safeguards."""
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        with self._lock:
            for attempt in range(self.retries + 1):
                response = None
                try:
                    self._pace(source)
                    response = self.session.post(
                        url, json=payload, headers=headers or {},
                        timeout=(min(self.timeout, 10), self.timeout), stream=True,
                    )
                    status = response.status_code
                    if status == 429 or 500 <= status <= 599:
                        delay = self._retry_delay(response, attempt)
                        response.close()
                        if attempt < self.retries and delay <= 60:
                            time.sleep(delay)
                            continue
                        code = "rate_limited" if status == 429 else "upstream_error"
                        raise ToolFailure(code, f"HTTP {status} from {source} provider", source, True)
                    if status >= 400:
                        if status in (401, 403):
                            code = "invalid_api_key"
                        elif status in (432, 433, 434):
                            code = "usage_limit"
                        elif status in (400, 422):
                            code = "invalid_request"
                        else:
                            code = "http_error"
                        raise ToolFailure(code, f"HTTP {status} from {source} provider", source)
                    try:
                        data = json.loads(read_bounded(response, max_bytes))
                    except (ValueError, TypeError) as exc:
                        raise ToolFailure("invalid_response", f"{source} returned invalid JSON", source) from exc
                    if not isinstance(data, dict):
                        raise ToolFailure("invalid_response", f"{source} returned an invalid JSON object", source)
                    return data
                except requests.RequestException as exc:
                    if attempt < self.retries:
                        time.sleep(min(2 ** attempt, 8))
                        continue
                    raise ToolFailure("network_error", str(exc), source, True) from exc
                finally:
                    if response is not None:
                        response.close()
        raise ToolFailure("network_error", f"{source} request failed", source, True)


def read_bounded(response, max_bytes):
    parts = []
    size = 0
    for part in response.iter_content(64 * 1024):
        size += len(part)
        if size > max_bytes:
            raise ToolFailure("too_large", f"Response exceeds {max_bytes} bytes")
        parts.append(part)
    return b"".join(parts)


def validate_public_url(url):
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise ToolFailure("unsafe_url", "Use a public HTTP(S) URL without credentials") from exc
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ToolFailure("unsafe_url", "Use a public HTTP(S) URL without credentials")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if port not in (80, 443):
            raise ToolFailure("unsafe_url", "Only standard HTTP(S) ports are supported")
        addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError) as exc:
        raise ToolFailure("network_error", f"Cannot resolve URL host: {exc}", retryable=True) from exc
    if not addresses or any(not ipaddress.ip_address(addr[4][0]).is_global for addr in addresses):
        raise ToolFailure("unsafe_url", "Private, loopback, and reserved destinations are blocked")
