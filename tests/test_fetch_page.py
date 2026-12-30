"""Offline checks only. DNS, sockets and remote responses are simulated."""

from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from io import BytesIO, StringIO
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

import fetch_page as page


URL = "https://example.org/news"


def address(ip):
    if ":" in ip:
        return socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443, 0, 0)
    return socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443)


def response(data=b"hello", status=200, mime="text/html", **headers):
    obj = BytesIO(data)
    obj.status = status
    obj.headers = Message()
    if mime:
        obj.headers["Content-Type"] = mime
    for key, value in headers.items():
        obj.headers[key.replace("_", "-")] = value
    return obj


class PageTests(unittest.TestCase):
    def setUp(self):
        for name in ("getaddrinfo", "socket"):
            stub = patch.object(socket, name)
            self.addCleanup(stub.stop)
            setattr(self, name, stub.start())
        self.public = address("1.1.1.1")
        self.getaddrinfo.return_value = [self.public]

    def test_bad_urls_never_resolve(self):
        for url in ("http://example.org", URL + "?key=value", URL + "#ref",
                    "https://" + "demo@" + "example.org", "https://example.org:8080",
                    "https://host", "https://example.org:/", URL + "\nextra", "https://[::1%25zone]/"):
            with self.subTest(url=url), self.assertRaises(page.PageError):
                page.fetch(url)
        self.getaddrinfo.assert_not_called()
        self.socket.assert_not_called()

    def test_one_nonpublic_answer_blocks_all(self):
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.1.2", "100.64.0.1",
                   "224.0.0.1", "::1", "fc00::1", "::ffff:127.0.0.1", "2002::1"):
            self.getaddrinfo.return_value = [self.public, address(ip)]
            with self.subTest(ip=ip), self.assertRaises(page.PageError):
                page.fetch(URL)
        self.socket.assert_not_called()

    @patch("fetch_page.ssl.create_default_context")
    def test_tls_uses_original_identity_and_one_resolution(self, context):
        host, _, endpoint = page._target(URL)
        connection = page._PinnedHTTPS(host, endpoint)
        connection.connect()
        self.getaddrinfo.assert_called_once_with("example.org", 443, type=socket.SOCK_STREAM)
        raw = self.socket.return_value.__enter__.return_value
        raw.connect.assert_called_once_with(self.public[-1])
        raw.settimeout.assert_called_once_with(page.TIMEOUT)
        context.return_value.wrap_socket.assert_called_once_with(raw, server_hostname=host)
        connection.close()

    @patch("fetch_page._PinnedHTTPS")
    def test_one_get_without_credentials(self, client):
        conn = client.return_value
        conn.getresponse.return_value = response("公告".encode("gbk"), mime="text/plain; charset=gbk")
        self.assertEqual(page.fetch(URL), ("公告", False))
        conn.request.assert_called_once()
        self.assertEqual(conn.request.call_args.args, ("GET", "/news"))
        headers = conn.request.call_args.kwargs["headers"]
        self.assertEqual(set(headers), {"Accept", "Accept-Encoding", "User-Agent", "Connection"})
        conn.close.assert_called_once()

    def test_reject_invalid_body(self):
        duplicate = response()
        duplicate.headers["Content-Type"] = "text/plain"
        for obj in (response(b" "), response(b"\0"), response(status=302), response(status=404),
                    duplicate, response(mime="bad"), response(mime=None), response(mime="image/png"),
                    response(Content_Encoding="gzip"), response(Transfer_Encoding="unknown"),
                    response(Content_Length="5", Transfer_Encoding="chunked"),
                    response(Content_Length="20"), response(Content_Length=str(page.LIMIT + 1)),
                    response(b"x" * (page.LIMIT + 1)), response(mime="text/html; charset=unsupported")):
            with self.subTest(headers=obj.headers, status=obj.status), self.assertRaises(page.PageError):
                page._read(obj)

    @patch("fetch_page.check")
    @patch("fetch_page._PinnedHTTPS")
    def test_cli_passes_options(self, client, check):
        client.return_value.getresponse.return_value = response(b"<p>news</p>")
        check.return_value = "# report\n"
        with redirect_stdout(StringIO()) as output:
            code = page.main([URL, "--source-id", "news", "--ignore-prefix", "更新于",
                              "--store", "local"])
        self.assertEqual(code, 0)
        self.assertEqual(output.getvalue(), "# report\n")
        check.assert_called_once_with("<p>news</p>", "news", is_html=True,
                                      ignore_prefixes=["更新于"], store=Path("local"))

    @patch("fetch_page.check")
    @patch("fetch_page._PinnedHTTPS")
    def test_failures_do_not_call_check_or_echo_addresses(self, client, check):
        conn = client.return_value
        conn.getresponse.side_effect = [response(status=302), response(b""), TimeoutError(URL)]
        with redirect_stderr(StringIO()) as error:
            for _ in range(3):
                self.assertEqual(page.main([URL, "--source-id", "news"]), 1)
        self.assertNotIn(URL, error.getvalue())
        self.assertEqual(conn.request.call_count, 3)
        self.assertEqual(conn.close.call_count, 3)
        check.assert_not_called()
