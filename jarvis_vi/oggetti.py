"""Verifica locale su pixel per categorie confuse dal classificatore primario."""
from functools import lru_cache
from pathlib import Path
import hashlib
import numpy as np
from PIL import Image,ImageOps
from .profondita import immagine

@lru_cache(1)
def carica():
    import onnxruntime as rt
    root=Path(__file__).resolve().parents[1]/'.venv/visione'
    pesi=root/'vision_model_quantized.onnx'
    vettori=root/'categorie.npz'
    for f,h in [(pesi,'583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299'),
                (vettori,'247f1bb3b81f3316f5bb0e1abf997f203b031ec2cfa5ea0f9d193cfdffc042cb')]:
        if hashlib.sha256(f.read_bytes()).hexdigest()!=h:raise ValueError("Modello non verificato")
    opt=rt.SessionOptions()
    opt.intra_op_num_threads=3
    with np.load(vettori,allow_pickle=False) as data:
        nomi=list(data.files)
        mat=np.stack([data[k] for k in nomi])
    attrezzi=root/'attrezzi.npz'
    if hashlib.sha256(attrezzi.read_bytes()).hexdigest()!='048ce241f8996c563022c51c08bcf3ac561b24c2eab08572fa6c75428ea45c8b':
        raise ValueError("Categorie non verificate")
    with np.load(attrezzi,allow_pickle=False) as data:
        nomi.extend(data.files)
        mat=np.vstack([mat,*data.values()])
    return rt.InferenceSession(str(pesi),opt,providers=['CPUExecutionProvider']),nomi,mat

def misura(raw):
    modello,nomi,mat=carica()
    im=immagine(raw)
    im.thumbnail((768,768))
    risultati=[]
    for img in (ImageOps.fit(im,(224,224),Image.Resampling.BICUBIC),
                im.resize((224,224),Image.Resampling.BICUBIC)):
        x=np.asarray(img,dtype='f')/255
        x=(x-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711]
        v=modello.run(None,{'pixel_values':x.transpose(2,0,1)[None].astype('f')})[0][0]
        risultati.append(mat@(v/np.linalg.norm(v)))
    return {k:[round(float(v[i]),5) for v in risultati] for i,k in enumerate(nomi)}

def verifica(raw,codici,lettura=None,misure=None):
    """Restituisce due insiemi per separare i riscontri visivi da quelli sull'etichetta."""
    from .indice_chat import impronta as h
    import re
    def ha(*nomi):return any(h(n) in codici for n in nomi)
    arredi=ha('wood','mobili','tavolo','sedia','room','gym','sport','fitness')
    bottiglia=ha('vino','bottle')
    if not arredi and not bottiglia:return codici,codici
    vis=set(codici)
    r=misure or misura(raw)
    def media(k):return sum(r[k])/len(r[k])
    if arredi and max(r['pilates'])>=.254 and media('pilates')>=media('mobili')-.025:
        im=immagine(raw)
        im.thumbnail((768,768))
        w,hgt=im.size
        voti=[]
        attrezzi=[]
        for box in [(0,0,w,hgt),(0,hgt*.32,w,hgt),(0,0,w*.7,hgt),(w*.3,0,w,hgt)]:
            v=punteggi(ImageOps.fit(im.crop(box),(224,224),Image.Resampling.BICUBIC))
            margine=v['pilates']-max(v[x] for x in ('mobili','lettino','altro','palestra'))
            attrezzi.append(v["reformer"]-v["corpo"]>.01 and v["reformer"]>.26)
            voti.append(v['pilates']>=.27 and margine>.008)
        if sum(voti)>=2:
            vis.difference_update(h(w) for w in ('mobili','tavolo','desk','cabinet'))
            vis.add(h('pilates'))
            if sum(attrezzi)>=2:vis.add(h('reformer'))
        elif any(voti) and abs(media('pilates')-media('mobili'))<.015:
            vis.difference_update({h('mobili'),h('tavolo')})
    con_testo=set(vis)
    if bottiglia and (ha('vino') or media('aceto')>=.27):
        delta=media('aceto')-media('vino')
        if delta>-.012:vis.discard(h('vino'))
        if delta>.02 and media('aceto')>.27:vis.add(h('aceto'))
        con_testo=set(vis)
        testo=lettura() if lettura and media("aceto")>=.265 else ''
        if re.search(r'\b(?:aceto|balsamic[oa]?|vinegar)\b',testo,re.I):
            con_testo.difference_update({h('vino'),h('liquor')})
            con_testo.add(h('aceto'))
            if re.search(r'\bbalsamic[oa]?\b',testo,re.I):con_testo.add(h('balsamico'))
    return vis,con_testo

def punteggi(img):
    modello,nomi,mat=carica()
    x=np.asarray(img,dtype='f')/255
    x=(x-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711]
    v=modello.run(None,{'pixel_values':x.transpose(2,0,1)[None].astype('f')})[0][0]
    return dict(zip(nomi,mat@(v/np.linalg.norm(v))))

def aggiorna(con,k,codici,vis,finali):
    stringa=lambda valori:' '.join(sorted(valori))
    if codici!=vis or codici!=finali:
        con.execute("insert or replace into verifica_oggetti values (?,?,?)",(k,stringa(vis),stringa(finali)))
    else:con.execute("delete from verifica_oggetti where k=?",(k,))
