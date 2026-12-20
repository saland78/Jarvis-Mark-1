"""Anteprima sul pannello autenticato. Il permesso resta solo nello Sportello in RAM."""
import canale_whatsapp
import vi_ripresa
from . import archivio_bozze as ab,invii,ponte_live

def profilo():
    cfg=canale_whatsapp.leggi('whatsapp')
    if cfg.get('mittente') and cfg.get('numero'):
        return vi_ripresa.impronta(cfg['mittente'],cfg['numero'])
    return 'mac'

def modulo(env,richiesta):
    sportello=invii.locale(env)
    op=richiesta.get('azione')
    if op not in ('mail','conferma_mail'):
        return sportello.esegui(richiesta)
    db=sportello.db
    with ab.sessione(db,profilo(),'mac',copia=True) as ar:
        ponte_live._riapri(ar,db)
        if op=='mail':
            res=sportello.esegui(richiesta)
            d=res['dati']
            chiave=invii._impronta(d)
            precedente=next((x for x in ar.righe if x['idempotency_key']==chiave),None)
            if precedente:
                ar.focus(precedente['draft_id'])
            else:
                ar.save(dict(d,files=[],richiesta=True),fingerprint=chiave)
            ar.mem.update(topic='bozze',pending_action='review',last_tool='posta')
            return res
        token=richiesta.get('id')
        if not isinstance(token,str):raise ValueError('Anteprima non valida.')
        with sportello.lock:
            dato=sportello.attese.get(token)
            if dato and dato[1]=='mail':
                chiave=invii._impronta(dato[2])
                if not any(x['idempotency_key']==chiave and x['status']=='draft' for x in ar.righe):
                    sportello.attese.pop(token,None)
                    raise ValueError('La bozza è cambiata. Controlla la nuova anteprima.')
        res=sportello.esegui(richiesta)
        ponte_live._riapri(ar,db)
        return res
