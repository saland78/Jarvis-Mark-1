"""Elenchi comunali pubblici e riscontro indipendente sul dominio aziendale."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from threading import Lock
from urllib.parse import urljoin, urlsplit

import fonti_strategia as web

_LOCK = Lock()
_COMUNI = {"modena": "36023"}
_BASE = "https://www.coobiz.it/aziende/"
_ERRORI = (ValueError, OSError, LookupError, web.http.client.HTTPException,
           TypeError, AttributeError, RecursionError, AssertionError)


def _leggi(url):
    try:
        return web._pagina_pubblica(url, limite=1_600_000)
    except _ERRORI:
        return "", ""


def _dati(html, tipo):
    for testo in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(testo)
            if isinstance(d, dict) and d.get("@type") == tipo:
                return d
        except (ValueError, RecursionError):
            continue
    return {}


def _scheda(url):
    finale, html = _leggi(url)
    if finale != url:
        return
    dati = _dati(html, "LocalBusiness")
    campi = dict(re.findall(r"<dt>([^<]+)</dt><dd>([^<]*)", html))
    sito = re.search(r'data-t="site" href="(https?://[^"]+)"', html)
    if not sito:
        return
    return (dati.get("name"), dati.get("address"), dati.get("vatID"),
            campi.get("Dipendenti"), campi.get("Fatturato"),
            re.sub("^http:", "https:", sito[1]), url)


def _indice(url):
    finale, html = _leggi(url)
    if finale != url:
        return []
    righe = _dati(html, "ItemList").get("itemListElement")
    if not isinstance(righe, list):
        return []
    return [r["url"] for r in righe[:10] if isinstance(r, dict) and
            re.fullmatch(r"https://www\.coobiz\.it/azienda/[a-z0-9-]+/co[0-9]+", str(r.get("url")))]


def elenca(zona, settori):
    if zona not in _COMUNI:
        return []
    base = _BASE + zona
    _, html = _leggi(base + "/c" + _COMUNI[zona] + "/1")
    indici = re.findall(r'href="(' + re.escape(base) + r'-[a-z-]+/c' + _COMUNI[zona] + r's\d+/1)"', html)
    urls = [u for settore in settori for u in dict.fromkeys(indici) if u.startswith(base+"-"+settore+"/")]
    with ThreadPoolExecutor(3) as pool:
        pagine = dict.fromkeys(u for lista in pool.map(_indice, urls[:5]) for u in lista)
        return [s for s in pool.map(_scheda, pagine) if s]


class _Pagina(HTMLParser):
    def __init__(self):
        super().__init__()
        self.testo, self.link, self.skip = [], [], None

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in {"script", "style", "svg", "noscript", "template"}:
            self.skip = tag
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if re.fullmatch(r"(?:https://[^/]+)?/?(?:it/)?(?:contatti|contacts?|chi-siamo|azienda|servizi|prodotti)(?:\.html?)?/?", href, re.I):
                self.link.append(href)

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None

    def handle_data(self, data):
        if not self.skip:
            self.testo.append(data)


def pagine(url, blocco):
    try:
        dominio = web._dominio(url)
        if not dominio or any(dominio == d or dominio.endswith("."+d) for d in blocco):
            return
        coda, visti = [url], set()
        for _ in range(3):
            if not coda:
                break
            u = coda.pop(0)
            finale, html = _leggi(u)
            if not finale or web._dominio(finale) != dominio or finale in visti:
                continue
            visti.update((u, finale))
            parser = _Pagina()
            parser.feed(html)
            yield finale, " ".join(" ".join(parser.testo).split())
            for link in parser.link[:60]:
                prossimo = urljoin(finale, link).split("#")[0]
                if (web._dominio(prossimo) == dominio and not urlsplit(prossimo).query
                        and prossimo not in visti and prossimo not in coda):
                    coda.append(prossimo)
    except _ERRORI:
        return


def _indice_locale(zona):
    """Solo dati pubblici. Rileggere sempre i siti anche a indice caldo."""
    import os
    import tempfile
    import time
    from pathlib import Path
    if zona not in _COMUNI:
        return []
    path = Path.home()/".cache"/"jarvis-mark"/("elenco-"+zona+".json")
    precedenti = []
    try:
        eta = time.time() - path.stat().st_mtime
        if 0 <= eta < 7*86400:
            dati = json.loads(path.read_text())
            if isinstance(dati, list) and all(isinstance(s, list) and len(s)==7 for s in dati):
                precedenti = dati
                if eta < 86400 and dati:
                    return dati
    except _ERRORI:
        pass
    nuovi = elenca(zona, ("meccanica", "elettronica", "cartotecnica", "casa"))
    if not nuovi or (precedenti and len(nuovi) < len(precedenti)*0.8):
        return precedenti
    try:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as t:
            json.dump(nuovi, t)
        os.replace(t.name, path)
    except OSError:
        pass
    return nuovi


def _verifica(scheda, zona, blocco, segnali):
    nome, sede, iva, fascia, ricavi, url, scheda_url = scheda
    if not isinstance(sede, dict) or str(sede.get("addressLocality")).lower() != zona:
        return
    if not all(isinstance(x, str) for x in (nome, iva, fascia, ricavi, url, scheda_url)):
        return
    if not re.fullmatch(r"https://www\.coobiz\.it/azienda/[a-z0-9-]+/co[0-9]+", scheda_url):
        return
    lim = re.fullmatch(r"da (\d+) a (\d+)", fascia)
    ml = re.fullmatch(r"[\d,]+\s*[–-]\s*(\d+(?:,\d+)?) \(Ml\. euro\)", ricavi.strip())
    if not (lim and ml and 0 < int(lim[1]) <= int(lim[2]) < 250 and float(ml[1].replace(",", ".")) <= 50):
        return
    if not re.fullmatch(r"\d{11}", iva) or not re.fullmatch(r"[\w &.'’/-]{2,130}", nome):
        return
    identita = indirizzo = fonte = segnale = ""
    for pagina, testo in pagine(url, blocco):
        if re.search(r"(?<!\d)"+iva+r"(?!\d)", testo):
            identita = pagina
        if re.search(r"\b\d{5}[\s,–-]+"+re.escape(zona)+r"\b", testo, re.I):
            indirizzo = pagina
        if not segnale:
            segnale = next((k for k in segnali if k != "contatti" and re.search(
                r"\b"+re.escape(k)+r"\b", testo, re.I)), "")
            if segnale:
                fonte = pagina
        if identita and indirizzo and segnale:
            return dict(nome=nome.split(" di ")[0], fonte=fonte,
                        evidenza=f"{zona.title()} · {segnale}", scheda=scheda_url,
                        segnale=segnale, addetti=fascia, fatturato=ricavi.strip(), fonte_sede=indirizzo,
                        fonte_identita=identita)


def cerca(zona, blocco, segnali):
    def controlla(s):
        try:
            return _verifica(s, zona, blocco, segnali)
        except _ERRORI:
            return None
    with _LOCK:
        schede = _indice_locale(zona)
    with ThreadPoolExecutor(6) as pool:
        return [r for r in pool.map(controlla, schede) if r]
