# -*- coding: utf-8 -*-
"""Atlas local server.

Why not `python -m http.server`:
  SimpleHTTPRequestHandler sends no Cache-Control, so Chrome applies heuristic
  caching and may keep showing an OLD page after the HTML is rebuilt. That is
  exactly how a stale "Lemuria" page kept showing Bermuda fish after a fix.
  Here every response carries Cache-Control: no-store.

Binds 127.0.0.1 only.
"""
import http.server
import socketserver
import functools
import os
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8800
ROOT = os.path.dirname(os.path.abspath(__file__))


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass


def main():
    socketserver.TCPServer.allow_reuse_address = True
    handler = functools.partial(Handler, directory=ROOT)
    with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), handler) as httpd:
        print("Ace Fishing model archive")
        print("  root: %s" % ROOT)
        print("  url : http://127.0.0.1:%d/index.html" % PORT)
        print("  Close this window to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
