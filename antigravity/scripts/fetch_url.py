#!/usr/bin/env python3
"""Read-only HTTPS fetcher with strict SSRF protection and IP pinning.

    python3 scripts/fetch_url.py <https-url> [--max-bytes 500000]

Resolves DNS, rejects non-global, private, loopback, link-local, multicast,
reserved, unspecified, CGNAT, and IPv6-transition-wrapped addresses before
connecting and on every redirect hop, and pins the validated IP on connection
to prevent DNS rebinding. Never writes any file; prints text to stdout.
"""
from __future__ import annotations

import argparse
import http.client
import ipaddress
import socket
import sys
from urllib.parse import urljoin, urlsplit

DEFAULT_MAX_BYTES = 500_000
MAX_BYTES_CAP = 2_000_000
MAX_REDIRECTS = 5
TIMEOUT_S = 20
USER_AGENT = "job-app-plugin (+https://github.com/MNKanout/jobagento)"


class FetchError(Exception):
    """Raised when a URL is blocked or cannot be fetched safely."""


def _is_forbidden_addr(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None and _is_forbidden_addr(addr.ipv4_mapped):
            return True
        if addr.sixtofour is not None and _is_forbidden_addr(addr.sixtofour):
            return True
        if addr.teredo is not None:
            server, client = addr.teredo
            if _is_forbidden_addr(server) or _is_forbidden_addr(client):
                return True
    return bool(
        (not addr.is_global)
        or addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _is_forbidden_ip(ip_str: str) -> bool:
    clean = ip_str.split("%", 1)[0]
    addr = ipaddress.ip_address(clean)
    return _is_forbidden_addr(addr)


def validate_url(url: str) -> tuple[str, int, str]:
    """Validate HTTPS URL without userinfo and return (hostname, port, path_and_query)."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise FetchError(f"Only https:// URLs are allowed, got {parsed.scheme or 'none'}://")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise FetchError("URLs containing userinfo are not allowed.")
    hostname = parsed.hostname
    if not hostname:
        raise FetchError("URL is missing a hostname.")
    try:
        port = parsed.port or 443
    except ValueError as e:
        raise FetchError(f"Invalid port in URL: {e}") from e
    if not (1 <= port <= 65535):
        raise FetchError(f"Invalid port {port}.")
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return hostname, port, path


def resolve_and_check(hostname: str, port: int) -> list[tuple[int, int, int, tuple]]:
    """Resolve hostname, reject any non-global address, and return validated endpoints."""
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError(f"DNS resolution failed for {hostname}: {e}") from e
    if not infos:
        raise FetchError(f"No addresses resolved for {hostname}.")
    validated: list[tuple[int, int, int, tuple]] = []
    for family, socktype, proto, _canonname, sockaddr in infos:
        ip_str = sockaddr[0]
        try:
            if _is_forbidden_ip(ip_str):
                raise FetchError(f"Blocked non-public IP address {ip_str} for {hostname}.")
        except ValueError as e:
            raise FetchError(f"Invalid resolved address {ip_str}: {e}") from e
        validated.append((family, socktype, proto, sockaddr))
    return validated


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection that connects directly to pre-validated IP addresses."""

    def __init__(self, host: str, port: int, pinned_addrs: list[tuple[int, int, int, tuple]], timeout: int = TIMEOUT_S):
        super().__init__(host, port, timeout=timeout)
        self._pinned_addrs = pinned_addrs

    def connect(self) -> None:
        last_err: OSError | None = None
        sock: socket.socket | None = None
        for family, socktype, proto, sockaddr in self._pinned_addrs:
            candidate = socket.socket(family, socktype, proto)
            try:
                candidate.settimeout(self.timeout)
                candidate.connect(sockaddr)
                sock = candidate
                break
            except OSError as e:
                last_err = e
                candidate.close()
        if sock is None:
            raise last_err if last_err is not None else OSError("No pinned addresses to connect to.")
        server_hostname = self._tunnel_host or self.host
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=server_hostname)
        except Exception:
            sock.close()
            raise


def fetch_https(url: str, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
    """Fetch an HTTPS URL after validating DNS and pinning IPs on every hop."""
    if max_bytes <= 0 or max_bytes > MAX_BYTES_CAP:
        raise FetchError(f"--max-bytes must be between 1 and {MAX_BYTES_CAP}.")

    current_url = url
    for _hop in range(MAX_REDIRECTS + 1):
        hostname, port, path = validate_url(current_url)
        pinned = resolve_and_check(hostname, port)
        conn = _PinnedHTTPSConnection(hostname, port, pinned_addrs=pinned, timeout=TIMEOUT_S)
        try:
            conn.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json,text/plain,*/*"})
            res = conn.getresponse()
            if res.status in (301, 302, 303, 307, 308):
                location = res.getheader("Location")
                if not location:
                    raise FetchError(f"HTTP {res.status} redirect missing Location header.")
                current_url = urljoin(current_url, location)
                continue
            if res.status >= 400:
                raise FetchError(f"HTTP {res.status} {res.reason}")
            data = res.read(max_bytes)
            return data.decode("utf-8", errors="replace")
        except FetchError:
            raise
        except (http.client.HTTPException, OSError) as e:
            raise FetchError(f"Request failed for {hostname}: {e}") from e
        finally:
            conn.close()

    raise FetchError(f"Exceeded maximum of {MAX_REDIRECTS} redirects.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="HTTPS URL to fetch")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES, help=f"Max bytes to read (default {DEFAULT_MAX_BYTES}, max {MAX_BYTES_CAP})")
    args = parser.parse_args()
    try:
        sys.stdout.write(fetch_https(args.url, max_bytes=args.max_bytes))
    except FetchError as e:
        print(f"fetch_url error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
