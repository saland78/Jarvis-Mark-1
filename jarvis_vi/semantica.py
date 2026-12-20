"""Indice semantico locale, versionato per firma del file. Nessuna immagine in SQLite."""
from pathlib import Path
import hashlib, time, threading, logging, io
from contextlib import closing
from functools import lru_cache
import numpy as np
from PIL import Image,ImageOps
from . import indice_chat as idx, oggetti

ROOT=Path(__file__).resolve().parents[1]/'.venv/visione'
def prepara(c):
    c.execute("create table if not exists clip1(k blob primary key, impronta blob, vettore blob, stato text)")
    c.execute("create index if not exists clip_sha on clip1(impronta)")

def norm(v):
    n=np.linalg.norm(v)
    if not np.isfinite(n) or n<1e-8:raise ValueError
    return v/n

def immagine_indice(raw):
    """Riduce i JPEG nel decoder prima di allocare i pixel."""
    with Image.open(io.BytesIO(raw)) as im:
        area=im.width*im.height
        if area>80_000_000 or (area>40_000_000 and im.format!='JPEG'):
            raise ValueError("Immagine troppo grande")
        im.draft("RGB",(960,960))
        if im.width*im.height>40_000_000:
            raise ValueError("Riduzione non disponibile")
        return ImageOps.exif_transpose(im).convert("RGB")

def codifica(raw):
    im=immagine_indice(raw)
    im.thumbnail((768,768))
    x=np.asarray(im.resize((224,224),Image.Resampling.BICUBIC),dtype='f')/255
    x=(x-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711]
    v=oggetti.carica()[0].run(None,{'pixel_values':x.transpose(2,0,1)[None].astype('f')})[0][0]
    return norm(v).astype('<f2').tobytes()

def aggiungi(c,p,k):
    _,_,raw=idx.mac._apri(p)
    digest=hashlib.sha256(raw).digest()
    r=c.execute("select vettore,stato from clip1 where impronta=?",(digest,)).fetchone()
    if not r:
        try:r=(codifica(raw),'ok')
        except (ValueError,OSError) as exc:
            if not raw.startswith(b'\xff\xd8') or raw.endswith(b'\xff\xd9') or 'truncated' not in str(exc):raise
            r=(codifica(raw+b'\xff\xd9'),'parziale')
    if idx._id(p,p.lstat())!=k:return
    with c:c.execute("insert or replace into clip1 values(?,?,?,?)",(k,digest,*r))

def occupato():
    import sqlite3
    db=ROOT.parent/'memoria-mark-v.sqlite3'
    try:
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=.1)) as c:
            return bool(c.execute("select 1 from ingressi_wa where ora>? and esito in ('in coda','lettura','invio') limit 1",(time.time()-240,)).fetchone())
    except sqlite3.Error:return False

def ciclo(stop):
    with closing(idx.apri()) as c:
        prepara(c)
        while not stop.is_set():
            presenti={k for k, in c.execute('select k from soggetti except select k from esclusi')}
            immagini=[r for r in idx.inventario() if r[0].suffix.lower() in idx.FOTO]
            if not immagini:
                if stop.wait(180):return
                continue
            presenti.intersection_update(k for _,_,k in immagini)
            fatti={k for k, in c.execute('select k from clip1')}
            with c:
                c.executemany("delete from clip1 where k=?",[(k,) for k in fatti-presenti])
            coda=[(p,st,k) for p,st,k in immagini if k in presenti and k not in fatti]
            coda.sort(key=lambda r:(not r[0].name.lower().startswith(('img_','pxl_','whatsapp image')),r[1].st_size<40000,-r[1].st_mtime))
            inizio=time.monotonic()
            controllo=0
            for p,st,k in coda:
                if time.monotonic()>controllo:
                    while occupato():
                        if stop.wait(1):return
                    controllo=time.monotonic()+1
                if time.monotonic()-inizio>300:break
                if stop.is_set():return
                try:aggiungi(c,p,k)
                except (ValueError,OSError,Image.DecompressionBombError):continue
                if stop.wait(.035):return
            if stop.wait(2 if time.monotonic()-inizio>300 else 180):return

def avvia(stop):
    def lavora():
        while not stop.is_set():
            try:ciclo(stop)
            except Exception as e:
                logging.warning("Indicizzazione semantica sospesa: %s",type(e).__name__)
                stop.wait(60)
    threading.Thread(target=lavora,name="indice-semantico",daemon=True).start()

@lru_cache(1)
def lingua():
    import onnxruntime as rt,json,sentencepiece as sp
    from tokenizers import Tokenizer
    for nome,sha in {'text_model_quantized.onnx': '73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a', 'tokenizer.json': 'f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd', 'italiano/source.spm': '1bd307e2756991d470e4b40172147f7889b46a323b1a9a2150e66274825b1f21', 'italiano/vocab.json': '08e5b03ab20b2b9b85d41aed1b36dce2650afcb6e96274a06b7869b2e06884d5', 'italiano/decoder_model_quantized.onnx': '203bac7b98e438e65e1ddfcbec254ffb6811e6a8f4f71e93517ca9550323bf6e', 'italiano/encoder_model_quantized.onnx': 'a025d2d85c90da23880116b67175e43e71921d8d2bf446b9f1eacdc86015aa4c'}.items():
        if hashlib.sha256((ROOT/nome).read_bytes()).hexdigest()!=sha:raise ValueError('Modello non verificato')
    d=ROOT/'italiano'
    op=rt.SessionOptions()
    op.intra_op_num_threads=2
    def apri(f):
        return rt.InferenceSession(str(f),op,providers=['CPUExecutionProvider'])
    return (sp.SentencePieceProcessor(model_file=str(d/'source.spm')),
            json.loads((d/'vocab.json').read_text()),
            apri(d/'encoder_model_quantized.onnx'),apri(d/'decoder_model_quantized.onnx'),
            Tokenizer.from_file(str(ROOT/'tokenizer.json')),apri(ROOT/'text_model_quantized.onnx'))

def traduci(t):
    sp,v,enc,dec,_,_=lingua()
    x=np.array([[v.get(a,1) for a in sp.encode(t,out_type=str)][:100]+[0]],dtype='int64')
    mask=np.ones_like(x)
    h=enc.run(None,{'input_ids':x,'attention_mask':mask})[0]
    seq=[80378]
    for _ in range(min(65,2*x.size+6)):
        logits=dec.run(['logits'],{'input_ids':np.array([seq],dtype='int64'),
                         'encoder_attention_mask':mask,'encoder_hidden_states':h})[0]
        n=int(logits[0,-1,:80378].argmax())
        if not n:break
        seq.append(n)
    rev={i:w for w,i in v.items()}
    return ''.join(rev[i] for i in seq[1:] if i>1).replace('▁',' ').strip()

@lru_cache(96)
def frase(t):
    tok,m=lingua()[-2:]
    ids=tok.encode(t).ids
    x=np.array([ids[:76]+[ids[-1]]] if len(ids)>77 else [ids],dtype='int64')
    return norm(m.run(None,{'input_ids':x})[0][0])

def classifica(q,vault=False):
    import re
    t=re.sub(r'^.*?\b(?:fotografia|foto|immagine|scatto)\b\s*','',q).strip()
    if not t:return []
    en=traduci('Una foto '+t+'.')
    if not en:return []
    query=norm(frase(en)*.85+frase(t)*.15)
    with closing(idx.apri()) as c:
        prepara(c)
        dati=list(c.execute("""select k,vettore,impronta from clip1 where stato='ok'
            and k not in (select k from esclusi)"""))
    if not dati:return []
    vettori=np.frombuffer(b''.join(r[1] for r in dati),dtype='<f2').reshape(len(dati),512)
    scores=vettori.astype('f')@query
    root=idx.vault.radice()
    presenti={k:p for p,st,k in idx.inventario() if not vault or p.is_relative_to(root)}
    risultato=[]
    visti=set()
    for j in np.argsort(-scores):
        k,_,digest=dati[j]
        p=presenti.get(k)
        if p is None or digest in visti:continue
        try:
            if idx._id(p,p.lstat())!=k:continue
        except OSError:continue
        visti.add(digest)
        risultato.append((float(scores[j]),p))
        if len(risultato)==12:break
    return risultato

def cerca(query,vault=False):
    """I punteggi non sono probabilità. Su indice parziale si chiede la scelta."""
    try:ris=classifica(query,vault)
    except Exception as e:
        logging.warning("Confronto visivo non disponibile: %s",type(e).__name__)
        raise RuntimeError from e
    if not ris or ris[0][0]<.222:return []
    return [p for v,p in ris[:5] if v>=max(.209,ris[0][0]-.055)]

def dettaglio(raw):
    im=immagine_indice(raw)
    im.thumbnail((88,88))
    colori=np.asarray(im,dtype='f')/255
    lum=colori.mean(2)
    # Tinta HSV pesata per cromaticità, senza assimilare il rosso scuro al verde.
    hsv=np.asarray(im.convert("HSV"),dtype="f")
    hue=hsv[:,:,0]*360/255
    chroma=hsv[:,:,1]*hsv[:,:,2]/65025
    mask=(chroma>.24)&(hsv[:,:,1]>125)
    binario=np.digitize(hue,[15,42,72,165,203,255,294,342])%8
    nomi=["rosso","arancione","giallo","verde","azzurro","blu","viola","rosa"]
    pesi=np.bincount(binario[mask],weights=chroma[mask]**2,minlength=8)
    j=int(pesi.argmax())
    if pesi[j]>.018*lum.size and pesi[j]>.49*pesi.sum():
        return 'toni di '+nomi[j]
    h,w=lum.shape
    centro=lum[h//3:2*h//3,w//4:3*w//4]
    differenza=centro.mean()-lum.mean()
    if differenza>.12:return "centro chiaro"
    if differenza<-.12:return "centro scuro"
    return 'scena chiara' if lum.mean()>.63 else 'scena scura' if lum.mean()<.37 else 'toni neutri'

def indizi(c,k):
    """Confronti relativi, non identificazioni certe del soggetto."""
    row=c.execute("select vettore from clip1 where k=? and stato='ok'",(k,)).fetchone()
    if not row:return []
    v=np.frombuffer(row[0],dtype='<f2').astype('f')
    gruppi=[
        [('indoors','interno'),('outdoors','esterno'),('on a plain white background','fondo bianco')],
        [('a close up','primo piano'),('a wide angle view','campo largo')],
        [('a screenshot','schermata'),('a photograph','fotografia'),('a drawing','disegno')],
    ]
    ind=[]
    for gruppo in gruppi:
        (a,label),(b,_)=sorted(((float(v@frase('an image of '+t)),it) for t,it in gruppo),reverse=True)[:2]
        if a>.205 and a-b>.024 and label!='fotografia':ind.append(label)
    return ind
