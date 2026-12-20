"""I risultati NLU non danno mai diritto a eseguire un invio."""
import hmac
from .archivio_bozze import ACCOUNT
from . import regole

def invio(env,d,riscontro):
    from . import invii
    with regole.turno():
        if ('invio email' in regole.piano().blocchi or d.get('da')!=ACCOUNT or invii.mittente(env)!=ACCOUNT
            or set(d)-{'da','a','oggetto','corpo','allegati','allegato'}
            or not invii._EMAIL.fullmatch(d.get('a','')) or not d.get('oggetto') or not d.get('corpo')
            or (riscontro is not None and not hmac.compare_digest(invii._impronta(d),riscontro))):
            raise ValueError('Conferma non valida per questa email. Nessun invio.')

def voce(riservata,risposta,extra):
    if riservata:
        extra.pop('_annuncio_mail',None)
        extra.pop('_audio_posta',None)
        extra['voce']='Per riservatezza, controlla il testo sullo schermo.'
    return risposta,extra
