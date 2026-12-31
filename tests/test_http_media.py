import io
import select
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from server import AppServer, MediaLibrary, RequestHandler, OPEN_RANGE_CHUNK


class MediaHTTPTests(unittest.TestCase):
    def serve(self, path, range_header=None, head=False):
        handler = object.__new__(RequestHandler)
        handler.headers = {"Range": range_header} if range_header else {}
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler._serve_file(path, send_body=not head)
        return (handler.send_response.call_args.args[0],
                dict(call.args for call in handler.send_header.call_args_list),
                handler.wfile.getvalue())

    def test_ranges_suffix_clamped_end_and_head(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "clip.webm"
            path.write_bytes(b"0123456789")
            for requested, content_range, expected in (
                ("bytes=2-5", "bytes 2-5/10", b"2345"),
                ("bytes=-3", "bytes 7-9/10", b"789"),
                ("bytes=8-999", "bytes 8-9/10", b"89"),
            ):
                status, headers, body = self.serve(path, requested)
                self.assertEqual(status, 206)
                self.assertEqual(headers["Content-Range"], content_range)
                self.assertEqual(int(headers["Content-Length"]), len(expected))
                self.assertEqual(body, expected)
                self.assertEqual(self.serve(path, requested, head=True)[2], b"")
            status, headers, body = self.serve(path, "bytes=10-")
            self.assertEqual(status, 416)
            self.assertEqual(headers["Content-Range"], "bytes */10")
            self.assertEqual(body, b"")

    def test_a_jfif_picture_is_listed_and_served_as_a_jpeg(self):
        """simp unpacks .jfif files out of archives; the app left them out."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            picture = root / "media/model/photo.jfif"
            picture.parent.mkdir(parents=True)
            picture.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\0" * 40)
            library = MediaLibrary(root / "media", root / "state.json")
            library.scan()
            self.assertEqual([row["path"] for row in library.catalog["images"]], ["model/photo.jfif"])
            status, headers, body = self.serve(picture)
            self.assertEqual((status, headers["Content-Type"]), (200, "image/jpeg"))
            self.assertEqual(body, picture.read_bytes())

    def test_open_ranges_are_bounded(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "clip.webm"
            path.write_bytes(b"v" * (OPEN_RANGE_CHUNK + 100))
            status, headers, body = self.serve(path, "bytes=0-")
            self.assertEqual(status, 206)
            self.assertEqual(len(body), OPEN_RANGE_CHUNK)
            self.assertEqual(int(headers["Content-Length"]), OPEN_RANGE_CHUNK)


    def test_a_file_gone_before_open_is_a_clean_404(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "clip.mp4"
            path.write_bytes(b"0123456789")
            handler = object.__new__(RequestHandler)
            handler.headers = {"Range": "bytes=0-"}
            handler.wfile = io.BytesIO()
            handler.send_response = Mock()
            handler.send_error = Mock()
            real_open = Path.open
            def vanish(self, *args, **kwargs):
                raise FileNotFoundError(str(self))
            Path.open = vanish
            try:
                handler._serve_file(path)
            finally:
                Path.open = real_open
            handler.send_error.assert_called_once_with(404)
            handler.send_response.assert_not_called()
            self.assertEqual(handler.wfile.getvalue(), b"")

    def test_a_file_that_shrinks_closes_the_connection(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "clip.webm"
            path.write_bytes(b"0123456789")
            handler = object.__new__(RequestHandler)
            handler.wfile = io.BytesIO()
            handler.close_connection = False
            handler._write_body(io.BytesIO(b"01234"), None, 0, 10)
            self.assertTrue(handler.close_connection)
            self.assertEqual(handler.wfile.getvalue(), b"01234")


class ListenQueueTests(unittest.TestCase):
    def test_a_burst_of_connections_is_held_not_dropped(self):
        # The server is bound but not accepting, like one busy for a moment.
        # With socketserver's default backlog of 5 the kernel completed only
        # six of these handshakes and dropped the rest's SYNs (retried 1 s
        # later); every one must complete at once.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "media").mkdir()
            library = MediaLibrary(root / "media", root / "data" / "state.json")
            server = AppServer(("127.0.0.1", 0), RequestHandler, library)
            clients = []
            try:
                for _ in range(40):
                    client = socket.socket()
                    client.setblocking(False)
                    client.connect_ex(server.server_address)
                    clients.append(client)
                deadline = time.monotonic() + 0.5
                waiting = list(clients)
                while waiting and time.monotonic() < deadline:
                    _, writable, _ = select.select([], waiting, [], 0.05)
                    waiting = [client for client in waiting if client not in writable]
                self.assertEqual(len(waiting), 0, f"{len(waiting)} of 40 connections were not accepted")
                for client in clients:
                    self.assertEqual(client.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR), 0)
            finally:
                for client in clients:
                    client.close()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
