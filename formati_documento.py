"""Conversioni in memoria. Nessuna macro, formula o applicazione esterna viene avviata."""
import io
import re
import textwrap
import zipfile

OFFICE = {".docx", ".xlsx", ".pptx"}
ODF = {".odt", ".ods", ".odp"}
BINARI = OFFICE | ODF | {".pdf"}
MAX_FILE = 8 * 1024 * 1024
MAX_TESTO = 100000


def _controlla_zip(dati):
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        if len(z.infolist()) > 1500 or sum(i.file_size for i in z.infolist()) > 32 * 1024 * 1024:
            raise ValueError("Il documento compresso supera i limiti di lettura.")
        if any(re.search(r"vbaproject|activex|embeddings/|_xmlsignatures|externallinks/|scripts/|basic/|signatures.xml", n, re.I)
               for n in z.namelist()):
            raise ValueError("Documento firmato o con componenti attivi. Occorre una copia semplice.")
        for n in z.namelist():
            if n.endswith((".xml", ".rels")) and b"<!DOCTYPE" in z.read(n).upper():
                raise ValueError("Dichiarazioni XML non consentite.")


def _office(tipo, dati):
    origine = io.BytesIO(dati) if dati is not None else None
    if origine:
        _controlla_zip(dati)
    if tipo == ".docx":
        from docx import Document
        return Document(origine)
    if tipo == ".xlsx":
        import openpyxl
        return openpyxl.load_workbook(origine, keep_links=False) if origine else openpyxl.Workbook()
    from pptx import Presentation
    return Presentation(origine)


def _paragrafi(tipo, doc):
    if tipo == ".docx":
        yield from doc.paragraphs
        tabelle = doc.tables
    else:
        tabelle = []
        for slide in doc.slides:
            for forma in slide.shapes:
                if forma.has_text_frame:
                    yield from forma.text_frame.paragraphs
                if forma.has_table:
                    tabelle.append(forma.table)
    for tabella in tabelle:
        for riga in tabella.rows:
            for cella in riga.cells:
                yield from (cella.paragraphs if tipo == ".docx" else cella.text_frame.paragraphs)


def _celle(doc):
    for foglio in doc:
        if foglio.max_row * foglio.max_column > 120000:
            raise ValueError("Il foglio è troppo esteso.")
        for riga in foglio.iter_rows():
            for cella in riga:
                if cella.value is not None:
                    yield cella


def _pdf(dati):
    from pypdf import PdfReader
    pdf = PdfReader(io.BytesIO(dati))
    if pdf.is_encrypted or len(pdf.pages) > 160:
        raise ValueError("Il PDF è protetto o supera 160 pagine.")
    return pdf


def leggi(tipo, dati):
    if tipo == ".pdf":
        righe = (p.extract_text() or "" for p in _pdf(dati).pages)
    elif tipo in ODF:
        righe = [_opendocument(tipo, dati)]
    elif tipo in OFFICE:
        doc = _office(tipo, dati)
        if tipo == ".xlsx":
            righe = (f"{c.parent.title}!{c.coordinate}  {c.value}" for c in _celle(doc))
        else:
            righe = (p.text for p in _paragrafi(tipo, doc))
    else:
        return dati.decode("utf-8")
    parti, totale = [], 0
    for riga in righe:
        totale += len(riga) + 1
        if totale > MAX_TESTO:
            raise ValueError("Il testo supera il limite di anteprima.")
        parti.append(riga)
    testo = "\n".join(parti)
    if not testo.strip():
        raise ValueError("Non ho trovato testo estraibile. Per una scansione serve il riconoscimento ottico.")
    return testo


def _aggiungi_pdf(prima, testo):
    from pypdf import PdfWriter
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.pagesizes import A4
    try:
        testo.encode("cp1252")
    except UnicodeError:
        raise ValueError("Per questi caratteri usi un documento Word.")
    pagina = io.BytesIO()
    canvas = Canvas(pagina, pagesize=A4)
    y = 788
    for linea in testo.splitlines():
        for parte in textwrap.wrap(linea, width=70) or [""]:
            if y < 54:
                canvas.showPage()
                y = 788
            canvas.setFont("Helvetica", 11)
            canvas.drawString(48, y, parte)
            y -= 16
    canvas.save()
    if not prima:
        return pagina.getvalue()
    originale = _pdf(prima)
    if any(k in originale.root_object for k in ("/AcroForm", "/Perms", "/OpenAction", "/AA")):
        raise ValueError("Non modifico PDF con moduli, firme o azioni automatiche.")
    writer = PdfWriter(clone_from=originale)
    writer.append(_pdf(pagina.getvalue()))
    uscita = io.BytesIO()
    writer.write(uscita)
    return uscita.getvalue()


def modifica(tipo, prima, testo, cerca=None):
    if tipo in ODF:
        return _opendocument(tipo, prima, testo, cerca)
    if tipo == ".pdf":
        if cerca:
            raise ValueError("Posso aggiungere pagine al PDF. Per sostituire testo serve il documento sorgente.")
        return _aggiungi_pdf(prima, testo)
    doc = _office(tipo, prima)
    if cerca:
        if tipo == ".xlsx":
            elementi = [c for c in _celle(doc) if c.data_type == "s" and cerca in c.value]
        else:
            elementi = [r for p in _paragrafi(tipo, doc) for r in p.runs if cerca in r.text]
        if len(elementi) != 1:
            raise ValueError("Indichi un testo univoco nella stessa cella o nello stesso blocco formattato.")
        elemento = elementi[0]
        campo = "value" if tipo == ".xlsx" else "text"
        attuale = getattr(elemento, campo)
        if attuale.count(cerca) != 1:
            raise ValueError("Il testo compare più volte.")
        setattr(elemento, campo, attuale.replace(cerca, testo))
        if tipo == ".xlsx":
            elemento.data_type = "s"
    elif tipo == ".docx":
        for linea in testo.splitlines():
            doc.add_paragraph(linea)
    elif tipo == ".xlsx":
        for linea in testo.splitlines():
            valori = linea.split("\t")
            if len(valori) > 256 or any(len(v) > 32767 for v in valori):
                raise ValueError("La riga supera il limite del foglio.")
            doc.active.append(valori)
            for cella in doc.active[doc.active.max_row]:
                if cella.value is not None:
                    cella.data_type = "s"
    else:
        if len(testo) > 500:
            raise ValueError("Per una diapositiva usi al massimo 500 caratteri.")
        slide = doc.slides.add_slide(doc.slide_layouts[1])
        titolo, _, corpo = testo.partition("\n")
        slide.shapes.title.text = titolo
        slide.placeholders[1].text = corpo
    uscita = io.BytesIO()
    doc.save(uscita)
    return uscita.getvalue()


def _opendocument(tipo, dati, testo=None, cerca=None):
    """Note, righe e diapositive OpenDocument senza conversioni esterne."""
    from odf import draw, opendocument, table, text, teletype
    if dati is None:
        doc = {".odt": opendocument.OpenDocumentText, ".ods": opendocument.OpenDocumentSpreadsheet,
               ".odp": opendocument.OpenDocumentPresentation}[tipo]()
    else:
        _controlla_zip(dati)
        doc = opendocument.load(io.BytesIO(dati))
    if testo is None:
        righe = [teletype.extractText(n) for n in doc.getElementsByType(text.P)]
        return "\n".join(righe)
    if cerca:
        nodi = [n for p in doc.getElementsByType(text.P) for n in p.childNodes
                if n.nodeType == n.TEXT_NODE and cerca in n.data]
        if len(nodi) != 1 or nodi[0].data.count(cerca) != 1:
            raise ValueError("Indichi un unico testo, senza cambi di formattazione.")
        n = nodi[0]
        if tipo == ".ods":
            cella = n.parentNode.parentNode
            if cella.tagName != "table:table-cell" or cella.getAttribute("valuetype") != "string" or cella.getAttribute("formula"):
                raise ValueError("Posso sostituire solo il testo di una cella semplice.")
        n.data = n.data.replace(cerca, testo)
    elif tipo == ".odt":
        for linea in testo.splitlines():
            doc.text.addElement(text.P(text=linea))
    elif tipo == ".ods":
        fogli = doc.getElementsByType(table.Table)
        if not fogli:
            fogli = [table.Table(name="Foglio 1")]
            doc.spreadsheet.addElement(fogli[0])
        for linea in testo.splitlines():
            riga = table.TableRow()
            for valore in linea.split("\t"):
                cella = table.TableCell(valuetype="string")
                cella.addElement(text.P(text=valore))
                riga.addElement(cella)
            fogli[0].addElement(riga)
    else:
        pagina = draw.Page(name="Pagina " + str(len(doc.getElementsByType(draw.Page)) + 1),
                           masterpagename="Default")
        cornice = draw.Frame(x="2cm", y="2cm", width="20cm", height="13cm")
        corpo = draw.TextBox()
        for linea in testo.splitlines():
            corpo.addElement(text.P(text=linea))
        cornice.addElement(corpo)
        pagina.addElement(cornice)
        doc.presentation.addElement(pagina)
    uscita = io.BytesIO()
    doc.write(uscita)
    return uscita.getvalue()
