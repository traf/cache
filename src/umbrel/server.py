"""Authenticated setup/status surface. Engine administration never leaves loopback."""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import secrets
import signal
import threading
import time
import urllib.parse

from engine import Engine, DEVICE_ID, valid_name
import recovery

WEB = Path(__file__).parent / "web"
# The only files the browser can load; every other path is a 404.
PAGES = {
    "/": ("index.html", "text/html"),
    "/recover": ("index.html", "text/html"),
    "/connection": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/recovery.js": ("recovery.js", "text/javascript"),
    "/icon.png": ("icon.png", "image/png"),
}


class CompanionServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, engine=None, trusted_proxy=None):
        # Trust one host address, never the shared Docker subnet or arbitrary headers.
        self.trusted_proxy = ipaddress.ip_address(trusted_proxy) if trusted_proxy else None
        self.engine = engine if engine is not None else Engine()
        self.csrf = secrets.token_urlsafe(32)
        self.next_catalog_check = 0
        self.next_request_check = 0
        super().__init__(address, Handler)

    def service_actions(self):
        # Reuse the server's maintenance loop; no extra service or remote API.
        now = time.monotonic()
        if now >= self.next_request_check:
            self.next_request_check = now + 1
            self.engine.refresh_folder_requests()
        if now >= self.next_catalog_check:
            self.next_catalog_check = now + 15
            self.engine.refresh_home()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def do_GET(self):
        if self.path == "/healthz" and ipaddress.ip_address(self.client_address[0]).is_loopback:
            self.reply(200, b'{"ready":true}', "application/json")
            return
        if not self.require_gateway():
            return
        try:
            route = urllib.parse.urlsplit(self.path)
            if route.path in {"/api/recovery/folders", "/api/recovery/versions"}:
                with self.server.engine.lock:
                    if route.path.endswith("/folders") and not route.query:
                        value = recovery.folders(self.server.engine)
                    else:
                        query = urllib.parse.parse_qs(route.query)
                        if route.path.endswith("/folders") or set(query) != {"folder"} or len(query["folder"]) != 1:
                            raise ValueError("Choose a folder first.")
                        value = recovery.versions(self.server.engine, query["folder"][0])
                self.reply(200, json.dumps(value).encode(), "application/json")
                return
            if self.path == "/api/status":
                value = self.server.engine.status()
                value["csrf"] = self.server.csrf
                download = urllib.parse.urlsplit(os.environ.get("CACHE_MAC_DOWNLOAD_URL", ""))
                if download.scheme == "https" and download.hostname and not download.username and not download.password:
                    value["macDownloadURL"] = download.geturl()
                self.reply(200, json.dumps(value).encode(), "application/json")
                return
            if self.path not in PAGES:
                self.reply(404, b"Not found", "text/plain")
                return
            name, kind = PAGES[self.path]
            self.reply(200, (WEB / name).read_bytes(), kind)
        except ValueError as error:
            self.reply(409, json.dumps({"error": str(error)}).encode(), "application/json")
        except Exception:
            self.reply(503, b'{"error":"Cache could not read its current state. Files remain in place. Restart the companion to retry."}', "application/json")

    def do_POST(self):
        if not self.require_gateway():
            return
        if self.path not in {"/api/connect", "/api/revoke", "/api/recovery/restore", "/api/recovery/restore-deleted"}:
            self.reply(404, b"Not found", "text/plain")
            return
        if (not hmac.compare_digest(self.headers.get("X-Cache-CSRF", ""), self.server.csrf)
                or self.headers.get("Content-Type", "").split(";")[0] != "application/json"
                or self.headers.get_all("Origin") != [self.public_origin()]
                or self.headers.get("Sec-Fetch-Site", "same-origin") == "cross-site"):
            self.reply(403, b'{"error":"Reload Cache and try again."}', "application/json")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65_536:
                raise ValueError("The setup request is too large or empty.")
            value = json.loads(self.rfile.read(size))
            if self.path == "/api/revoke":
                if not isinstance(value, dict) or set(value) != {"deviceID", "consent"}:
                    raise ValueError("Invalid revocation request.")
                result = self.server.engine.revoke(value["deviceID"], value["consent"])
                self.reply(200, json.dumps(result).encode(), "application/json")
                return
            if self.path in {"/api/recovery/restore", "/api/recovery/restore-deleted"}:
                with self.server.engine.lock:
                    restore = recovery.restore if self.path == "/api/recovery/restore" else recovery.restore_deleted
                    result = restore(self.server.engine, value)
                self.reply(200, json.dumps(result).encode(), "application/json")
                return
            if not isinstance(value, dict) or not {"deviceID", "name", "consent"} <= set(value) <= {"deviceID", "name", "consent", "previous"}:
                raise ValueError("Invalid setup request.")
            device_id, name = value["deviceID"], value["name"]
            if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id) or not valid_name(name):
                raise ValueError("Open Cache from your Mac to connect.")
            if value["consent"] != "yes":
                raise ValueError("Allow this Mac before connecting.")
            # Approve and return that same peer's offer as one serialized operation.
            with self.server.engine.lock:
                if not self.server.engine.running:
                    # Only a brand-new identity takes a reconnecting Mac's earlier folder IDs.
                    self.server.engine.enable("yes", value.get("previous"))
                self.server.engine.pair_home(device_id, name, "yes")
                offer = self.server.engine.export(device_id)
            self.reply(200, json.dumps({"offer": offer}).encode(), "application/json")
        except ValueError as error:
            self.reply(400, json.dumps({"error": str(error)}).encode(), "application/json")
        except Exception:
            message = ("Restore could not be confirmed. Check the file before trying again." if self.path.startswith("/api/recovery/")
                       else "The connection change could not be confirmed. Sync has stopped. Keep Cache app data in place and restart to retry." if self.path == "/api/revoke"
                       else "Setup could not finish. Keep Cache app data in place and restart to retry. Source files have not been removed.")
            self.reply(503, json.dumps({"error": message}).encode(), "application/json")

    def public_host(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or self.headers.get_all("X-Forwarded-Host") != hosts:
            return ""
        host = hosts[0]
        # A redirect may retain the browser's hostname/IP, but never URL syntax,
        # userinfo, whitespace or a second authority supplied in a header.
        if not host.isascii() or any(c in host for c in "/\\?#@,") or any(c.isspace() for c in host):
            return ""
        try:
            parsed = urllib.parse.urlsplit("https://" + host)
            if not parsed.hostname or parsed.port is None or not 0 < parsed.port <= 65535:
                return ""
        except ValueError:
            return ""
        return host

    def public_origin(self):
        """The browser's origin as Umbrel's gateway reports it, or "" when it's ambiguous.

        Umbrel serves apps over HTTP by default and HTTPS when asked, so either
        scheme is fine, but only from the trusted gateway and only one of each header.
        """
        if ipaddress.ip_address(self.client_address[0]) != self.server.trusted_proxy:
            return ""
        host = self.public_host()
        protocols = self.headers.get_all("X-Forwarded-Proto")
        if not host or protocols not in (["http"], ["https"]):
            return ""
        return f"{protocols[0]}://{host}"

    def require_gateway(self):
        if self.public_origin():
            return True
        if ipaddress.ip_address(self.client_address[0]) != self.server.trusted_proxy:
            self.reply(403, b"Open Cache through Umbrel.", "text/plain")
        else:
            self.reply(400, b'{"error":"Open Cache from your Umbrel."}', "application/json")
        return False

    def reply(self, code, content, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_):
        pass


def main():
    os.umask(0o077)
    engine = Engine()
    server = CompanionServer((os.environ.get("CACHE_BIND", "127.0.0.1"), int(os.environ.get("CACHE_PORT", "8090"))),
                             engine=engine,
                             trusted_proxy=os.environ.get("CACHE_TRUSTED_PROXY"))
    engine.restore()
    def stop(*_):
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        engine.stop()


if __name__ == "__main__":
    main()
