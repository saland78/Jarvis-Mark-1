"""Profilo locale e istruzioni minime per ogni specialista."""

ASSI = ("Andrea Salardi lavora da solo con AndreaDesign, come ditta individuale.\n"
        "1. Siti su misura, WordPress modulare, sviluppo full-stack, SEO tecnica e GEO. "
        "Prestazioni 100/100 come obiettivo da misurare.\n"
        "2. SaaS, gestionali verticali come Aurea Pro e soluzioni per la ristorazione, automazioni AI.\n"
        "3. Editoria indipendente, KDP, scrittura e produzione musicale.")


def dominio(testo):
    from jarvis_vi.comprensione import analizza
    return analizza(testo).profilo


def istruzioni(testo):
    from jarvis_vi.comprensione import analizza
    from jarvis_vi.personalita import guida
    from jarvis_vi import registro,interprete
    return guida(analizza(testo))+"\n"+registro.guida(testo,locale=interprete._MAC.get())
