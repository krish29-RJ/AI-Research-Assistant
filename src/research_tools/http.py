"""Bounded HTTP requests, provider pacing, retry handling and safe PDF fetching."""
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import json
import os
from pathlib import Path
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit

import requests
from urllib3 import PoolManager
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util import connection as urllib3_connection

from .models import ToolError
from .paths import get_data_path

ARXIV_REQUEST_INTERVAL = 3.1


class _PinnedConnectionMixin:
    """Connect only to IP addresses already resolved and approved for this request."""

    def __init__(self, *args, pinned_ips, **kwargs):
        self._pinned_ips = tuple(pinned_ips)
        if not self._pinned_ips:
            raise ValueError("At least one validated destination IP is required")
        super().__init__(*args, **kwargs)

    def _new_conn(self):
        last_error = None
        for address in self._pinned_ips:
            try:
                # The URL hostname remains self.host. HTTPSConnection.connect()
                # therefore still uses it for SNI and certificate verification.
                return urllib3_connection.create_connection(
                    (address, self.port),
                    self.timeout,
                    source_address=self.source_address,
                    socket_options=self.socket_options,
                )
            except socket.timeout as exc:
                last_error = ConnectTimeoutError(
                    self,
                    f"Connection to {self.host} timed out (validated address {address})",
                )
                last_error.__cause__ = exc
            except OSError as exc:
                last_error = NewConnectionError(
                    self,
                    f"Failed to connect to validated address {address}: {exc}",
                )
        if last_error is not None:
            raise last_error
        raise NewConnectionError(self, "No validated destination address was available")


class _PinnedHTTPConnection(_PinnedConnectionMixin, HTTPConnection):
    pass


class _PinnedHTTPSConnection(_PinnedConnectionMixin, HTTPSConnection):
    pass


class _PinnedHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _PinnedHTTPConnection


class _PinnedHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedHTTPSConnection


class _PinnedPoolManager(PoolManager):
    """A one-request pool manager whose connections are pinned to approved IPs."""

    def __init__(self, *, pinned_ips, **kwargs):
        self._pinned_ips = tuple(pinned_ips)
        super().__init__(**kwargs)
        self.pool_classes_by_scheme = dict(self.pool_classes_by_scheme)
        self.pool_classes_by_scheme.update({
            "http": _PinnedHTTPConnectionPool,
            "https": _PinnedHTTPSConnectionPool,
        })

    def _new_pool(self, scheme, host, port, request_context=None):
        context = dict(request_context or self.connection_pool_kw)
        context["pinned_ips"] = self._pinned_ips
        return super()._new_pool(scheme, host, port, request_context=context)


class _PinnedHTTPAdapter(requests.adapters.HTTPAdapter):
    """Requests adapter that keeps the URL hostname while pinning socket IPs."""

    def __init__(self, pinned_ips):
        self._pinned_ips = tuple(pinned_ips)
        if not self._pinned_ips:
            raise ValueError("At least one validated destination IP is required")
        super().__init__(pool_connections=1, pool_maxsize=1, max_retries=0)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        self._pool_connections = connections
        self._pool_maxsize = maxsize
        self._pool_block = block
        self.poolmanager = _PinnedPoolManager(
            pinned_ips=self._pinned_ips,
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            **pool_kwargs,
        )


class ToolFailure(Exception):
    def __init__(self, code, message, source=None, retryable=False):
        self.error = ToolError(code, message, source, retryable)
        super().__init__(message)


class HttpClient:
    # All instances in this process share provider pacing and serialization.
    _lock = threading.Lock()
    _last_request: dict[str, float] = {}

    def __init__(self, *, email=None, timeout=30, retries=2, arxiv_lock_path=None):
        if timeout <= 0 or not 0 <= retries <= 5:
            raise ValueError("timeout must be positive; retries must be between 0 and 5")
        self.email = email
        self.timeout = timeout
        self.retries = retries
        self.arxiv_lock_path = Path(arxiv_lock_path) if arxiv_lock_path else get_data_path(
            "runtime", "arxiv-request.lock"
        )
        self.arxiv_state_path = self.arxiv_lock_path.with_name(
            self.arxiv_lock_path.name + ".state"
        )
        self.session = requests.Session()
        self.session.headers["User-Agent"] = (
            "AIResearchTools/0.1" + (f" (mailto:{email})" if email else "")
        )

    def close(self):
        self.session.close()

    @contextmanager
    def _arxiv_process_lock(self):
        """Serialize app-owned arXiv requests across CLI/API processes."""
        self.arxiv_lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self.arxiv_lock_path.open("a+b") as lock_file:
            # Windows byte-range locks require the target byte to exist. Keep
            # the lock file separate from the timestamp state to avoid resizing
            # a file while Windows holds a byte-range lock on it.
            lock_file.seek(0, os.SEEK_END)
            if lock_file.tell() == 0:
                lock_file.write(b"\0")
                lock_file.flush()

            if os.name == "nt":
                import msvcrt

                while True:
                    try:
                        lock_file.seek(0)
                        msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.05)
                try:
                    with self.arxiv_state_path.open("a+b") as state_file:
                        yield state_file
                finally:
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    with self.arxiv_state_path.open("a+b") as state_file:
                        yield state_file
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _pace(self, source, *, process_lock_file=None):
        interval = ARXIV_REQUEST_INTERVAL if source == "arxiv" else {"crossref": 1.0}.get(source, 0)
        now = time.monotonic()
        last = self._last_request.get(source, 0)
        delays = [interval - (now - last)]

        if source == "arxiv" and process_lock_file is not None:
            process_lock_file.seek(0)
            try:
                stored_at = float(process_lock_file.read().decode("ascii").strip().splitlines()[-1])
            except (ValueError, UnicodeDecodeError, IndexError):
                stored_at = 0.0
            if stored_at > 0:
                remaining = interval - (time.time() - stored_at)
                delays.append(max(0.0, min(interval, remaining)))

        delay = max(delays)
        if delay > 0:
            time.sleep(delay)

        self._last_request[source] = time.monotonic()
        if source == "arxiv" and process_lock_file is not None:
            # Store wall-clock time so independent processes can coordinate;
            # the OS file lock is held for the full request and body read.
            process_lock_file.seek(0)
            process_lock_file.truncate()
            process_lock_file.write(f"{time.time():.6f}".encode("ascii"))
            process_lock_file.flush()

    @staticmethod
    def _explicit_retry_after(response):
        """Return a valid Retry-After value, or None when the server omitted it."""
        if response is None:
            return None
        value = response.headers.get("Retry-After", "").strip()
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None

    def _retry_delay(self, response, attempt):
        explicit = self._explicit_retry_after(response)
        return explicit if explicit is not None else min(2 ** attempt, 8)

    @staticmethod
    def _pinned_adapter_prefix(url):
        # Match Requests' normalized URL (notably IDNA hostnames), so this
        # adapter cannot be bypassed by URL canonicalization during preparation.
        normalized_url = requests.Request("GET", url).prepare().url
        parsed = urlsplit(normalized_url)
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}/"

    def _restore_pinned_adapter(self, prefix, previous_adapter, adapter):
        self.session.mount(prefix, previous_adapter)
        adapter.close()

    @contextmanager
    def response(self, url, *, source, params=None, public_only=False):
        # Serialize requests including response consumption (arXiv asks for one connection).
        with self._lock:
            process_lock = self._arxiv_process_lock() if source == "arxiv" else nullcontext(None)
            with process_lock as process_lock_file:
                with ExitStack() as adapter_cleanup:
                    if public_only:
                        # Avoid implicit .netrc credentials and environment CA/proxy
                        # settings when contacting an untrusted, user-supplied host.
                        previous_trust_env = self.session.trust_env
                        self.session.trust_env = False
                        adapter_cleanup.callback(
                            setattr, self.session, "trust_env", previous_trust_env
                        )
                    for attempt in range(self.retries + 1):
                        response = None
                        try:
                            current = url
                            for redirect in range(6):
                                request_kwargs = {
                                    "params": params if redirect == 0 else None,
                                    "timeout": (min(self.timeout, 10), self.timeout),
                                    "stream": True,
                                    "allow_redirects": False,
                                }
                                if public_only:
                                    # Validation returns the exact addresses used by
                                    # the adapter; requests never performs a second DNS lookup.
                                    pinned_ips = validate_public_url(current)
                                    adapter = _PinnedHTTPAdapter(pinned_ips)
                                    prefix = self._pinned_adapter_prefix(current)
                                    previous_adapter = self.session.get_adapter(current)
                                    self.session.mount(prefix, adapter)
                                    adapter_cleanup.callback(
                                        self._restore_pinned_adapter,
                                        prefix,
                                        previous_adapter,
                                        adapter,
                                    )
                                    # Empty proxy values prevent Requests from importing
                                    # HTTP(S)_PROXY settings from the user's environment.
                                    request_kwargs["proxies"] = {"http": "", "https": ""}
                                    request_kwargs["headers"] = {"Connection": "close"}
                                elif source == "searxng":
                                    # A local loopback request must not inherit HTTP(S)_PROXY settings.
                                    request_kwargs["proxies"] = {"http": None, "https": None}
                                self._pace(source, process_lock_file=process_lock_file)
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
                            arxiv_throttle = source == "arxiv" and status in (406, 429)
                            if status == 429 or 500 <= status <= 599 or arxiv_throttle:
                                explicit_delay = self._explicit_retry_after(response)
                                delay = (
                                    explicit_delay if explicit_delay is not None
                                    else self._retry_delay(response, attempt)
                                )
                                response.close()

                                # arXiv 406/429 responses without an explicit
                                # Retry-After must not trigger speculative retries.
                                if arxiv_throttle and explicit_delay is None:
                                    raise ToolFailure(
                                        "rate_limited",
                                        f"arXiv temporarily refused the request (HTTP {status}); retry later",
                                        source,
                                        True,
                                    )
                                if attempt < self.retries and delay <= 60:
                                    time.sleep(delay)
                                    continue
                                is_rate_limited = status == 429 or arxiv_throttle
                                code = "rate_limited" if is_rate_limited else "upstream_error"
                                raise ToolFailure(code, f"HTTP {status}; retry later", source, True)

                            if status >= 400:
                                response.close()
                                raise ToolFailure("not_found" if status == 404 else "http_error",
                                                  f"HTTP {status} for {current}", source)
                            break
                        except requests.RequestException as exc:
                            if response is not None:
                                response.close()
                            if attempt < self.retries and not (
                                source == "searxng" and isinstance(exc, requests.ConnectionError)
                            ):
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
        """Turn common provider connection failures into actionable messages."""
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
                    raise ToolFailure("network_error", self._friendly_network_error(source, exc), source, True) from exc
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
    """Validate a public URL and return the exact IP addresses approved for connection."""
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
        resolved_ips = []
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if not ip.is_global:
                raise ToolFailure(
                    "unsafe_url",
                    "Private, loopback, and reserved destinations are blocked",
                )
            normalized_ip = str(ip)
            if normalized_ip not in resolved_ips:
                resolved_ips.append(normalized_ip)
    except (OSError, ValueError) as exc:
        raise ToolFailure("network_error", f"Cannot resolve URL host: {exc}", retryable=True) from exc
    if not resolved_ips:
        raise ToolFailure("unsafe_url", "The URL host did not resolve to a public IP address")
    return tuple(resolved_ips)
