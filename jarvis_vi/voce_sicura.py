"""Ultimo controllo prima della dizione. Non cambia l'originale mostrato o archiviato."""
import re
from datetime import date
from .voce_strumenti import data_italiana

_ISO = re.compile(r"(?<![\w/.-])(\d{4}-\d{2}-\d{2})(?![\w/-])")
_GRAFICA = re.compile(r"\s*[·•|]+\s*")
_TECNICO = re.compile(r'(?i)\b(?:event_id|tool_call(?:_id)?|call_id|payload|traceback|widget|debug|'
                       r'get_weather|search_mail|calendar_list|calendar_events|list_events)\b|'
                       r'\{\s*["\']|\[\s*\{|\x60{3}|(?:^|\n)\s*(?:osta\.|\.\.\.)|[\w][…]$')


def sanitizza(testo):
    """Un frammento tecnico o troncato può nascondere una negazione. Chiedere il testo intero."""
    # Rimuovi solo blocchi completi. Una delimitazione aperta non consente una lettura affidabile.
    testo = re.sub(r"(?ms)^[ \t]*\x60{3}[^\n]*\n.*?^[ \t]*\x60{3}[ \t]*$", "", testo)
    if not testo.strip() or _TECNICO.search(testo.strip()):
        raise ValueError("Uscita tecnica o incompleta")
    def pronuncia(m):
        return data_italiana(date.fromisoformat(m[1]))
    testo = _ISO.sub(pronuncia, testo)
    return _GRAFICA.sub(". ", testo).replace(".. ", ". ").strip()


def verifica_nomi(testo):
    """Solo per il controllo linguistico. La sintesi conserva il nome e la frase originali."""
    import json
    from pathlib import Path
    # Ammettere esclusivamente un nome proprio intero del lessico locale nella posizione di cliente.
    m = re.match(r"^(?:Signore, )?[Pp]er ([A-ZÀ-Ü][a-zà-ÿ]{2,36}(?: [A-ZÀ-Ü][a-zà-ÿ]{2,36}){0,3}) "
                 r"(?:il limite|la proposta|terrò presente|avevamo fissato|ho un limite)\b", testo)
    if not m:
        return testo
    p = Path(__file__).resolve().parents[1]/"modelli"/"lessico-azienda.json"
    try:
        if p.is_symlink() or p.stat().st_size > 128*1024:
            return testo
        voci = json.loads(p.read_text(encoding="utf-8"))
        termini = voci.get("termini") if isinstance(voci,dict) else None
        if isinstance(termini,list) and m[1] in termini:
            return testo[:m.start(1)]+"questo cliente"+testo[m.end(1):]
    except (OSError,ValueError):
        pass
    return testo
