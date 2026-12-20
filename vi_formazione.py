"""Apprendimento vincolato a fonti fisse e verifiche ripetibili in sola lettura."""

import csv
import hashlib
import io
import json
import re
import time
from urllib import request
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import azioni_file as file
import esperienza_locale
from archivio_locale import connessione
from comprensione import parole
from vi_correzioni import mostra

_FONTI = {
    "sitemap": "https://www.sitemaps.org/protocol.html",
    "json": "https://www.rfc-editor.org/rfc/rfc8259.txt",
    "csv": "https://www.rfc-editor.org/rfc/rfc4180.txt",
}
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS vi_procedure (
    tema TEXT PRIMARY KEY, fonte TEXT, data INTEGER, impronta TEXT, parametri TEXT)""",
)
_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_MAPPA = '<urlset xmlns="' + _NS[1:-1] + '"><url><loc>https://example.org/</loc></url></urlset>'
_PROVE = {
    "sitemap": [
        (_MAPPA, True),
        (_MAPPA.replace("https://", "file://"), False),
        (_MAPPA.replace("loc", "missing"), False),
        ("<urlset/>", False),
    ],
    "json": [('{"totale": 1}', True), ('{"a":1,"a":2}', False), ("[NaN]", False), ("{", False)],
    "csv": [('a,b\n1,"x,y"', True), ("a,b\n1", False), ('a,b\n1,"', False), ("", False)],
}


class SenzaRinvio(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Origine cambiata")


def scarica(tema):
    with request.build_opener(SenzaRinvio).open(_FONTI[tema], timeout=7) as r:
        dati = r.read(1000001)
        if r.status != 200 or len(dati) > 1000000:
            raise ValueError("Fonte incompleta")
        return dati.decode("utf-8")


def estrai(tema, documento):
    t = " ".join(re.sub("<[^>]*>", " ", documento).split())
    if tema == "sitemap":
        m = re.search(r"no more than ([\d,]+) URLs and must be no larger than \d+MB \(([\d,]+) bytes", t)
        if m:
            return dict(zip(("url", "byte"), (int(x.replace(",", "")) for x in m.groups())))
    if tema == "csv" and "Each line should contain the same number of fields" in t:
        return {"colonne": "uniformi"}
    if (
        tema == "json"
        and "Infinity and NaN) are not permitted" in t
        and "names within an object SHOULD be unique" in t
    ):
        return {"numeri": "finiti", "nomi": "univoci"}
    raise ValueError("Regola non trovata")


def controlla(tema, p, testo):
    def univoci(coppie):
        d = dict(coppie)
        if len(d) != len(coppie):
            raise ValueError
        return d

    def vietato(_):
        raise ValueError

    try:
        if tema == "json":
            json.loads(testo, object_pairs_hook=univoci, parse_constant=vietato)
            return True, "Sintassi JSON valida e chiavi univoche."
        if tema == "csv":
            lettore = csv.reader(io.StringIO(testo, newline=""), strict=True)
            n = len(next(lettore, []))
            if n and all(len(r) == n for r in lettore):
                return True, f"CSV con {n} colonne uniformi."
            return False, "File vuoto o numero di colonne variabile."
        if tema == "sitemap" and "<!" not in testo and len(testo.encode()) <= p["byte"]:
            root = ET.fromstring(testo)
            if root.tag != _NS + "urlset" or not 1 <= len(root) <= p["url"]:
                return False, "Radice, spazio dei nomi o numero di URL non validi."
            hosts = set()
            for u in root:
                loc = u.findall(_NS + "loc")
                x = urlsplit((loc[0].text or "").strip()) if len(loc) == 1 else None
                if u.tag != _NS + "url" or not x or x.scheme not in ("https", "http") or not x.hostname:
                    return False, "Manca un indirizzo HTTP o HTTPS completo."
                hosts.add(x.hostname)
            if len(hosts) == 1:
                return True, f"{len(root)} indirizzi completi sullo stesso dominio."
            return False, "Controllare la presenza di più domini."
    except (ValueError, RecursionError, csv.Error, ET.ParseError):
        pass
    return False, "Controllo non superato. Verifichi sintassi, formato e requisiti della procedura."


def collauda(tema, p):
    attesi = {
        "sitemap": {"url": 50000, "byte": 52428800},
        "json": {"numeri": "finiti", "nomi": "univoci"},
        "csv": {"colonne": "uniformi"},
    }
    return p == attesi[tema] and all(controlla(tema, p, t)[0] == ok for t, ok in _PROVE[tema])


def acquisisci(db, tema, aggiorna=False):
    ora = int(time.time())
    with connessione(db, _SCHEMA) as c:
        r = c.execute("SELECT * FROM vi_procedure WHERE tema=?", (tema,)).fetchone()
    if not aggiorna and r and r["fonte"] == _FONTI[tema] and 0 <= ora - r["data"] < 30 * 86400:
        p = json.loads(r["parametri"])
        if collauda(tema, p):
            return p, dict(r)
    pagina = scarica(tema)
    p = estrai(tema, pagina)
    if not collauda(tema, p):
        raise ValueError("Verifiche fallite")
    voce = dict(
        tema=tema,
        fonte=_FONTI[tema],
        data=ora,
        impronta=hashlib.sha256(pagina.encode()).hexdigest(),
        parametri=json.dumps(p),
    )
    with connessione(db, _SCHEMA) as c:
        c.execute("INSERT OR REPLACE INTO vi_procedure VALUES(:tema,:fonte,:data,:impronta,:parametri)", voce)
    return p, voce


def descrivi(r):
    data = time.strftime("%d/%m/%Y", time.localtime(r["data"]))
    return (
        f"{r['tema'].upper()} · {data} · 4 prove superate all’acquisizione\n{r['fonte']}\n"
        f"Regole · {r['parametri']}\nSHA-256 · {r['impronta']}"
    )


def gestisci(env, db, frase, remoto):
    c = parole(frase)
    if c in ("procedure apprese", "mostrami le procedure apprese", "elenca le procedure apprese"):
        with connessione(db, _SCHEMA) as con:
            voci = [descrivi(r) for r in con.execute("SELECT * FROM vi_procedure ORDER BY tema")]
        return mostra(
            "Procedure locali",
            f"Procedure registrate sul Mac, {len(voci)}.",
            "\n\n".join(voci) or "Nessuna procedura acquisita.",
        )
    m = re.fullmatch(
        r"(?:impara (?:a |come )?(?:controllare|verificare|validare)|(?:aggiorna|collauda|impara) la procedura)"
        r" (?:(?:un|una|la|il|file|per|i) )*(sitemap|csv|json)(?: xml)?",
        c,
    )
    f = re.fullmatch(
        r"(?:verifica|controlla|valida) (?:il )?(?:file )?(.+\.(json|csv|xml))(?: nei documenti)?[.!?]?",
        frase,
        re.I,
    )
    if not m and not f:
        if c.startswith(
            ("impara a controllare ", "impara a verificare ", "impara a validare ", "impara la procedura ")
        ):
            return (
                "Signore, manca un collaudo per questo argomento. Posso verificare sitemap XML, CSV e JSON.",
                {},
            )
        return None
    if remoto:
        return "Signore, avvii la verifica sul Mac.", {}
    testo = None
    if f:
        tema = f[2].lower()
        if tema == "xml":
            if "sitemap" not in f[1].lower():
                return "Signore, il controllo XML è disponibile per le sitemap.", {}
            tema = "sitemap"
        try:
            cmd = file._LETTURA.fullmatch("leggi il file " + f[1] + " nei documenti")
            root, rel, _ = file._percorso(cmd, env.get("JARVIS_AREA_LETTURA"), None)
            with file._directory(root, rel.parts[:-1]) as fd:
                raw, _ = file._leggi(fd, rel.name, file._LIMITE_LETTURA)
            if raw is None:
                raise ValueError
            testo = raw.decode("utf-8-sig")
        except (OSError, ValueError):
            return "Signore, verifichi il percorso nei Documenti. Accetto file UTF-8 fino a un megabyte.", {}
    else:
        tema = m[1]
    try:
        p, r = acquisisci(db, tema, c.startswith("aggiorna "))
    except (ValueError, OSError):
        esperienza_locale.registra(db, "Procedura " + tema, "fallita")
        return "Signore, fonte non verificata o collaudo fallito. Nessuna nuova procedura adottata.", {}
    msg = f"Procedura {tema.upper()} verificata su quattro casi di prova."
    if testo is None:
        esperienza_locale.registra(db, "Procedura " + tema, "collaudata")
    else:
        ok, msg = controlla(tema, p, testo)
        esperienza_locale.registra(db, "Controllo " + tema, "riuscita" if ok else "formato")
        msg = ("Verifica superata. " if ok else "Da rivedere. ") + msg
    return mostra(
        "Verifica locale · " + tema.upper(),
        msg,
        msg + "\n\n" + descrivi(r) + "\nControlli parziali in sola lettura.",
    )
