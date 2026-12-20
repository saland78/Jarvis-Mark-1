"""Indice privato incrementale. Persistono solo impronte, mai foto né righe OCR."""
import base64
import hashlib
import os
from pathlib import Path
import sqlite3
import threading
import queue
import logging
import time
from contextlib import closing
from . import ricerca_allegati as mac, file_vault_wa as vault, ocr_documenti

FOTO={'.jpg','.jpeg','.png'}
_STOP=set("""a ad di da dal dai dalla dello della del dei delle gli i un uno una l d e con che si vede nella nel per su sul sulla il la le lo mi del stesso stessa degli allo nell all al alla in cui ci sono c dove
file nota foto fotografia immagine scatto documento documenti mac mio mia cartella progetto cliente relativo relativa riguarda riguardante parla scritto scritta scritte contiene contenente titolo intitolato chiamato chiama nome raffigura ritrae quel quella quello questo questa qui qua grazie favore whatsapp mandami mandamelo mandamela girami inviamelo inviamela inviami cercami trovami cerca trova come originale chat scarica mandare visibile testo download downloads documents""".split())
_SIN={'fotografia':'foto','immagine':'foto','disegni':'disegno','illustrazioni':'illustrazione','orario':'orari',
      'natalizi':'natale','natalizie':'natale','natalizio':'natale','preventivi':'preventivo','fatture':'fattura',
      'bici':'bicicletta','automobile':'auto','macchina':'auto','cagnolino':'cane','gattino':'gatto',
      'fiori':'fiore','montagne':'montagna','alberi':'albero','persone':'persona','proposta':'offerta','illustrations':'illustrazione'}

def parole(s):
    return {_SIN.get(w,w) for w in mac._parole(s) if w not in _STOP and len(w)<=60}

def firma(p):
    s=p.lstat()
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]

def _id(p,st):
    return hashlib.sha256(os.fsencode(p)+str((st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)).encode()).digest()

def apri():
    root=Path.home()/'.jarvis'/'indice-chat'
    root.mkdir(exist_ok=True,mode=0o700)
    if root.is_symlink() or root.stat().st_uid!=os.getuid():raise PermissionError
    con=sqlite3.connect(root/'termini.sqlite3',timeout=2)
    con.execute('create table if not exists indice(k blob primary key, termini text, ora integer)')
    con.execute("create table if not exists esclusi(k blob primary key, motivo text, ora integer)")
    con.execute("create table if not exists rinvia(k blob primary key, fino integer)")
    return con

def impronta(w):
    return hashlib.sha256(w.encode()).hexdigest()[:24]

def elenca(solo_vault=False):
    v=vault.radice()
    roots=(v,) if solo_vault else (v,*mac._RADICI)
    visti=set()
    for root in roots:
        try:
            for p,st in mac._nomi(root,float('inf'),set(),vault._TIPI if root==v else None):
                if p in visti:continue
                visti.add(p)
                yield p,st,_id(p,st)
        except OSError:continue

_inventario=()
_scadenza=0
_lock=threading.Lock()

def inventario():
    global _inventario,_scadenza
    with _lock:
        if time.monotonic()>=_scadenza:
            _inventario=tuple(elenca())
            _scadenza=time.monotonic()+45
        return _inventario

def carica(p):
    return (vault if p.is_relative_to(vault.radice()) else mac).carica(p)

class Miniatura(ValueError):
    pass

def indicizza(con,p,k,lettore=None):
    ext=p.suffix.lower()
    categorie=None
    try:
        if ext=='.md':
            raw=base64.b64decode(vault.carica(p)['base64'])
            t=raw.decode('utf-8-sig')
        else:
            _,_,raw=mac._apri(p)
            if ext in FOTO:
                if ext==".png" and len(raw)>=24 and min(int.from_bytes(raw[n:n+4],"big") for n in (16,20))<32:
                    raise Miniatura()
                if lettore:
                    t=lettore.leggi(raw)
                    categorie=t.partition('\n')[0]
                else:t=ocr_documenti._elabora(raw,ext,('--indice',))
            elif ext=='.xlsx':t=''
            else:t=mac._testo(p,raw)
        if _id(p,p.lstat())!=k:return set()
        termini=parole(t[:150000]) if not mac._DATI.search(t) else set()
    except (ValueError,OSError) as exc:
        if lettore is not None:
            motivo=None
            if isinstance(exc,Miniatura):motivo="miniatura"
            elif isinstance(exc,PermissionError) and "potenzialmente riservati" in str(exc):motivo="riservato"
            elif isinstance(exc,UnicodeError) or "tipo dichiarato" in str(exc):motivo="formato"
            with con:
                if motivo:
                    con.execute("insert or replace into esclusi values(?,?,?)",(k,motivo,int(time.time())))
                    con.execute("delete from rinvia where k=?",(k,))
                else:
                    con.execute("insert or replace into rinvia values(?,?)",(k,int(time.time())+1200))
        return set()
    if categorie is not None:
        from . import soggetti
        verificati=soggetti.controlla(raw,categorie,t.partition('\n')[2])
    chiavi={impronta(w) for w in termini}
    with con:
        con.execute('insert or replace into indice values(?,?,?)',(k,' '.join(sorted(chiavi)),int(time.time())))
        con.execute("delete from rinvia where k=?",(k,))
        con.execute("delete from esclusi where k=?",(k,))
        if categorie is not None:
            from . import soggetti
            soggetti.salva(con,k,categorie,verificati)
    return chiavi

def _opera(stop,lavori,fine):
    from .vision_indice import Lettore
    with closing(apri()) as con, closing(Lettore()) as lettore:
        while not stop.is_set() and time.monotonic()<fine:
            try:p,k=lavori.get_nowait()
            except queue.Empty:return
            try:
                if con.execute("select 1 from indice where k=?",(k,)).fetchone():continue
                indicizza(con,p,k,lettore)
            except (OSError,ValueError,sqlite3.Error) as e:
                logging.warning("Indicizzazione rinviata: %s",type(e).__name__)
                stop.wait(1)

def aggiorna(stop):
    # La firma stabile è il checkpoint. Una transazione per elemento,
    # anche se i due lettori terminano in ordine diverso.
    if stop.wait(5):return
    from . import semantica
    semantica.avvia(stop)
    while not stop.is_set():
        try:
            with closing(apri()) as con:
                from . import soggetti
                soggetti.prepara(con)
                con.execute('pragma journal_mode=WAL')
                con.execute('create table if not exists rinvia(k blob primary key, fino integer)')
                with con:con.execute('delete from rinvia where fino<=?',(int(time.time()),))
                presenti={k for _,_,k in inventario()}
                if presenti:
                    # Un cambio di firma riapre il file. Evita tentativi ripetuti
                    # su voci obsolete o bloccate dai controlli locali.
                    with con:
                        scarti=[(k,) for k, in con.execute("select k from rinvia") if k not in presenti]
                        con.executemany("delete from rinvia where k=?",scarti)
                        con.execute("delete from rinvia where k in (select k from esclusi union select k from indice)")
                scaduti=[(k,) for k, in con.execute("select k from indice where ora<?",(int(time.time())-30*86400,)) if k not in presenti]
                if scaduti and presenti:
                    with con:con.executemany("delete from indice where k=?",scaduti)
                obsoleti=[(k,) for k, in con.execute("select k from soggetti where ora<?",(int(time.time())-30*86400,)) if k not in presenti]
                if obsoleti and presenti:
                    with con:
                        con.executemany("delete from soggetti where k=?",obsoleti)
                        con.executemany("delete from verifica_oggetti where k=?",obsoleti)
                vecchi={k for k, in con.execute('select k from indice except select k from soggetti')}
                pendenti=[(p,k) for p,_,k in inventario() if k in vecchi and p.suffix.lower() in FOTO]
                fatti={k for k, in con.execute('select k from indice union select k from rinvia union select k from esclusi')}
                v=vault.radice()
                coda=sorted((x for x in inventario() if x[2] not in fatti),
                    key=lambda x:(x[0].suffix.lower() not in FOTO,not x[0].is_relative_to(v),-x[1].st_mtime))
                # Alterna i documenti alle immagini per non fare attendere i nuovi PDF.
                lavori=queue.SimpleQueue()
                foto=[(p,k) for p,_,k in coda if p.suffix.lower() in FOTO]
                altri=[(p,k) for p,_,k in coda if p.suffix.lower() not in FOTO]
                for n in range(max((len(foto)+3)//4,len(altri))):
                    for elemento in foto[n*4:n*4+4]:lavori.put(elemento)
                    if n<len(altri):lavori.put(altri[n])
                fine=time.monotonic()+300
                def esegui():
                    try:_opera(stop,lavori,fine)
                    except Exception:logging.exception("Lettore indice arrestato")
                lettori=[threading.Thread(target=esegui,daemon=True,name=f"vision-{n}") for n in range(2)]
                if pendenti:
                    lettori.append(threading.Thread(target=soggetti.recupera,args=(stop,fine,pendenti),
                                                     daemon=True,name="recupera-soggetti"))
                for t in lettori:t.start()
                for t in lettori:t.join()
                if stop.wait(60 if not coda else 1):return
        except (OSError,ValueError,sqlite3.Error) as e:
            logging.warning("Ripresa indice: %s",type(e).__name__)
            if stop.wait(15):return

def cerca(query,solo_vault=False,foto=False,contesto=None):
    tokens=set(mac._parole(query))
    tipi={'.'+w for w in tokens if '.'+w in vault._TIPI}
    if foto and not tipi:tipi=FOTO
    if "nota" in tokens and not tipi:tipi={".txt",".md"}
    if "documento" in tokens and not tipi:tipi=set(vault._TIPI)-FOTO
    termini=parole(query)-{x[1:] for x in tipi}
    if not termini or mac._ESCLUSI.search(' '.join(termini)):return []
    risultati=[]
    possibili=[]
    with closing(apri()) as con:
        esclusi={k for k, in con.execute("select k from esclusi")}
        noti=dict(con.execute("select k,termini from indice"))
        codici={w:impronta(w) for w in termini}
        v=vault.radice()
        for p,st,k in inventario():
            if k in esclusi:continue
            if solo_vault and not p.is_relative_to(v):continue
            if tipi and p.suffix.lower() not in tipi:continue
            if 'download' in tokens or 'downloads' in tokens:
                if not p.is_relative_to(mac._RADICI[3]):continue
            nome=parole(p.stem)
            luogo=parole(' '.join(p.parent.parts[4:]))
            indizi=termini & (nome|luogo)
            mancanti={codici[w] for w in termini-indizi}
            vicino=contesto and p.parent==contesto.parent
            if mancanti and k in noti:
                if not all(c in noti[k] for c in mancanti):continue
            if not mancanti or k in noti:
                try:
                    if _id(p,p.lstat())!=k:continue
                except OSError:continue
                livello=3 if nome==termini else 2 if termini<=nome else 1
                risultati.append((livello,len(indizi),st.st_mtime,p))
            elif k not in noti:
                possibili.append((len(indizi),bool(vicino),p.parent==mac._RADICI[0],st.st_mtime,p,k,mancanti))
        if not risultati:
            fine=time.monotonic()+9
            for n,_,_,mt,p,k,mancanti in sorted(possibili,reverse=True)[:12]:
                if time.monotonic()>fine:break
                if mancanti<=indicizza(con,p,k):risultati.append((1,n,mt,p))
    if not risultati:return []
    risultati.sort(reverse=True)
    return [p for livello,_,_,p in risultati if livello==risultati[0][0]][:5]
