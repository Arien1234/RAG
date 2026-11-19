import ipaddress
import socket
from urllib.parse import urlsplit


def ensure_public_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("只采集 http 或 https 网页")
    host = parsed.hostname.strip("[]").lower()
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("不能采集本机或内网地址")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if not _public(address):
            raise ValueError("不能采集本机或内网地址")
        return url.strip()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ValueError("这个网址无法解析") from error
    if not records:
        raise ValueError("这个网址无法解析")
    for record in records:
        if not _public(ipaddress.ip_address(record[4][0])):
            raise ValueError("不能采集本机或内网地址")
    return url.strip()


def _public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )
