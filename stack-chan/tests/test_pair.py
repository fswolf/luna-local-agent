"""Loopback integration test for the standalone pairing helper."""
import http.server
import pathlib
import ssl
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pair import pair

class Station(http.server.BaseHTTPRequestHandler):
    requests = []
    def do_GET(self):
        self.requests.append(self.path)
        if self.path != "/pair?code=test+code":
            self.send_response(403)
        else:
            self.send_response(303)
            self.send_header("Location", "/must-not-be-followed")
            self.send_header("Set-Cookie", "luna_station=test_token; Secure; HttpOnly; Path=/")
        self.end_headers()
    def log_message(self, *args):
        pass

with tempfile.TemporaryDirectory() as td:
    ca = str(pathlib.Path(td) / "cert.pem")
    key = str(pathlib.Path(td) / "key.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-keyout", key, "-out", ca, "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    with http.server.HTTPServer(("127.0.0.1", 0), Station) as srv:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(ca, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        worker = threading.Thread(target=srv.serve_forever, daemon=True)
        worker.start()
        try:
            origin = f"https://localhost:{srv.server_port}"
            assert pair(origin, ca, "test code") == "test_token"
            assert Station.requests == ["/pair?code=test+code"]
            try:
                pair(origin, ca, "expired")
            except ValueError as e:
                assert "403" in str(e)
            else:
                raise AssertionError("403 did not reject pairing")
            try:
                pair(f"https://127.0.0.1:{srv.server_port}", ca, "test code")
            except ssl.SSLCertVerificationError:
                pass
            else:
                raise AssertionError("incorrect hostname accepted")
        finally:
            srv.shutdown()
            worker.join()
