#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Local dev server for the portfolio site, with HTTP Range support.

Why not `python -m http.server`? It does not answer Range requests
(206 Partial Content), so when a visitor scrubs to a position that is not
downloaded yet, the browser has to restart the download from byte 0 and
discard forward — on a first play that makes the first scrub feel broken
(later seeks hit the cache and work). This handler serves byte ranges for
regular files, which makes seeking instant from the very first click.

Run:  python server.py [port]      (default 8000, on 127.0.0.1)
Or just use start-local-server.bat.
"""

import functools
import http.server
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class _LimitedReader:
    """File wrapper that yields at most `remaining` bytes (for a Range reply)."""

    def __init__(self, fh, remaining):
        self._fh = fh
        self._remaining = remaining

    def read(self, size=-1):
        if self._remaining <= 0:
            return b""
        if size is None or size < 0 or size > self._remaining:
            size = self._remaining
        data = self._fh.read(size)
        self._remaining -= len(data)
        return data

    def close(self):
        self._fh.close()


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        range_header = self.headers.get("Range", "")
        if not range_header or "," in range_header:
            return super().send_head()

        path = self.translate_path(self.path.split("?")[0].split("#")[0])
        if not os.path.isfile(path):
            return super().send_head()

        try:
            start, end = self._parse_range(range_header, os.path.getsize(path))
        except ValueError:
            size = os.path.getsize(path)
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % size)
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            return None
        if start is None:  # unparsable -> ignore Range, serve the whole file
            return super().send_head()

        size = os.path.getsize(path)
        length = end - start + 1
        fh = open(path, "rb")
        fh.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Length", str(length))
        self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Last-Modified", self.date_time_string(os.path.getmtime(path)))
        self.end_headers()
        return _LimitedReader(fh, length)

    @staticmethod
    def _parse_range(header, size):
        """Return (start, end) inclusive for a single 'bytes=a-b' range."""
        if not header.startswith("bytes=") or size == 0:
            return None, None
        spec = header[6:].strip()
        if "-" not in spec:
            raise ValueError("bad range")
        first, last = spec.split("-", 1)
        try:
            if first == "":  # suffix range: last N bytes
                n = int(last)
                if n <= 0:
                    raise ValueError("bad suffix")
                return max(0, size - n), size - 1
            start = int(first)
            end = int(last) if last else size - 1
        except ValueError:
            raise
        if start > end or start >= size:
            raise ValueError("range not satisfiable")
        return start, min(end, size - 1)

    def log_message(self, format, *args):  # keep the console quiet-ish, like -q is not a flag here
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    port = int(argv[0]) if argv else 8000
    handler = functools.partial(RangeHandler, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print("Serving %s at http://localhost:%d/  (Range requests supported)" % (ROOT, port))
        print("Press Ctrl+C to stop.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
