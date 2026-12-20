"""Analisi locale. YOLOX Tiny e Depth Anything V2 Small quantizzato, CPU."""
import hashlib
import io
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps

MODELLI={'oggetti':'427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7',
          'profondita':'fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d'}
NOMI={0:'persona',1:'bicicletta',2:'auto',3:'moto',5:'bus',7:'truck',8:'barca',13:'bench',
       14:'uccello',15:'gatto',16:'cane',17:'horse',25:'umbrella',39:'bottle',40:'glass',
       41:'cup',45:'bowl',53:'pizza',55:'torta',56:'sedia',57:'sofa',58:'pianta',60:'tavolo',
       62:'schermo',63:'computer',73:'libro',74:'clock',75:'vase'}

@lru_cache(2)
def modello(nome):
    import onnxruntime as rt
    p=Path(__file__).resolve().parents[1]/'.venv/visione'/(nome+'.onnx')
    if hashlib.sha256(p.read_bytes()).hexdigest()!=MODELLI[nome]:raise ValueError('Modello non verificato')
    opt=rt.SessionOptions()
    opt.intra_op_num_threads=3
    opt.inter_op_num_threads=1
    return rt.InferenceSession(str(p),opt,providers=['CPUExecutionProvider'])

def immagine(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>40000000:raise ValueError
        im.draft("RGB",(960,960))
        return ImageOps.exif_transpose(im).convert("RGB")

def mappa(im):
    w,h=im.size
    dims=tuple(max(112,round(28*x/max(w,h))*14) for x in (w,h))
    img=np.asarray(im.resize(dims,Image.Resampling.BICUBIC),dtype='f')/255
    x=((img-[.485,.456,.406])/[.229,.224,.225]).transpose(2,0,1)[None].astype('f')
    z=modello('profondita').run(None,{'pixel_values':x})[0][0]
    lo,hi=np.percentile(z,[3,97])
    if not np.isfinite(z).all() or hi-lo<1e-5:raise ValueError
    return np.clip((z-lo)/(hi-lo),0,1)

def sovrapposizione(a,b):
    x,y,r,t=a
    u,v,s,f=b
    i=max(0,min(r,s)-max(x,u))*max(0,min(t,f)-max(y,v))
    return i/max(1e-8,(r-x)*(t-y)+(s-u)*(f-v)-i)

def oggetti(im):
    img=im.copy()
    img.thumbnail((416,416))
    w,h=img.size
    x=np.full((416,416,3),114,dtype='f')
    x[:h,:w]=np.asarray(img)[:,:,::-1]
    out=modello('oggetti').run(None,{'images':x.transpose(2,0,1)[None]})[0][0]
    boxes={}
    off=0
    for stride in (8,16,32):
        n=416//stride
        rows=out[off:off+n*n]
        off+=n*n
        for j in np.flatnonzero(rows[:,4]>.30):
            row=rows[j]
            i=int(row[5:].argmax())
            score=float(row[4]*row[5+i])
            if i not in NOMI or score<.32:continue
            u,v=(row[:2]+[j%n,j//n])*stride
            a,b=np.exp(row[2:4])*stride/2
            box=(max(0,(u-a)/w),max(0,(v-b)/h),min(1,(u+a)/w),min(1,(v+b)/h))
            if box[2]>box[0] and box[3]>box[1]:
                boxes.setdefault(NOMI[i],[]).append((score,box))
    res={}
    for k,candidati in boxes.items():
        scelti=res[k]=[]
        for _,box in sorted(candidati,reverse=True):
            if all(sovrapposizione(box,b)<.42 for b in scelti):scelti.append(box)
    return res

def centro(box):
    return (box[0]+box[2])/2

def distanza(z,box):
    x,y,r,t=box
    h,w=z.shape
    dx,dy=(r-x)*.24,(t-y)*.24
    zona=z[int((y+dy)*h):int((t-dy)*h),int((x+dx)*w):int((r-dx)*w)]
    return float(np.median(zona)) if zona.size else float('nan')

def piani(im,z,lettore):
    """Classifica due fasce di profondità sovrapposte, indipendenti dalla verticale."""
    from .indice_chat import parole
    im.thumbnail((768,768))
    fondo=Image.new("RGB",im.size,(125,125,125))
    risultati=[]
    for q in (40,57):
        soglia=np.percentile(z,q)
        for segno in (-1,1):
            alpha=np.clip(.5+segno*(z-soglia)*7,0,1)
            mask=Image.fromarray((255*alpha).astype('uint8')).resize(im.size)
            buf=io.BytesIO()
            Image.composite(im,fondo,mask).save(buf,"JPEG",quality=92)
            tags={}
            for r in lettore.leggi(buf.getvalue()).splitlines():
                nome,_,val=r.partition(':')
                if val:
                    for k in parole(nome):tags[k]=max(float(val),tags.get(k,0))
            risultati.append(tags)
    return risultati

def misura(box,z,asse):
    return centro(box) if asse=='x' else distanza(z,box)

def posizione(k,boxes,z,asse,zone):
    if boxes:return misura(boxes[0],z,asse)
    if k=='cielo' and asse!='x':return 0.
    v=[r.get(k,0.) for r in zone]
    if max(v)<.25:return None
    diff=(v[1]-v[0]+v[3]-v[2])/2
    if abs(diff)<.1:return None
    return .5+.47*diff

PLURALI={'auto':'auto','sedia':'sedie','tavolo':'tavoli','pianta':'piante','bottle':'bottiglie',
          'glass':'bicchieri','persona':'persone','cane':'cani','gatto':'gatti','cup':'tazze',
          'bicicletta':'biciclette','moto':'moto','barca':'barche','libro':'libri'}

def analisi(raw,rel,lettore):
    from .spazio import zone
    im=immagine(raw)
    asse=rel[0]
    boxes=oggetti(im)
    z=mappa(im) if asse!='x' else None
    gruppi={k:[(float(centro(box)),misura(box,z,asse)) for box in boxes.get(k,[])]
            for k in set(rel[2:]) if k}
    if not all(gruppi.values()):
        regioni=list(zone(raw,asse,lettore)) if asse=='x' else piani(im,z,lettore)
        for k,g in gruppi.items():
            if not g:
                v=posizione(k,[],z,asse,regioni)
                if v is not None:g.append((None,v))
    return gruppi

def confronto(gruppi,rel):
    asse,segno,a,b=rel
    candidati=[]
    for x,u in gruppi[a]:
        for y,v in gruppi[b] if b else [(None,.5)]:
            if (u-v)*segno>(.08 if asse=='x' else .105):
                candidati.append((x,y))
    if not candidati:return False,None
    for j,k in enumerate((a,b)):
        if k not in PLURALI or len(gruppi[k])<2:continue
        pos=sorted({xy[j] for xy in candidati})
        if len(pos)==1:
            lato='a sinistra' if pos[0]<.34 else 'a destra' if pos[0]>.66 else 'al centro'
            return True,(PLURALI[k],[lato])
        if pos[-1]-pos[0]<.12:
            vicinanze=sorted(v for x,v in gruppi[k] if x in pos)
            if asse=="profondita" and len(vicinanze)==2 and vicinanze[-1]-vicinanze[0]>.18:
                return True,(PLURALI[k],["in primo piano","sullo sfondo"])
            return False,None
        lati=['più a sinistra','più a destra']
        if len(pos)==2 and pos[0]>.34 and pos[0]<.58 and pos[1]>.66:lati=['al centro','a destra']
        if len(pos)>2 and sum(.36<x<.64 for x in pos)==1:lati.insert(1,'al centro')
        return True,(PLURALI[k],lati)
    return True,None
