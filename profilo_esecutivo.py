"""Profilo locale e istruzioni minime per ogni specialista."""

ASSI = ("Andrea Salardi lavora da solo con AndreaDesign, come ditta individuale, web designer e SEO specialist a Modena.\n"
        "1. Siti su misura, WordPress/WooCommerce, e-commerce, sviluppo full-stack, SEO tecnica e GEO, digital marketing. "
        "Prestazioni 100/100 come obiettivo da misurare.\n"
        "2. Analisi, ricerca lead, SaaS, gestionali verticali come Aurea Pro, automazioni AI, analisi dati e strategie.\n"
        "3. Editoria indipendente, KDP, scrittura e produzione musicale. Non assumere attività di affitti brevi.")


def dominio(testo):
    from jarvis_vi.comprensione import analizza
    return analizza(testo).profilo


def istruzioni(testo):
    from jarvis_vi.comprensione import analizza
    from jarvis_vi.personalita import guida
    from jarvis_vi import registro,interprete
    return guida(analizza(testo))+"\n"+registro.guida(testo,locale=interprete._MAC.get())
