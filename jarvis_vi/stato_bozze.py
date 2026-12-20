"""Osserva i dati reali, senza usare il riepilogo per concedere un invio."""
from .allegati_wa import nome_visibile

def ostacoli(r,s):
    if r['status']=='failed':
        return ['esito da verificare in Posta inviata']
    motivi=[]
    if s.get('da_assegnare'):
        motivi.append('da assegnare '+', '.join(nome_visibile(x) for x in s['da_assegnare']))
    if s.get('frammento'):motivi.append('testo da assegnare')
    if s.get('attende_file'):motivi.append('aspetto un allegato')
    if s.get('attende_scelta_allegati'):motivi.append('allegati da confermare')
    for k,nome in [('a','destinatario'),('oggetto','oggetto'),('corpo','testo')]:
        if not (s.get(k) or '').strip():motivi.append('manca '+nome)
    return motivi

def pronta(ar,r):
    return not ostacoli(r,ar.get(r['draft_id']))

def dettaglio(ar,r):
    s=ar.get(r['draft_id'])
    stop=ostacoli(r,s)
    nomi=', '.join(nome_visibile(f) for f in s.get('files',[]))
    return (', '.join(stop) if stop else 'pronta per la verifica')+'. '+('Allegati: '+nomi if nomi else 'Nessun allegato')+'.'

def riepilogo(ar):
    if not ar.righe:return 'Non ho bozze aperte.'
    indici={r['draft_id']:r for r in ar.righe}
    coda=[str(indici[k]['ordinal']) for k in ar.mem.get('queue',[]) if k in indici]
    n=len(indici)
    attiva=indici.get(ar.active)
    tot=sum(pronta(ar,r) for r in ar.righe)
    parti=['Hai una bozza aperta.' if n==1 else f'Hai {n} bozze aperte. '+('Una è pronta.' if tot==1 else f'Pronte per la verifica: {tot}.')]
    if attiva:
        parti.append(f"Stiamo lavorando alla {attiva['ordinal']}, {attiva['subject'] or 'senza oggetto'}, per {attiva['recipient'] or 'un destinatario da indicare'}.")
        testo=dettaglio(ar,attiva)
        parti.append(testo[:1].upper()+testo[1:])
    parti.append(('In coda, in ordine: '+', '.join(coda)+'. Serve una conferma per mail.') if coda else 'Nessuna mail in coda.')
    return '\n'.join(parti)[:3100]
