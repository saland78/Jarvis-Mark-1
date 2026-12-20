"""Raccoglie campioni sul solo loopback. Il testo atteso non entra nel riconoscitore."""

import json
import os
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ORIGINE = "http://127.0.0.1:8774"


def avvia(radice, manifesto, prova=None):
    if radice.is_symlink():
        raise ValueError("Percorso non valido")
    radice.mkdir(mode=0o700, parents=True, exist_ok=True)
    radice.chmod(0o700)
    chiave = secrets.token_urlsafe(27)
    lock = threading.Lock()
    casi = json.loads(manifesto.read_text())
    pagina = Path(__file__).with_name("studio.html").read_bytes()

    class Studio(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def risposta(self, dato):
            html = isinstance(dato, bytes)
            b = dato if html else json.dumps(dato).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; media-src blob:",
            )
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.headers.get("Host") != "127.0.0.1:8774":
                return self.send_error(403)
            if self.path.partition("?")[0] == "/":
                return self.risposta(pagina)
            if self.path == "/sessione":
                return self.risposta(
                    dict(
                        chiave=chiave,
                        live=bool(prova),
                        frasi=[r["testo"] for r in casi],
                        fatti=[i for i in range(len(casi)) if (radice / f"{i:02}.audio").exists()],
                    )
                )
            self.send_error(404)

        def do_POST(self):
            if (
                self.headers.get("Origin") != ORIGINE
                or self.headers.get("Host") != "127.0.0.1:8774"
                or self.headers.get("X-Prova") != chiave
            ):
                return self.send_error(403)
            try:
                i = int(self.path.removeprefix("/audio/"))
                n = int(self.headers["Content-Length"])
            except (TypeError, ValueError):
                return self.send_error(400)
            if not (0 <= i < len(casi) and 600 < n <= 2097152):
                return self.send_error(400)
            self.connection.settimeout(20)
            b = self.rfile.read(n)
            if len(b) != n or not (b.startswith((b"OggS", b"\x1aE\xdf\xa3")) or b[4:8] == b"ftyp"):
                return self.send_error(400)
            with lock:
                p = radice / f"{i:02}.audio"
                tmp = p.with_suffix(".tmp")
                tmp.write_bytes(b)
                os.replace(tmp, p)
                r = prova(b) if prova else {}
                if prova:
                    p.with_suffix(".json").write_text(json.dumps(r, ensure_ascii=False))
            self.risposta(r)

    with ThreadingHTTPServer(("127.0.0.1", 8774), Studio) as server:
        server.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    avvia(Path(sys.argv[1]), Path(sys.argv[2]))
