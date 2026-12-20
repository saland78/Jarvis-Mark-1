"""Accesso al pannello dalla Wi-Fi del Mac, con TLS e abbinamento per dispositivo."""

import hmac
import html
import ipaddress
import json
import ssl
import subprocess
import threading
import time
from collections import defaultdict, deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from impostazioni import CARTELLA, PORTA, env


DATI = CARTELLA / ".rete-jarvis"
ABILITATA = env.get("JARVIS_WIFI", "") == "1"
PORTA_TLS = PORTA + 1
_attivo = None


def _configurazione():
    return json.loads((DATI / "rete.json").read_text())


def _indirizzo(interfaccia):
    def ipconfig(*args):
        return subprocess.check_output(
            ["/usr/sbin/ipconfig", *args], text=True, timeout=3, stderr=subprocess.DEVNULL,
        ).strip()
    try:
        indirizzo = ipconfig("getifaddr", interfaccia)
        maschera = ipconfig("getoption", interfaccia, "subnet_mask")
        rete = ipaddress.IPv4Interface(f"{indirizzo}/{maschera}")
        return rete if rete.ip.is_private and not rete.ip.is_link_local else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _pagina(titolo, corpo):
    return f"""<!doctype html><html lang="it"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{titolo}</title>
<style>
body{{color:#e6f4fa;background:#060b11;font:16px/1.6 system-ui,sans-serif;max-width:38rem;margin:10vh auto;padding:0 20px}}
main{{background:#0a131d;padding:clamp(20px,5vw,36px);border:1px solid #203344;border-radius:12px}}
h1{{font-size:clamp(24px,6vw,34px);line-height:1.15}}a{{color:#73e5fa;overflow-wrap:anywhere}}
input,button{{box-sizing:border-box;min-height:44px;font:inherit;border:1px solid #466579;border-radius:8px;padding:8px 12px}}
input{{color:#e6f4fa;background:#060b11;width:100%;margin:8px 0 14px}}button{{background:#73e5fa;color:#042029;cursor:pointer}}
.codice{{display:block;font:26px ui-monospace,monospace;letter-spacing:.14em;color:#73e5fa}}img{{display:block;max-width:176px;margin:12px 0;background:white}}
</style><main><h1>{titolo}</h1>{corpo}</main></html>""".encode("utf-8")


def pannello_mac():
    rete = _attivo
    if not rete:
        return _pagina("Jarvis sul telefono", '<p>La Wi-Fi del Mac non è ancora pronta. Ricarica tra qualche secondo.</p><a href="/">Torna a Jarvis</a>')
    config = _configurazione()
    nome = html.escape(config["nome"])
    ip = str(rete.ip)
    mark_iii = f"https://{ip}:{PORTA_TLS}/?edizione=mark-iii" if ip == config["ip_certificato"] else (
        f"https://{nome}:{PORTA_TLS}/?edizione=mark-iii"
    )
    return _pagina("Jarvis sul telefono", f"""
<p>Collega il telefono alla stessa rete Wi-Fi del Mac. Apri la pagina di configurazione dal telefono.</p>
<p><a href="http://{ip}:{PORTA}/">http://{ip}:{PORTA}/</a></p>
<img src="/telefono/qr" width="176" height="176" alt="Codice QR della pagina di configurazione sul telefono">
<p>Hai già installato il certificato? <a href="{mark_iii}">Apri Mark III sull’iPad</a> e aggiungilo alla schermata Home di Safari.</p>
<p>Installa il certificato locale di questo Mac una volta. Puoi trasferire il relativo profilo con AirDrop.</p>
<p><a href="/telefono/profilo">Scarica il profilo di Jarvis</a></p>
<p>Apri quindi <a href="https://{nome}:{PORTA_TLS}/">https://{nome}:{PORTA_TLS}/</a> e inserisci questo codice:</p>
<p><strong class="codice">{html.escape(config["codice"])}</strong></p><p><a href="/">Torna a Jarvis</a></p>""")


def qr_mac():
    if not _attivo:
        return None
    import io
    import qrcode
    png = io.BytesIO()
    qrcode.make(f"http://{_attivo.ip}:{PORTA}/").save(png, format="PNG")
    return png.getvalue()


class ServerWiFi(ThreadingHTTPServer):
    def __init__(self, rete, porta, gestore, tls=None):
        self.rete = rete
        self.tls = tls
        super().__init__((str(rete.ip), porta), gestore)

    def verify_request(self, richiesta, indirizzo):
        return ipaddress.IPv4Address(indirizzo[0]) in self.rete.network

    def get_request(self):
        socket, indirizzo = super().get_request()
        socket.settimeout(12)
        if self.tls:
            socket = self.tls.wrap_socket(socket, server_side=True, do_handshake_on_connect=False)
        return socket, indirizzo


def _risposta(gestore, dati, tipo="text/html; charset=utf-8", codice=200):
    gestore.send_response(codice)
    gestore.send_header("Content-Type", tipo)
    gestore.send_header("Content-Length", str(len(dati)))
    gestore.send_header("Cache-Control", "no-store")
    gestore.end_headers()
    gestore.wfile.write(dati)


def _rimanda(gestore, pagina, cookie=None):
    gestore.send_response(303)
    gestore.send_header("Location", pagina)
    gestore.send_header("Cache-Control", "no-store")
    if cookie:
        gestore.send_header("Set-Cookie", cookie)
    gestore.end_headers()


def _gestori(base, config):
    nome, codice, token = config["nome"], config["codice"], config["token"]
    tentativi = defaultdict(deque)
    blocco = threading.Lock()

    class ConfigurazioneTelefono(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/":
                return self.send_error(404)
            indirizzo = f"https://{html.escape(nome)}:{PORTA_TLS}/"
            alternativa = ""
            if str(self.server.rete.ip) == config["ip_certificato"]:
                alternativa = f'<p><a href="https://{self.server.rete.ip}:{PORTA_TLS}/">Apri usando l’indirizzo IP</a></p>'
            _risposta(self, _pagina("Jarvis sul telefono", f"""
<p>Il Mac è raggiungibile sulla rete Wi-Fi.</p>
<p>Al primo accesso, trasferisci dal Mac il profilo di Jarvis con AirDrop e abilita la fiducia del certificato nelle impostazioni del telefono.</p>
<p><a href="{indirizzo}">Apri Jarvis</a></p>{alternativa}
<p>Usa il codice mostrato nella sezione Telefono di Jarvis sul Mac.</p>"""))

        def log_message(self, *_):
            pass

    class JarvisTelefono(base):
        SCHEMA = "https"

        def _indirizzo_giusto(self):
            host = self.headers.get("Host", "").lower()
            return host in (f"{nome.lower()}:{PORTA_TLS}", f"{self.server.rete.ip}:{PORTA_TLS}")

        def _abbinato(self):
            try:
                valore = cookies.SimpleCookie(self.headers.get("Cookie", "")).get("jarvis_rete")
            except cookies.CookieError:
                return False
            return valore is not None and hmac.compare_digest(valore.value, token)

        def _accesso(self, errore="", stato=200):
            _risposta(self, _pagina("Abbina il telefono", f"""
<p>Inserisci il codice di otto cifre mostrato nella sezione Telefono di Jarvis sul Mac.</p>
<form action="/accesso" method="post"><label for="codice">Codice Wi-Fi di Jarvis</label>
<input id="codice" name="codice" inputmode="numeric" pattern="[0-9]{{8}}" maxlength="8" required>
<button type="submit">Abbina</button></form><p role="status">{errore}</p>"""), codice=stato)

        def do_GET(self):
            if not self._indirizzo_giusto():
                return self.send_error(403)
            if self.path == "/accesso":
                return self._accesso()
            if not self._abbinato():
                return _rimanda(self, "/accesso")
            return super().do_GET()

        def do_POST(self):
            if not self._indirizzo_giusto():
                return self.send_error(403)
            origine = self.headers.get("Origin")
            if origine and origine != f"https://{self.headers['Host']}":
                return self.send_error(403)
            if self.path != "/accesso":
                if not self._abbinato():
                    return self._json({"errore": "Abbina il telefono e ricarica la pagina."}, 401)
                return super().do_POST()
            adesso = time.monotonic()
            with blocco:
                recenti = tentativi[self.client_address[0]]
                while recenti and recenti[0] < adesso - 60:
                    recenti.popleft()
                esauriti = len(recenti) >= 5
                if not esauriti:
                    recenti.append(adesso)
            if esauriti:
                return self._accesso("Troppi tentativi. Riprova tra un minuto.", 429)
            n = self.headers.get("Content-Length", "")
            if not n.isdecimal() or not 1 <= int(n) <= 128:
                return self._accesso("Codice non valido.", 400)
            dati = parse_qs(self.rfile.read(int(n)).decode("ascii", errors="replace"))
            ricevuto = dati.get("codice", [""])[0]
            if not (ricevuto.isascii() and hmac.compare_digest(ricevuto, codice)):
                return self._accesso("Il codice non corrisponde.", 403)
            return _rimanda(self, "/", f"jarvis_rete={token}; Path=/; Max-Age=2592000; Secure; HttpOnly; SameSite=Strict")

    return ConfigurazioneTelefono, JarvisTelefono


def avvia(base):
    if ABILITATA:
        threading.Thread(target=_sorveglia, args=(base,), daemon=True).start()


def _sorveglia(base):
    global _attivo
    config = _configurazione()
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(DATI / "mac.pem", DATI / "mac.key")
    pubblico, privato = _gestori(base, config)
    server = []
    while True:
        rete = _indirizzo(config["interfaccia"])
        if rete != _attivo:
            for vecchio in server:
                vecchio.shutdown()
                vecchio.server_close()
            server.clear()
            _attivo = None
            if rete:
                try:
                    server.append(ServerWiFi(rete, PORTA, pubblico))
                    server.append(ServerWiFi(rete, PORTA_TLS, privato, tls))
                except OSError as errore:
                    print(f"Accesso Wi-Fi: {errore}", flush=True)
                    for aperto in server:
                        aperto.server_close()
                    server.clear()
                else:
                    for aperto in server:
                        threading.Thread(target=aperto.serve_forever, daemon=True).start()
                    _attivo = rete
        time.sleep(8)
