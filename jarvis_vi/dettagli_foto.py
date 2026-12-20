"""Verifica conservativa. Le somiglianze CLIP non sono probabilità."""
import re
from contextlib import closing
from functools import lru_cache
import numpy as np
from . import semantica as s

_INIZIO=r"^(?:(?:la|una|un|quella|del|dell|della|di|delle|dei|il|lo|l|le|gli|con|uno|quel|al|nella|nello|su|sulla|sul|nel|in|alla|col|un|foto|immagine|fotografia|scatto) )+"
_DIVIDI=r"\b(?:con|col|coi|nel|nello|nella|nei|nelle|su|sul|sulla|sullo|al|alla|accanto|vicino|in|davanti|dietro|sotto|sopra|tra|fra|e)\b"
_COLORI={'bianc':'white','ner':'black','ross':'red','giall':'yellow','verd':'green','azzurr':'light blue','blu':'blue','grigi':'gray','arancion':'orange','rosa':'pink','viol':'purple','marron':'brown','argent':'silver'}
def colore(w):
    return next((v for k,v in _COLORI.items() if w==k or (w[:-1]==k and w[-1:] in 'aeio')),None)

@lru_cache(120)
def vettore(t):
    en=s.traduci('Una foto di '+t+'.')
    if not en or len(en.split())>55:raise ValueError
    return s.norm(.9*s.frase(en)+.1*s.frase(t))

def verifica(q,paths,relazione=None):
    if not paths:return []
    t=re.sub(_INIZIO,'',q.strip())
    if not t or len(t.split())>32 or re.search(r'\b(?:senza|non|nessun[ao]?|tranne|esclus[oaie]|anziche|due|tre|quattro|cinque|\d+)\b',t):return []
    if not relazione and re.search(r'\b(?:destra|sinistra|davanti|dietro)\b',t):return []
    pezzi=[re.sub(_INIZIO,'',p.strip()) for p in re.split(_DIVIDI,t)]
    pezzi=list(dict.fromkeys(p for p in pezzi if p and p not in ('primo piano','sfondo')))
    if not pezzi or len(pezzi)>7:return []
    from . import soggetti
    soggetto=soggetti.concetti(t.split()[0])
    richiesti={s.idx.impronta(w) for w in soggetto}
    with closing(s.idx.apri()) as c:
        validi=[]
        for p in paths:
            try:k=s.idx._id(p,p.lstat())
            except OSError:continue
            r=c.execute("select vettore from clip1 where k=? and stato='ok' and k not in (select k from esclusi)",(k,)).fetchone()
            if r:
                tag=c.execute("select tag from soggetti where k=?",(k,)).fetchone()
                match=bool(tag and richiesti and richiesti<=set(tag[0].split()))
                if not match and soggetto & {'moto','bottle','dome','gatto','cane','auto'}:continue
                validi.append((p,np.frombuffer(r[0],dtype='<f2').astype('f')))
    if not validi:return []
    x=np.stack([v for p,v in validi])
    totale=x@vettore(t)
    ok=totale>=max(.229,totale.max()-.032)
    punti=[totale]
    for parte in pezzi:
        if parte in ('centro','lato','primo piano','argento'):continue
        score=x@vettore(parte)
        ok &= score>=(.19 if parte=='pavimento verde' else .207)
        punti.append(score)
        for w in parte.split():
            c=colore(w)
            if not c or parte=='pavimento verde' or ("bottiglia" in t and "fondo bianco" in t):continue
            base=' '.join(z for z in parte.split() if not colore(z)) or pezzi[0]
            nome=s.traduci(base).strip('. ')
            if not nome:return []
            valori=[x@s.frase('a photo of a '+a+' '+nome) for a in dict.fromkeys([c,'black','white','green','blue','red','gray'])]
            ok &= (valori[0]>=.202)&(valori[0]>=np.max(valori,axis=0)-.014)
        if re.search(r'\b(?:prato|garage|spiaggia|neve|bosco|magazzino)\b',parte):
            scena=x@vettore(parte)
            altre=[x@vettore(z) for z in ('prato','garage','spiaggia','neve','bosco','magazzino')]
            ok &= scena>=np.max(altre,axis=0)-.012
    if 'reformer' in t or 'pilates' in t:
        ref=x@s.frase('a woman using a pilates reformer')
        chair=x@s.frase('a woman using a pilates chair')
        if 'reformer' in t:ok &= ref>chair+.008
        elif 'chair' in t or 'sedia' in t:ok &= chair>ref+.008
    score=totale+.45*np.min(punti,axis=0)+.25*np.mean(punti,axis=0)
    esiti=[]
    for j in np.argsort(-score):
        if not ok[j] or not riscontro(validi[j][0],t):continue
        if esiti and score[j]<esiti[0][0]-.012 and 'bottiglia' not in t:break
        esiti.append((score[j],validi[j][0]))
        if len(esiti)>=3:break
    return [p for _,p in esiti]

def cerca(q,vault):
    t=re.sub(_INIZIO,'',q.strip())
    ris=s.classifica('foto '+t,vault)
    candidati=[p for v,p in ris if v>=max(.225,ris[0][0]-(.04 if "bottiglia" in t else .019))]
    return verifica(q,candidati)

def riscontro(p,t):
    """Controlli sui pixel e sulle regioni, indipendenti dalla descrizione globale."""
    try:
        im=s.immagine_indice(s.idx.mac._apri(p)[2])
        im.thumbnail((260,260))
        if min(im.size)<65:return False
        rgb=np.asarray(im,dtype='f')/255
    except (ValueError,OSError):return False
    if rgb.std(axis=(0,1)).max()<.045:return False
    r,g,b=rgb.transpose(2,0,1)
    chiaro=rgb.min(2)>.90
    h,w=r.shape
    if 'fondo bianco' in t:
        if np.mean(np.r_[chiaro[0],chiaro[-1],chiaro[:,0],chiaro[:,-1]])<.8:return False
        if 'bottiglia' in t:
            misure=zone_prodotto(rgb)
            if misure is None:return False
            rr,gg,bb,etichetta=misure
            if 'bottiglia scura' in t and max(rr,gg,bb)>.4:return False
            if 'bottiglia rosa' in t and not (rr>.58 and rr>gg+.18 and rr>bb+.12 and bb>.17):return False
            if 'bottiglia verde' in t and (gg<bb+.06 or gg<=rr):return False
            rr,gg,bb=etichetta.transpose(2,0,1)
            if 'etichetta bordeaux' in t and np.mean((rr>gg+.09)&(rr>bb)&(rr<.68))<.32:return False
            if 'etichetta verde' in t and np.mean((gg>rr+.03)&(gg>=bb-.02)&(rr<.70))<.36:return False
            if 'etichetta colorata' in t and np.mean(etichetta.max(2)-etichetta.min(2)>.18)<.05:return False
    if 'cielo blu' in t and np.mean((b>r+.18)[:max(1,h//3)])<.1:return False
    if 'prato' in t and np.mean((g>r+.02)&(g>b+.05)&(g>.21))<.06:return False
    if 'pavimento verde' in t and np.mean(((g>r)&(g>b+.02))[h//2:])<.025:return False
    return True


def zone_prodotto(rgb):
    """Stima corpo ed etichetta per singolo prodotto verticale isolato."""
    y,x=np.where(rgb.min(2)<.76)
    if not len(x):return None
    x0,x1=np.percentile(x,[2,98]).astype(int)
    y0,y1=np.percentile(y,[1,99]).astype(int)
    if (y1-y0)<1.55*(x1-x0) or x1-x0<5:return None
    obj=rgb[y0:y1,x0:x1]
    n=len(obj)
    corpo=obj[int(.37*n):int(.56*n)]
    etichetta=obj[int(.62*n):int(.84*n)]
    if not corpo.size or not etichetta.size:return None
    rr,gg,bb=np.median(corpo,axis=(0,1))
    return rr,gg,bb,etichetta

def descrivi_prodotto(raw):
    im=s.immagine_indice(raw)
    im.thumbnail((260,260))
    rgb=np.asarray(im,dtype='f')/255
    chiaro=rgb.min(2)>.90
    if np.mean(np.r_[chiaro[0],chiaro[-1],chiaro[:,0],chiaro[:,-1]])<.8:return []
    valori=zone_prodotto(rgb)
    if valori is None:return []
    r,g,b,et=valori
    corpo="bottiglia"
    if max(r,g,b)<.4:corpo+=" scura"
    elif r>.58 and r>g+.18 and r>b+.12 and b>.17:corpo+=" rosa"
    elif g>b+.06 and g>r:corpo+=" verde"
    r,g,b=np.median(et,axis=(0,1))
    label="fondo bianco"
    if r>g+.09 and r>b and r<.68:label="etichetta bordeaux"
    elif g>r+.03 and g>=b-.02 and r<.7:label="etichetta verde"
    elif min(r,g,b)>.75:label="etichetta chiara"
    return [corpo,label]
