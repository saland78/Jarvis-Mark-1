"""Lettura locale selettiva di schede e messaggi. Nessuna credenziale o funzione di invio."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import os
import re
import sqlite3
from typing import NamedTuple
from urllib.parse import unquote

import posta_mac
from azioni_file import _directory, _leggi, AzioneFile
from calendario_jarvis import ROMA
from resoconto import _MITTENTE, _ESCLUDI, cliente

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}")
DOMINIO = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]{2,}")
CONDIVISI = {"gmail.com","googlemail.com","outlook.com","hotmail.com","hotmail.it","me.com","icloud.com",
              "yahoo.it","yahoo.com","libero.it","alice.it","virgilio.it","live.it","pec.it","andreadesign.it"}


def campi(testo, nome):
    return [v.split(" #")[0].strip(' "\'') for v in re.findall("^"+nome+r":[ \t]*([^\n]+)", testo, re.M|re.I)]


def campo(testo, nome):
    return next(iter(campi(testo, nome)), "")


def leggi(root, file):
    with _directory(root, file.relative_to(root).parts[:-1]) as fd:
        return (_leggi(fd, file.name, 600000)[0] or b"").decode()


def preventivo(testo):
    scadenze = set(campi(testo, "scadenza_aggiornata") or campi(testo, "scadenza"))
    esito = {"scadenza":"", "calcolata":False}
    try:
        if len(scadenze) == 1:
            esito["scadenza"] = date.fromisoformat(scadenze.pop()).isoformat()
        elif not scadenze:
            m = re.findall(r"(?im)^inviato il (\d\d/\d\d/\d{4})[^\n]{0,180}?valid[oa] (\d{1,3}) giorni",testo)
            if len(m)==1:
                inizio = datetime.strptime(m[0][0], "%d/%m/%Y").date()
                esito.update(scadenza=(inizio+timedelta(days=int(m[0][1]))).isoformat(),calcolata=True)
    except ValueError:
        pass
    return esito


def schede(root, account):
    contatti, errori = [], 0
    for gruppo in ("clienti","prospect"):
        base = root/"projects"/gruppo
        if not base.is_dir() or base.is_symlink() or base.parent.is_symlink():
            continue
        for cartella in sorted(base.iterdir()):
            if not cartella.is_dir() or cartella.is_symlink():
                continue
            for directory in (cartella/"00-anagrafica", cartella):
                if directory.is_symlink():
                    continue
                for file in sorted(directory.glob("*.md")):
                    if not re.fullmatch(r"(?:cliente|lead)-[\w .’'()-]+\.md",file.name):
                        continue
                    try:
                        t = leggi(root,file)
                        if not t:
                            continue
                        nome = campo(t,"title").split(",")[0] or file.stem.split("-",1)[1].replace("-"," ")
                        email = set()
                        for voce in campi(t,r"(?:email|e-mail|email_alternativa|mail)"):
                            email.update(EMAIL.findall(voce.lower()))
                        email = sorted(x for x in email if x != account and not x.endswith("@andreadesign.it"))
                        dom = re.match(r"(?:https?://)?(?:www\.)?([a-z0-9.-]+\.[a-z]{2,})\b",
                                       campo(t,r"(?:dominio|sito)").lower())
                        dominio = dom[1] if dom and dom[1] not in CONDIVISI else ""
                        preventivi = []
                        offerte = cartella/"02-preventivi-e-accordi"
                        if not offerte.is_symlink():
                            for f in offerte.glob("preventivo-*.md"):
                                if re.fullmatch(r"[\w .’'()-]+", f.stem):
                                    preventivi.append(dict(nota=f.stem,**preventivo(leggi(root,f))))
                        lead = file.name.startswith("lead-")
                        stato = campo(t,"status")
                        fase = "cliente" if not lead else {"persa":"persa","preventivo-inviato":"preventivo inviato",
                                "in-attesa":"in attesa","in-discussione":"in trattativa"}.get(stato,"opportunità")
                        contatti.append(dict(id=sha256(file.stem.encode()).hexdigest()[:20], nome=nome[:100],
                                             email=email, dominio=dominio, nota=file.stem, fase=fase,
                                             settore=campo(t,"settore")[:65],
                                             firmato=bool(re.match(r"^\d{4}-\d\d-\d\d",campo(t,"contratto_firmato"))),
                                             stato_fonte=(campo(t,"stato") or stato)[:125],
                                             canale=campo(t,"canale").split(" a ")[0][:48], preventivi=preventivi))
                    except (OSError,ValueError,AzioneFile):
                        errori += 1
    return contatti, errori


def _caselle(account, indice, utente):
    if not EMAIL.fullmatch(utente):
        raise ValueError("Indirizzo di posta non valido")
    with posta_mac._apri(account) as db:
        ids = db.execute("""SELECT DISTINCT a.ZIDENTIFIER FROM ZACCOUNT a
            JOIN ZACCOUNTTYPE t ON a.ZACCOUNTTYPE=t.Z_PK
            LEFT JOIN ZACCOUNT p ON a.ZPARENTACCOUNT=p.Z_PK
            WHERE a.ZACTIVE=1 AND t.ZIDENTIFIER='com.apple.account.IMAP'
              AND lower(coalesce(a.ZUSERNAME,p.ZUSERNAME))=?""",(utente,)).fetchall()
    if len(ids)!=1 or not ids[0][0]:
        raise OSError("Casella non univoca")
    base = "imap://"+ids[0][0]+"/"
    with posta_mac._apri(indice) as db:
        cartelle = [(unquote(url[len(base):]).lower(),i) for i,url in db.execute("SELECT rowid,url FROM mailboxes")
                    if url and url.lower().startswith(base.lower())]
    def unica(nomi):
        trovate = [v for k,v in cartelle if k in nomi]
        if len(trovate)!=1:
            raise OSError("Cartelle di posta assenti o ambigue")
        return trovate[0]
    if not utente.endswith("@gmail.com"):
        inbox = unica(("inbox",))
        inviati = unica(("sent","sent items","sent messages","posta inviata","inbox/sent","inbox.sent"))
        archivio = tuple(i for nome,i in cartelle if nome in ("archive","archivio","inbox/archive","inbox.archive"))
        return (inbox,inviati,*archivio),inviati,inbox
    return (unica(("[gmail]/tutti i messaggi","[gmail]/all mail")),
            unica(("[gmail]/posta inviata","[gmail]/sent mail")), unica(("inbox",)))


class MessaggioIndicizzato(NamedTuple):
    id: int
    ora: float
    inviata: bool
    mittente: str | None
    destinatario: str | None
    letta: bool
    oggetto: str | None
    anteprima: str | None


def corrispondenza(utente, archivi=None, *, indirizzi=(), originali=False):
    """Mail locale in sola lettura. Con originali=True restituisce i ROWID per gli EMLX."""
    account, indice = archivi or posta_mac._archivi()
    tutti, inviati, inbox = _caselle(account, indice, utente)
    with posta_mac._apri(indice) as db:
        if isinstance(tutti,tuple):
            # In archivio il verso dipende dal mittente. Niente bozze, spam o cestino.
            join = ""
            uscita = "(m.mailbox=? OR (m.mailbox!=? AND lower(a.address)=?))"
            arrivo = "m.mailbox=?"
            cartelle = tutti
            args = (inviati,inbox,utente,inbox,inviati,inbox,utente)
        else:
            join = """LEFT JOIN labels inv ON inv.message_id=m.rowid AND inv.mailbox_id=?
                      LEFT JOIN labels ricevuti ON ricevuti.message_id=m.rowid AND ricevuti.mailbox_id=?"""
            uscita = "inv.message_id IS NOT NULL"
            arrivo = "ricevuti.message_id IS NOT NULL"
            cartelle = (tutti,)
            args = (inviati,inbox)
        # L'indice Mail contiene un identificativo comune alle copie dello stesso messaggio.
        mid = "m.rowid"
        if not originali:
            colonne = {r[1] for r in db.execute("PRAGMA table_info(messages)")}
            if "message_id" in colonne:
                mid = "coalesce(nullif(m.message_id,0),'r'||m.rowid)"
        # I dettagli delle mail lette sono richiesti solo per indirizzi diretti univoci.
        dettagli=bool(indirizzi)
        condizione="1" if dettagli else "m.read=0"
        filtro=""
        if dettagli:
            posti=",".join("?" for _ in indirizzi)
            filtro=f"AND lower(coalesce(d.address,a.address)) IN ({posti})"
        query=f"""SELECT {mid},m.date_received,{uscita},
            a.address,d.address,m.read,s.subject,CASE WHEN {'1' if dettagli else '0'} OR ({arrivo} AND m.read=0
               AND m.date_received>=CAST(strftime('%s','now','-7 days') AS INTEGER)) THEN {"substr(p.summary,1,500)" if dettagli else "p.summary"} END
            FROM messages m {join}
            LEFT JOIN addresses a ON a.rowid=m.sender
            LEFT JOIN recipients r ON {uscita} AND r.message=m.rowid
            LEFT JOIN addresses d ON d.rowid=r.address
            LEFT JOIN subjects s ON s.rowid=m.subject LEFT JOIN summaries p ON p.rowid=m.summary AND {condizione}
            WHERE m.deleted=0 AND m.mailbox IN ({",".join("?" for _ in cartelle)})
              AND m.date_received>0 {filtro} ORDER BY m.date_received DESC,m.rowid DESC"""
        for ident,ts,inv,da,a,letto,oggetto,estratto in db.execute(query,(*args,*cartelle,*indirizzi)):
            if originali:
                yield MessaggioIndicizzato(ident, ts, bool(inv), da, a, bool(letto), oggetto, estratto)
            else:
                email = a if inv else da
                yield ident, ts, inv, email.lower() if email else None, letto, oggetto, estratto


def collega(contatti, utente, righe):
    return unisci(contatti, (utente,), lambda _: righe)


def unisci(contatti, utenti, leggi=None):
    """Deduplica per scheda e messaggio. Un errore non cancella la fonte disponibile."""
    leggi = leggi or corrispondenza
    per_mail, per_dominio = defaultdict(set), defaultdict(set)
    for c in contatti:
        for email in c["email"]:
            per_mail[email].add(c["id"])
        if c["dominio"] and c["dominio"] not in CONDIVISI:
            per_dominio[c["dominio"]].add(c["id"])
    scambi, richieste, fonti = {}, {}, {}
    for utente in utenti:
        locali, possibili, ultimo = {}, {}, 0
        try:
            for mid, ts, inviato, email, letto, oggetto, anteprima in leggi(utente):
                ultimo=max(ultimo,ts)
                if not email or email in utenti or not EMAIL.fullmatch(email) or _MITTENTE.search(email):
                    continue
                if not inviato and _ESCLUDI.search(oggetto or ""):
                    continue
                ids=per_mail.get(email) or per_dominio.get(email.rsplit("@",1)[1], set())
                if len(ids)!=1:
                    if not inviato and not letto and anteprima and cliente(email,oggetto,anteprima):
                        possibili[mid]=dict(email=email,quando=_ora(ts),casella=utente)
                    continue
                chiave=(next(iter(ids)),mid)
                if chiave in locali and (email not in per_mail or locali[chiave]["criterio"]=="indirizzo"):
                    continue
                locali[chiave]=dict(quando=_ora(ts),tipo="inviata" if inviato else "ricevuta",
                                    criterio="indirizzo" if email in per_mail else "dominio",
                                    letta=bool(letto),casella=utente,istante=ts)
        except (OSError,ValueError,sqlite3.Error,OverflowError):
            fonti[utente]=dict(stato="non disponibile",associati=None,richieste=[])
            continue
        fonti[utente]=dict(stato="ok",ultimo=_ora(ultimo) if ultimo else "",associati=len(locali),
                           diretti=sum(x["criterio"]=="indirizzo" for x in locali.values()),
                           richieste=list(possibili.values())[:20])
        richieste.update(possibili)
        for chiave,x in locali.items():
            if chiave not in scambi or (x["criterio"]=="indirizzo" and scambi[chiave]["criterio"]!="indirizzo"):
                scambi[chiave]=x
    ok=sum(f["stato"]=="ok" for f in fonti.values())
    storie=defaultdict(list)
    for (ident,mid),evento in scambi.items():
        storie[ident].append(evento)
    for c in contatti:
        storia=sorted(storie[c["id"]],key=lambda x:x["istante"],reverse=True)
        collegabile=any(len(per_mail[x])==1 for x in c["email"]) or len(per_dominio.get(c["dominio"],()))==1
        c.update(messaggi=len(storia) if collegabile and (storia or ok==len(utenti)) else None,scambi=storia[:12],
                 diretti=sum(x["criterio"]=="indirizzo" for x in storia))
    return dict(stato="ok" if ok==len(utenti) else "parziale" if ok else "non disponibile",
                caselle=fonti,ultimo=max((x.get("ultimo","") for x in fonti.values()),default=""),
                associati=len(scambi) if ok else None,diretti=sum(c["diretti"] for c in contatti) if ok else None,
                richieste=sorted(richieste.values(),key=lambda x:x["quando"],reverse=True)[:20])


def _ora(ts):
    return datetime.fromtimestamp(ts,ROMA).strftime("%Y-%m-%d %H:%M")


def importi_storici(root, contatti):
    """Mai dedurre un incasso dal registro. Separa ogni annualità e fonte."""
    indice = {}
    for c in contatti:
        nota = c["nota"]
        if nota:
            indice[nota] = c if nota not in indice else None
    try:
        with _directory(root,("data",)) as fd, os.scandir(fd) as entrate:
            registri=sorted((e.name for e in entrate if re.fullmatch(r"fatturato-(?:19|20)\d{2}\.md",e.name)
                             and e.is_file(follow_symlinks=False)),reverse=True)
    except FileNotFoundError:
        return
    for nome in registri:
        f=root/"data"/nome
        _importi_registro(leggi(root,f),f.stem,indice)


def _importi_registro(testo, fonte, indice):
    viste = set()
    tabella=False
    for riga in testo.splitlines():
        if riga.startswith("| Cliente"):
            tabella=riga.startswith("| Cliente | Importo | Incassato |")
        elif not riga.startswith("|"):
            tabella=False
        if not tabella:
            continue
        m=re.match(r"^\| \[\[(cliente-[\w-]+)\]\](?:, \[\[(progetto-[\w-]+)\]\])? \| € ([\d.]+(?:,\d\d)?) \|",riga)
        if not m or not indice.get(m[1]) or not re.fullmatch(r"\d{1,3}(?:\.\d{3})*(?:,\d{2})?|\d{1,7}",m[3]):
            continue
        if riga in viste:
            continue
        viste.add(riga)
        indice[m[1]].setdefault("storico",[]).append(dict(fonte=fonte, anno=int(fonte[-4:]), progetto=m[2] or "",
                                    importo=float(m[3].replace(".","").replace(",","."))))
