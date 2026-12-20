"""Ricerca per classificazione visiva locale. I percorsi servono solo per aprire i file."""
from contextlib import closing
import hashlib
import re
import io
import time
from . import indice_chat as idx
from .vision_indice import Lettore


def prepara(con):
    con.execute("create table if not exists verifica_oggetti(k blob primary key,visivo text,finale text)")
    con.execute("create table if not exists soggetti(k blob primary key, tag text not null, ora integer not null)")


def salva(con,k,etichette,verificati=None):
    codici={idx.impronta(w) for w in idx.parole(etichette)}
    con.execute("insert or replace into soggetti values(?,?,?)",(k,' '.join(sorted(codici)),int(time.time())))
    if verificati is not None:
        from . import oggetti
        oggetti.aggiorna(con,k,codici,*verificati)
        return verificati[1]
    return codici


def analizza(con,p,k,lettore):
    _,_,raw=idx.mac._apri(p)
    tag=lettore.leggi(raw)
    if idx._id(p,p.lstat())!=k:raise ValueError("File aggiornato")
    verifica=controlla(raw,tag)
    with con:return salva(con,k,tag,verifica)

def controlla(raw,tag,testo=""):
    from . import oggetti
    codici={idx.impronta(w) for w in idx.parole(tag)}
    try:return oggetti.verifica(raw,codici,lambda:testo)
    except Exception as errore:
        import logging
        logging.warning("Secondo controllo visivo non disponibile: %s",type(errore).__name__)
        prudenti=codici-{idx.impronta(w) for w in ("tavolo","mobili","vino")}
        return prudenti,prudenti

# Alias per i concetti prodotti da Vision. Niente associazioni con singoli file.
_ALIAS={
    'azzurro':'blue','nuvoloso':'cloudy','nuvole':'cloudy','tramonto':'sunset','cupola':'dome','forbici':'scissors','filo':'yarn','filato':'yarn','lana':'yarn','gomitolo':'yarn',
    'corda':'cord','tessuto':'textile','stoffe':'textile','stoffa':'textile',
    'orologio':'clock','quadrante':'dial','mobile':'mobili','armadio':'cabinet',
    'legno':'wood','scrivania':'desk','sedie':'sedia','piante':'pianta','libreria':'bookshelf',
    'lanterna':'lantern','mattoni':'brick','arco':'arch','tende':'curtain','tenda':'curtain',
    'persone':'persona',
    'foglie':'foliage','fogliame':'foliage','erba':'grass','prato':'grass','campagna':'land',
    'collina':'hill','colline':'hill','vigna':'vineyard','vigneto':'vineyard','vigneti':'vineyard',
    'rosso':'red','rossa':'red','blu':'blue','verde':'green','giallo':'yellow','bianco':'white',
    'bottiglia':'bottle','piatto':'plate','ciotola':'bowl','stoviglie':'tableware',
    'utensili':'utensil','utensile':'utensil','posate':'utensil','pasta':'spaghetti',
    'cappello':'headgear','cappelli':'headgear','scarpe':'shoes','scarpa':'shoes','tacchi':'heel',
    'sposa':'bride','matrimonio':'wedding','gioielli':'jewelry','borsa':'borsa','occhiali':'sunglasses',
    'porta':'door','stivali':'boot','recinzione':'fence','ombrello':'umbrella','lampada':'lamp',
    'macchina':'auto','macchine':'auto','automobile':'auto','cruscotto':'dashboard',
    'cavallo':'horse','cavalli':'horse','cani':'cane','gatti':'gatto','spiagge':'spiaggia',
    'boschi':'bosco','alberi':'albero','fiori':'fiore','montagne':'montagna','biciclette':'bicicletta',
    'nuvola':'nuvole','palazzo':'edificio','nave':'barca','cascata':'waterfall','fiume':'river',
    'frutto':'frutta','mela':'apple','formaggio':'cheese','carne':'meat','pesce':'fish',
    'pizza':'pizza','dolce':'dessert','bicchiere':'glass','gelato':'ice','limone':'lemon',
    'campo':'field','ponte':'bridge','torre':'tower','chiesa':'church','castello':'castle',
    'divano':'sofa','letto':'bed','cuscino':'pillow','bottiglie':'bottle','finestra':'finestra',
    'computer':'computer','tastiera':'keyboard','chitarra':'guitar','pianoforte':'piano'
}
_TAG=set("cane gatto animale uccello persona montagna spiaggia paesaggio albero fiore cibo edificio casa auto libro computer acqua cielo mare veicolo mobili tavolo sedia abbigliamento vestito abito scarpa borsa pianta giardino strada citta bicicletta moto barca tramonto neve bosco lago nuvole pizza torta pane frutta caffe vino bevanda ristorante stanza cucina ufficio cartello locandina architettura finestra schermo illustrazione quadro arte disegno logo carta spaghetti jeans".split())
_VUOTE=set("tra ed fra alla allo alle in al sul sulla sui su uno dei da di davanti dietro accanto vicino insieme sopra sotto dentro fuori dove sfondo primo piano riva bordo raffigurante mostra vedono vedo ci sono stanno sta con questa quella immagine compare scattata si vedono una per favore appaiono soggetto qualche mi mandi dai dell all dall nella nell degli delle".split())

_ALIAS.update({
    'secchi':'bucket','secchio':'bucket','tavoli':'tavolo','finestre':'finestra','vetrate':'finestra','vetrata':'finestra',
    'recinto':'fence','staccionata':'fence','archi':'arch','arcate':'arch','arcata':'arch',
    'pietre':'rocks','sassi':'rocks','rocce':'rocks','roccia':'rocks','mattone':'brick',
    'bulldog':'bulldog','asparagi':'asparagus','ortaggi':'vegetable','verdura':'vegetable',
    'verdure':'vegetable','rocchetto':'yarn','filati':'yarn','cagnolino':'cane',
    'canetto':'cane','cucciolo':'puppy','colibri':'hummingbird','farfalla':'butterfly',
    'uccelli':'uccello','insetto':'insect','felino':'feline','cagnolini':'cane',
    'fili':'yarn','ruota':'wheel','ruote':'wheel','gomma':'tire','pneumatico':'tire',
    'motore':'engine','biciclette':'bicicletta','strumenti':'tool','attrezzi':'tool',
    'tazza':'cup','tazze':'cup','tazzina':'cup','teiera':'teapot','bicchieri':'glass',
    'posata':'utensil','lattina':'can','candele':'candle','candela':'candle',
    'sedie':'sedia','scrivanie':'desk','stanze':'stanza','mensola':'shelf',
    'scale':'stairs','balcone':'balcony','scalinata':'stairs','panchina':'bench',
    'piazza':'plaza','torri':'tower','edifici':'edificio','cancello':'gate',
    'nuvola':'cloudy','nuvolosa':'cloudy','coperto':'cloudy','azzurra':'blue',
    'distesa':'land','vegetazione':'foliage','palme':'palm','palma':'palm',
    'fogliame':'foliage','siepe':'hedge','cespuglio':'bush','rami':'branch',
    'invernale':'winter','nevicata':'snow','notturna':'night','notte':'night',
    'mari':'mare','onde':'wave','sabbia':'sand','laghi':'lago','spiagge':'spiaggia',
    'barche':'barca','sala':'room','interni':'interior','interno':'interior',
    'verticale':'@verticale','orizzontale':'@orizzontale','quadrata':'@quadrata'
})
_VUOTE.update("""agli ai dalle sull sulle dallo all sotto fra attraverso tra proprio laggiu 
ricordo intravede intravedono nota notano riesce vedere distinguono distingue riconoscono
ritratti ritratto ritratta spicca spiccano appare quale quali cui presente presenti visibili
rappresenta soggetti scena scattato mostra mostrano anche affiancati accanto vicini vicine 
intorno attorno nella sfondo fondo mezzo centro lato destra sinistra dietro avanti primo
piano secondo tipo specie dettaglio dettaglio immagino sembra sembrano dovrebbe esserci 
essere sara ricordi cerco piacerebbe potresti puoi cortesemente gentilezza grazie pure
trovarmi recuperarmi farmi avere arrivare arrivarmi girarmi mandarmi inviarmi""".split())

_TAG.update({"pilates","reformer","aceto","balsamico"})
_ALIAS.update({"reformers":"reformer","riformatore":"reformer","arredi":"mobili","arredamento":"mobili","mobilio":"mobili","aceti":"aceto","vini":"vino"})
def normalizza(query):
    q=" ".join(idx.mac._parole(query.replace("’"," ").replace("‘"," ")))
    q=re.sub(r"\b(?:in bella vista|a vista|all aperto|in primo piano|sullo sfondo|a fianco|a lato|a destra|a sinistra|da vicino|se ricordo bene|se non sbaglio|per cortesia|mi pare|in cui|in mezzo|che si vede|che si vedono|si riescono a vedere)\b"," ",q)
    q=re.sub(r"\b(?:attrezz[oi]|attrezzatur[ae]|macchinar[io]+|macchin[ae]|lettin[oi]|reformers?|riformator[ei]) (?:da |per |di |del |il |per il )?(?:reformers? )?pilates\b","reformer",q)
    q=re.sub(r"\b(?:attrezzi|attrezzatura) (?:da |per |di )?reformer\b","reformer",q)
    return " ".join(q.split())

def concetti(query):
    query=normalizza(query)
    tokens=set(idx.mac._parole(query.replace("’"," ").replace("‘"," ")))
    if tokens & {'testo','scritta','scritte','scritto','nome','titolo','cartella','cliente','progetto','contiene','jpg','png','jpeg'}:return set()
    termini=idx.parole(query)-_VUOTE
    if not termini or not termini<=(_TAG|_ALIAS.keys()):return set()
    return {_ALIAS.get(w,w) for w in termini}


def _versione(raw):
    # Confronto tra miniature dei pixel, non tra percorsi o nomi.
    from PIL import Image,ImageOps
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>40000000:return None
        im.draft("RGB",(256,256))
        piccola=ImageOps.exif_transpose(im).convert("RGB")
        return piccola.width/piccola.height,piccola.resize((48,48),Image.Resampling.LANCZOS).tobytes()

def _equivalenti(a,b):
    if not a or not b or abs(a[0]/b[0]-1)>.006:return False
    diff=[abs(x-y) for x,y in zip(a[1],b[1])]
    return max(diff)<=18 and sum(diff)<=1.8*len(diff)

def cerca(termini,solo_vault,solo_foto=True,relazione=None,dubbi=None,solo_visivo=False):
    # Le vecchie impronte servono soltanto a restringere la scansione.
    # Per selezionare un file occorre la classificazione dei pixel.
    forme={w for w in termini if w.startswith('@')}
    codici={idx.impronta(w) for w in termini-forme}
    if not codici or len(forme)>1:return []
    risultati={}
    versioni={}

    grafica={idx.impronta(w) for w in ("screenshot","illustrazione","locandina")}
    v=idx.vault.radice()
    with closing(idx.apri()) as con,closing(Lettore(True)) as lettore:
        if relazione:lettore.opzioni.append("--regioni")
        prepara(con)
        tag=dict(con.execute("select k,tag from soggetti"))
        tag.update(con.execute("select k,visivo from verifica_oggetti" if solo_visivo else "select k,finale from verifica_oggetti"))
        vecchi=dict(con.execute("select k,termini from indice where k not in (select k from soggetti)"))
        candidati=[]
        for p,st,k in idx.inventario():
            if p.suffix.lower() not in idx.FOTO or (solo_vault and not p.is_relative_to(v)):continue
            if all(w in tag.get(k,vecchi.get(k,'')) for w in codici):
                candidati.append((p,k))
        fine=time.monotonic()+14
        esaminati=set()
        for p,k in candidati:
            try:
                if k not in tag:
                    if time.monotonic()>fine:raise TimeoutError
                    if relazione:
                        with closing(Lettore(True)) as intero:effettivi=analizza(con,p,k,intero)
                    else:effettivi=analizza(con,p,k,lettore)
                else:effettivi=set(tag[k].split())
                if not codici<=effettivi or idx._id(p,p.lstat())!=k:continue
                _,_,b=idx.mac._apri(p)
                # Una tavola di miniature può contenere tutti gli elementi di una foto.
                # Preferisci uno scatto quando esiste e conserva le grafiche per la ricerca esplicita.
                if solo_foto and effettivi & grafica and not codici & grafica:continue
                if forme:
                    from PIL import Image
                    with Image.open(io.BytesIO(b)) as im:
                        w,h=im.size
                        if im.getexif().get(274) in (5,6,7,8):w,h=h,w
                    forma="@quadrata" if w==h else "@verticale" if h>w else "@orizzontale"
                    if forma not in forme:continue
                chiave=hashlib.sha256(b).digest()
                if chiave in risultati:continue
                if relazione:
                    if chiave in esaminati:continue
                    esaminati.add(chiave)
                    from . import spazio
                    if time.monotonic()>fine:raise TimeoutError
                    ok,dubbio=spazio.corrisponde(b,chiave,relazione,lettore)
                    if not ok:continue
                    if dubbio:
                        if dubbi is None:continue
                        dubbi[str(p)]=dubbio
                if len(candidati)>1:
                    try:
                        from PIL import Image
                        with Image.open(io.BytesIO(b)) as im: area=im.width*im.height
                        versione=_versione(b)
                    except (ValueError,OSError,Image.DecompressionBombError):
                        versione,area=None,0
                    copia=next((k for k,(v,_) in versioni.items() if _equivalenti(v,versione)),None)
                    if copia is not None:
                        if area<=versioni[copia][1]:continue
                        del risultati[copia],versioni[copia]
                    versioni[chiave]=(versione,area)
                risultati[chiave]=p
                if len(risultati)>=5:break
            except TimeoutError:raise
            except (OSError,ValueError):continue
    return list(risultati.values())


def recupera(stop,fine,pendenti):
    """Migra le foto del vecchio indice senza ripetere il riconoscimento del testo."""
    import sqlite3
    with closing(idx.apri()) as con,closing(Lettore(True)) as lettore:
        for p,k in pendenti:
            if stop.is_set() or time.monotonic()>=fine:return
            try:
                if not con.execute("select 1 from soggetti where k=?",(k,)).fetchone():
                    analizza(con,p,k,lettore)
            except (OSError,ValueError,sqlite3.Error):
                if stop.wait(.2):return
