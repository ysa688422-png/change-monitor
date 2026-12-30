"""Read one public HTTPS page and compare it with a local baseline."""

import argparse
import http.client
import ipaddress
import re
import socket
import ssl
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

from monitor import check

LIMIT = 1024 * 1024
TIMEOUT = 10


class PageError(ValueError):
    """Safe to display without disclosing the original address or content."""


def _public(address):
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local:
        return False
    if ip.version == 4:
        # Older Python versions classify some special-use ranges differently.
        return not any(ip in ipaddress.ip_network(block)
                       for block in ("192.0.0.0/24", "192.88.99.0/24"))
    return ip in ipaddress.ip_network("2000::/3") and not any(
        ip in ipaddress.ip_network(block)
        for block in ("2001::/23", "2002::/16", "3fff::/20")
    )


def _target(url):
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        raise PageError("地址含有空白或控制字符。")
    try:
        u = urlsplit(url)
        host = (u.hostname or "").encode("idna").decode("ascii")
        port = u.port
    except (ValueError, UnicodeError):
        raise PageError("网页地址无效。") from None
    if (u.scheme != "https" or port not in (443, None) or u.username is not None
            or u.netloc.endswith(":") or "?" in url or "#" in url or "\\" in url or "%" in host
            or not host or not re.fullmatch("[a-zA-Z0-9.:-]+", host)
            or ("." not in host and ":" not in host)):
        raise PageError("请填写公开 HTTPS 页面地址，仅支持 443 端口和无参数路径。")

    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not answers or any(family not in (socket.AF_INET, socket.AF_INET6)
                          or not _public(addr[0]) for family, _, _, _, addr in answers):
        raise PageError("地址无法确认是公网地址，已跳过。")
    return host, quote(u.path or "/", safe="/%:@-._~!$&'()*+,;="), answers[0]


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, 443, timeout=TIMEOUT, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Connect to the inspected IP, but verify TLS against the original host.
        family, kind, proto, _, addr = self.address
        with socket.socket(family, kind, proto) as raw:
            raw.settimeout(self.timeout)
            raw.connect(addr)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _read(response):
    if response.status != 200:
        raise PageError(f"收到 HTTP {response.status}，只接受 200，不跟随跳转。")
    h = response.headers
    for name in ("Content-Type", "Content-Encoding", "Content-Length", "Transfer-Encoding"):
        if len(h.get_all(name, [])) > 1:
            raise PageError("响应头重复，无法确认正文格式。")
    if h.get("Transfer-Encoding", "chunked").lower() != "chunked":
        raise PageError("不支持该传输编码。")
    if h.get("Content-Encoding", "identity").lower() != "identity":
        raise PageError("不接收压缩响应。")
    mime = h.get("Content-Type", "").split(";", 1)[0].strip().lower()
    if mime not in ("text/plain", "text/markdown", "text/html"):
        raise PageError("只支持 HTML、纯文本和 Markdown。")
    size = h.get("Content-Length")
    if size is not None:
        if ("Transfer-Encoding" in h
                or len(size) > 12 or not re.fullmatch("[0-9]+", size) or int(size) > LIMIT):
            raise PageError("正文长度无效或超过 1 MiB。")
    data = response.read(LIMIT + 1)
    if len(data) > LIMIT or (size is not None and len(data) != int(size)):
        raise PageError("正文不完整或超过 1 MiB。")
    charset = h.get_content_charset("utf-8")
    codecs = {"utf-8": "utf-8-sig", "utf8": "utf-8-sig", "us-ascii": "ascii",
              "gb2312": "gb18030", "gbk": "gb18030", "gb18030": "gb18030", "big5": "big5"}
    if charset not in codecs:
        raise PageError("不支持该字符编码，请将正文保存为 UTF-8 后离线比较。")
    text = data.decode(codecs[charset])
    if not text.strip() or "\x00" in text:
        raise PageError("页面为空或包含非文本数据。")
    return text, mime == "text/html"


def fetch(url):
    host, path, address = _target(url)
    conn = _PinnedHTTPS(host, address)
    try:
        conn.request("GET", path, headers={
            "Accept": "text/html, text/plain, text/markdown",
            "Accept-Encoding": "identity",
            "User-Agent": "ChangeMonitor/1.0",
            "Connection": "close",
        })
        with conn.getresponse() as response:
            return _read(response)
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="一次读取一个无需登录的公开 HTTPS 页面。")
    parser.add_argument("url")
    parser.add_argument("--source-id", required=True, help="固定的本地来源代号")
    parser.add_argument("--ignore-prefix", action="append", default=[])
    parser.add_argument("--store", type=Path, default=Path(".monitor"))
    args = parser.parse_args(argv)
    try:
        text, html = fetch(args.url)
    except PageError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, http.client.HTTPException):
        print("网络、证书或正文读取失败，未更新基线。", file=sys.stderr)
        return 1
    try:
        report = check(text, args.source_id, is_html=html,
                       ignore_prefixes=args.ignore_prefix, store=args.store)
    except (OSError, ValueError):
        print("比较或保存失败，请核对正文、来源代号及目录权限。", file=sys.stderr)
        return 1
    print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
