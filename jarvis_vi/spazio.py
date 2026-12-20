"""Confronto locale fra regioni della stessa foto. Posizioni dal punto di vista di chi guarda."""
import io
from collections import OrderedDict
from threading import Lock
import re
from PIL import Image, ImageOps
from . import indice_chat as idx

RE = re.compile(r"\b(?:alla |a |sulla |sul |in |sullo )?(sinistra|destra|davanti|dietro|primo piano|sfondo)\b")
VERSO = {"sinistra":-1,"destra":1,"davanti":1,"dietro":-1,"primo piano":1,"sfondo":-1}

def interpreta(q,concetti):
    q=q.replace("’"," ").replace("‘"," ")
    occ=list(RE.finditer(q))
    if not occ:return None
    if len(occ)>2:return ()
    m=occ[0]
    asse="x" if m[1] in ("destra","sinistra") else "profondita"
    verso=VERSO[m[1]]
    def nomi(s):
        return [w for token in s.split() for w in concetti(token) if not w.startswith("@") and w not in {"blue","red","white","yellow","green"}]
    prima=nomi(re.sub(r"\b(bottiglia|bicchiere) di (?:vino|acqua)\b",r"\1",q[:m.start()]))
    dopo=nomi(q[m.end():occ[1].start() if len(occ)>1 else None])
    if len(occ)==2:
        n=occ[1]
        if (n[1] in ("destra","sinistra"))!=(asse=="x") or VERSO[n[1]]==verso:return ()
        if not prima:prima,dopo=dopo,nomi(q[n.end():])
        elif not dopo:dopo=nomi(q[n.end():])
        if not prima or not dopo:return ()
    elif not prima and dopo and re.match(r" (?:di |del|dell|al|alla)",q[m.end():]):
        if len(dopo)!=2:return ()
        prima,dopo=[dopo[1]],[dopo[0]]
    if not prima and dopo:prima,dopo=dopo,[]
    if not prima or (dopo and prima[-1]==dopo[0]):return ()
    return asse,verso,prima[-1],dopo[0] if dopo else None

def zone(raw,asse,lettore):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>40000000:raise ValueError
        im.draft("RGB",(900,900))
        img=ImageOps.exif_transpose(im).convert("RGB")
    img.thumbnail((900,900))
    w,h=img.size
    for quota in (.50,.65):
        dx,dy=round(w*quota),round(h*quota)
        boxes=((0,0,dx,h),(w-dx,0,w,h)) if asse=="x" else ((0,0,w,dy),(0,h-dy,w,h))
        for box in boxes:
            buf=io.BytesIO()
            img.crop(box).save(buf,"JPEG",quality=92)
            punteggi={}
            for r in lettore.leggi(buf.getvalue()).splitlines():
                nome,_,val=r.partition(":")
                if val:
                    for k in idx.parole(nome):punteggi[k]=max(float(val),punteggi.get(k,0))
            yield punteggi

# Memoria limitata ai punteggi, senza file o percorsi.
_cache=OrderedDict()
_lock=Lock()
def corrisponde(raw,digest,rel,lettore):
    from . import profondita
    key=(digest,rel[0],rel[2:])
    with _lock:gruppi=_cache.get(key)
    if gruppi is None:
        try:gruppi=profondita.analisi(raw,rel,lettore)
        except Exception as errore:
            raise RuntimeError("Analisi spaziale non disponibile") from errore
        with _lock:
            _cache[key]=gruppi
            if len(_cache)>128:_cache.popitem(last=False)
    return profondita.confronto(gruppi,rel)
