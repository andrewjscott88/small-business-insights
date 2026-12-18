"""Start the local report, or export one synthetic sales comparison."""

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import engine
import ui
from sample import ENDS, STORES, WINDOWS

STYLE = Path(__file__).with_name("style.css").read_text(encoding="utf-8")
HOST = "127.0.0.1"


def select(query):
    params = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
    if set(params) - {"store", "end", "months"} or any(len(v) != 1 for v in params.values()):
        raise ValueError("Unexpected or repeated option")
    window = params.get("months", ["12"])[0]
    if window not in {str(n) for n in WINDOWS}:
        raise ValueError("Invalid window")
    return params.get("store", ["S01"])[0], params.get("end", [ENDS[-1]])[0], int(window)


class Handler(BaseHTTPRequestHandler):
    def respond(self, body, mime="text/plain", code=200, name=None):
        payload = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'self'; form-action 'self'; "
                         "base-uri 'none'; frame-ancestors 'none'")
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        try:
            url = urlsplit(self.path)
            if url.path == "/style.css":
                return self.respond(STYLE, "text/css")
            if url.path == "/favicon.ico":
                return self.respond("", code=204)
            if url.path == "/api/health":
                return self.respond(json.dumps({"status": "ok", "synthetic": True,
                                                "stores": len(STORES)}), "application/json")
            if url.path == "/sample.csv":
                return self.respond(engine.synth_csv().getvalue(), "text/csv", name="synthetic-panel.csv")
            if url.path not in ("/", "/api/report", "/evidence.csv"):
                return self.respond("Page not found.", code=404)
            params = select(url.query)
            with self.server.lock:
                data = engine.report(self.server.db, *params)
        except ValueError:
            return self.respond("Invalid report selection. Choose a listed store, month and window.", code=400)
        if url.path == "/api/report":
            return self.respond(json.dumps(data, allow_nan=False), "application/json")
        if url.path == "/evidence.csv":
            filename = f"synthetic-{params[0]}-{params[1]}-{params[2]}m.csv"
            return self.respond(engine.export_csv(data), "text/csv", name=filename)
        self.respond(ui.render(data), "text/html")


class Server(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, port):
        self.lock = threading.Lock()
        self.db = engine.build_database()
        try:
            super().__init__((HOST, port), Handler)
        except Exception:
            self.db.close()
            raise

    def server_close(self):
        super().server_close()
        self.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command")
    serve = actions.add_parser("serve", help="Open a loopback-only web server")
    serve.add_argument("--port", type=int, default=8766)
    export = actions.add_parser("export", help="Write monthly evidence to standard output")
    export.add_argument("--store", default="S01", choices=STORES)
    export.add_argument("--end", default=ENDS[-1], choices=ENDS)
    export.add_argument("--months", type=int, default=12, choices=WINDOWS)
    args = parser.parse_args()
    if args.command == "export":
        db = engine.build_database()
        try:
            sys.stdout.write(engine.export_csv(engine.report(db, args.store, args.end, args.months)))
        finally:
            db.close()
        return
    port = getattr(args, "port", 8766)
    if not 1 <= port <= 65535:
        parser.error("Port must be between 1 and 65535")
    with Server(port) as server:
        print(f"Small Business Insights is ready at http://{HOST}:{port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
