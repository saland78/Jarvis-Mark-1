"""Ricerca di attività e lettura limitata delle loro pagine pubbliche."""

import http.client
import ipaddress
import re
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit


_CONTESTO = ssl.create_default_context()
_RICERCA = "https://lite.duckduckgo.com/lite/"
_AGENTE = "Mozilla/5.0 (compatible; Jarvis public research)"
_ESCLUDI = ("facebook.com", "tripadvisor.it", "tripadvisor.com", "yelp.it", "paginegialle.it",
             "tiktok.com", "youtube.com", "linkedin.com", "duckduckgo.com", "google.com")


def _dominio(url):
    p = urlsplit(url)
    if (p.scheme == "https" and not p.username and not p.password and p.port in (None, 443)
            and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z][a-z0-9-]*", p.hostname or "")
            and len(url) <= 2000 and not re.search(r"[\\\x00-\x20\x7f]", url)):
        return p.hostname.removeprefix("www.")
    return ""


def _pagina_pubblica(url, limite=250_000):
    """Solo HTTPS. Risolve e fissa un indirizzo pubblico a ogni salto."""
    for _ in range(3):
        if not _dominio(url):
            raise ValueError("Indirizzo pubblico non valido")
        parti = urlsplit(url)
        indirizzi = {r[4][0] for r in socket.getaddrinfo(parti.hostname, 443, socket.AF_INET, socket.SOCK_STREAM)}
        if not indirizzi or not all(ipaddress.ip_address(i).is_global for i in indirizzi):
            raise ValueError("Indirizzo non pubblico")
        conn = http.client.HTTPConnection(parti.hostname, timeout=5)
        try:
            with socket.create_connection((sorted(indirizzi)[0], 443), timeout=5) as collegamento:
                conn.sock = _CONTESTO.wrap_socket(collegamento, server_hostname=parti.hostname)
                try:
                    percorso = parti.path or "/"
                    if parti.query:
                        percorso += "?" + parti.query
                    conn.request("GET", percorso, headers={"User-Agent": _AGENTE, "Accept": "text/html"})
                    with conn.getresponse() as risposta:
                        if risposta.status in (301, 302, 303, 307, 308) and risposta.getheader("Location"):
                            url = urljoin(url, risposta.getheader("Location"))
                            continue
                        tipo = risposta.getheader("Content-Type", "").casefold()
                        if risposta.status != 200 or "text/html" not in tipo:
                            raise ValueError("Pagina non disponibile")
                        charset = re.search(r"charset=([\w-]+)", tipo)
                        return url, risposta.read(limite).decode(charset[1] if charset else "utf-8", "replace")
                finally:
                    conn.close()
        finally:
            conn.close()
    raise ValueError("Pagina non disponibile dopo i reindirizzamenti")


def _pulito(porzioni):
    return " ".join(" ".join(porzioni).split())


def _profilo(url):
    try:
        if _dominio(url) in {"instagram.com"}:
            percorso = urlsplit(url).path.strip("/")
            if re.fullmatch(r"[a-zA-Z0-9_.]{1,30}", percorso) and percorso not in {"accounts", "explore", "reels"}:
                return "https://www.instagram.com/" + percorso + "/"
    except ValueError:
        pass
    return None


class _Risultati(HTMLParser):
    def __init__(self):
        super().__init__()
        self.righe = []
        self.titolo = None

    def handle_starttag(self, tag, attrs):
        attributi = dict(attrs)
        if tag != "a" or "result-link" not in attributi.get("class", "").split():
            return
        url = urljoin(_RICERCA, attributi.get("href", ""))
        p = urlsplit(url)
        if p.hostname in {"duckduckgo.com", "www.duckduckgo.com"} and p.path == "/l/":
            url = parse_qs(p.query).get("uddg", [url])[0]
        self.titolo = (url, [])

    def handle_data(self, dati):
        if self.titolo is not None:
            self.titolo[1].append(dati)

    def handle_endtag(self, tag):
        if tag == "a" and self.titolo is not None:
            url, testo = self.titolo
            self.righe.append((url, _pulito(testo)))
            self.titolo = None


class _Sito(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tag = None
        self.titolo, self.intestazione, self.descrizioni, self.testo = [], [], [], []
        self.instagram = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in {"title", "h1", "p"}:
            self.tag = tag
        if tag == "meta" and (a.get("name") == "description" or a.get("property") == "og:description"):
            self.descrizioni.append(a.get("content") or "")
        if tag == "a" and self.instagram is None:
            self.instagram = _profilo(a.get("href") or "")

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.tag = None

    def handle_data(self, dati):
        if self.tag == "title":
            self.titolo.append(dati)
        elif self.tag == "h1":
            self.intestazione.append(dati)
        elif self.tag == "p" and len(self.testo) < 30 and len(dati.strip()) > 35:
            self.testo.append(dati)


def _norm(testo):
    return re.sub(r"[^\w]+", " ", testo.casefold()).strip()


def _leggi_sito(riga, territorio):
    url, titolo = riga
    try:
        finale, pagina = _pagina_pubblica(url)
        parser = _Sito()
        parser.feed(pagina)
        testo = _pulito(parser.descrizioni or parser.testo)
        nome = _pulito(parser.titolo) or titolo
        if not testo or re.search(r"access denied|just a moment|avanti per continuare", nome, re.I):
            return None
        verifica = _norm(" ".join((finale, nome, titolo, testo, *parser.intestazione, *parser.testo)))
        mercato = _norm(territorio)
        if mercato not in {"italia", "online", "italia online", "online in italia"} and mercato not in verifica:
            return None
        return {"nome": nome[:130], "fonte": finale, "evidenza": testo[:330], "instagram": parser.instagram}
    except (OSError, ValueError, UnicodeError, LookupError, http.client.HTTPException):
        return None


def cerca(settore, territorio):
    query = " ".join((settore, territorio, "sito ufficiale Instagram"))
    try:
        _, pagina = _pagina_pubblica(_RICERCA + "?" + urlencode({"q": query, "kl": "it-it"}))
    except (OSError, ValueError, UnicodeError, LookupError, http.client.HTTPException):
        return [], []
    parser = _Risultati()
    parser.feed(pagina)
    profili, siti = {}, {}
    for url, titolo in parser.righe:
        try:
            dominio = _dominio(url)
        except ValueError:
            continue
        instagram = _profilo(url)
        if instagram:
            profili.setdefault(instagram, {"nome": titolo, "url": instagram})
        elif dominio and dominio not in {"instagram.com"} and not any(
            dominio == base or dominio.endswith("." + base) for base in _ESCLUDI
        ):
            siti.setdefault(dominio, (url, titolo))
    with ThreadPoolExecutor(max_workers=4) as gruppo:
        risultati = [s for s in gruppo.map(lambda riga: _leggi_sito(riga, territorio), list(siti.values())[:6]) if s]
    return risultati, list(profili.values())[:4]
