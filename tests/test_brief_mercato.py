"""Collaudo sui due ingressi reali, con vault temporaneo e rete simulata."""
import test_azienda
import server
import router_intenti
from unittest import TestCase
from unittest.mock import patch


class Brief(TestCase):
    setUp = test_azienda.Azienda.setUp
    nota = test_azienda.Azienda.nota
    chiedi = test_azienda.Azienda.chiedi

    def wa(self, q, profilo="a"):
        r, e = server.risposta_whatsapp(q, {"_profilo_wa": profilo})
        if e.get("_evento_wa"):
            server.vi_dialoghi.salva(self.env["JARVIS_MARK_III_CRONOLOGIA"], e["_evento_wa"])
        return r

    def test_prefisso(self):
        for q in ("Mi puoi fare una analisi di mercato", "Vorrei un'analisi di mercato per il settore",
                  "Fammi un'analisi di mercato per capire se", "Analisi di mercato per favore"):
            with self.subTest(q=q):
                self.assertEqual(router_intenti.mercato(q).argomento, "")

    @patch("analisi_mercato.agente",return_value={"fonti":[]})
    def test_turni(self, agente):
        self.assertIn("settore", self.wa("Mi puoi fare una analisi di mercato"))
        self.assertIn("settore", self.wa("sì"))
        self.assertIn("settore", self.wa("ehm vorrei capire se"))
        self.assertIn("obiettivo", self.wa("gestionali per ristoranti"))
        self.assertIn("settore", self.wa("Analisi di mercato", "b"))
        self.assertIn("area", self.wa("misurare la domanda"))
        self.assertIn("decisione", self.wa("Francia"))
        self.web.assert_not_called()
        agente.assert_not_called()
        r = self.wa("lanciare un servizio")
        self.assertIn("outputs/analisi-mercato", r)
        self.assertEqual({a.args[0] for a in agente.call_args_list},
                         {"interno","domanda","concorrenza","verifica"})
        for a in self.web.call_args_list:
            self.assertIn("francia", a.args[0].lower())
            self.assertNotIn("Italia", a.args[0])
            self.assertNotIn("lanciare", a.args[0])
        self.assertIn("lanciare un servizio", next((self.v/"outputs").rglob("*.md")).read_text())

    def test_mac(self):
        self.assertIn("settore", self.chiedi("Analisi di mercato"))
        self.assertIn("obiettivo", self.chiedi("gelati"))
        self.assertIn("clientela", self.chiedi("stimare la domanda in Italia"))
        self.assertIn("decisione", self.chiedi("famiglie"))
        self.web.assert_not_called()

    def test_privato(self):
        self.nota("projects/clienti/Rosa Bianchi/00-anagrafica/cliente.md","Scheda")
        self.chiedi("Analisi di mercato")
        self.assertIn("settore", self.chiedi("Rosa Bianchi"))
        self.web.assert_not_called()

    @patch("analisi_mercato.agente",return_value={"fonti":[]})
    def test_area_iniziale(self, agente):
        self.assertIn("settore", self.chiedi("Vorrei un'analisi di mercato in Italia"))
        self.assertIn("obiettivo", self.chiedi("ehm gestionali per ristoranti"))
        self.assertIn("obiettivo", self.chiedi("procedi"))
        self.assertIn("decisione", self.chiedi("capire la domanda"))
        self.assertIn("decisione", self.chiedi("okay"))
        self.web.assert_not_called()
        agente.assert_not_called()

    @patch("analisi_mercato.agente",return_value={"fonti":[]})
    def test_obiettivo_iniziale(self, agente):
        self.assertIn("settore", self.chiedi("Fai un'analisi di mercato per valutare la domanda"))
        self.assertIn("area", self.chiedi("gestionali per ristoranti"))
        self.assertIn("decisione", self.chiedi("senza limiti geografici"))
        self.web.assert_not_called()
        agente.assert_not_called()

    def test_parentesi(self):
        self.assertIn("settore", self.chiedi("analisi di mercato"))
        self.assertIn("obiettivo", self.chiedi("gelati"))
        self.chiedi("come stai?")
        self.assertIn("area", self.chiedi("misurare la domanda"))
        self.assertIn("interrotto", self.chiedi("annulla"))
        self.web.assert_not_called()

    def test_piu_campi_subito(self):
        r=self.chiedi("Analisi di mercato per gestionali per ristoranti in Francia, obiettivo misurare la domanda")
        self.assertIn("decisione",r)
        self.web.assert_not_called()

    def test_area_facoltativa(self):
        self.chiedi("Analisi di mercato")
        self.chiedi("gestionali per ristoranti")
        self.chiedi("misurare la domanda")
        self.assertIn("decisione",self.chiedi("non pertinente"))
        self.web.assert_not_called()

    def test_frammento_vocale(self):
        self.assertIn("settore",self.chiedi("Vorrei un'analisi di mercato per quello che riguarda il"))
        self.assertIn("settore",self.chiedi("volevo chiederti se potevi"))
        self.web.assert_not_called()

    def test_comandi_fuori_raccolta(self):
        import brief_mercato
        for canale,attesa in (("voce","settore"),("whatsapp","obiettivo")):
            for q in ("dimmi il meteo di domani","ricordami di chiamare il commercialista domani",
                      "leggimi le mail","scrivimi una mail per Marco","metti la sveglia alle sette",
                      "spegni il Mac","che ore sono","accendi la luce","Jarvis mostrami le ultime note"):
                with self.subTest(canale=canale,q=q):
                    turno=dict(canale=canale,dialogo=dict(tipo="analisi_mercato",attesa=attesa))
                    self.assertIsNone(brief_mercato.raccogli(self.v,turno,q,self.web,None))
                    self.assertNotIn("_tema_lavoro",turno)
        self.web.assert_not_called()

    @patch("analisi_mercato.agente",return_value={"fonti":[]})
    def test_nessun_comando_come_area(self,agente):
        import brief_mercato
        for area in ("dimmi gli appuntamenti di domani","la mia agenda","i documenti della riunione"):
            with self.subTest(area=area):
                dati=dict(dialogo=dict(tipo="analisi_mercato",attesa="area",
                    campi=dict(settore="gelati",obiettivo="stimare la domanda",
                               clientela="famiglie",decisione="aprire un negozio")))
                brief_mercato.raccogli(self.v,dati,area,self.web,lambda *a:None)
                self.web.assert_not_called()
                agente.assert_not_called()

    def test_meteo_non_diventa_settore(self):
        self.chiedi("Analisi di mercato")
        self.assertIn("città",self.chiedi("dimmi il meteo di domani"))
