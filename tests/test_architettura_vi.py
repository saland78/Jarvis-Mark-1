"""Vincoli di dipendenza e contesti. Il server è il punto di composizione."""
import ast
from pathlib import Path
import unittest
from unittest.mock import patch
import server

ROOT=Path(__file__).resolve().parents[1]
class Architettura(unittest.TestCase):
    def test_struttura(self):
        for nome in "assist deals missions persona model_bridge tools connected_tools pocket security web_security".split():
            with self.subTest(modulo=nome):
                p=ROOT/"jarvis_vi"/(nome+".py")
                self.assertTrue(p.is_file(),nome)
                for n in ast.walk(ast.parse(p.read_text())):
                    if isinstance(n,ast.Import):
                        self.assertNotIn("server",[a.name for a in n.names])
                    if isinstance(n,ast.ImportFrom):
                        self.assertNotIn(n.module,("server","codex_bridge"))
    def test_canale_limitato(self):
        with patch.multiple(server, PERSONALE=True, MARK_V=True):
            with patch.object(server,'risposta_pannello',return_value=('prova',{})) as rispondi:
                server.risposta_whatsapp("come stai?",dict(locale=True,_filo="falso",anteprima="falsa"))
                d=rispondi.call_args.args[1]
                self.assertFalse(d["locale"])
                self.assertNotIn("_filo",d)
                self.assertNotIn("anteprima",d)
    def test_competenze(self):
        import inspect
        for funzione in (server.risposta_whatsapp,server.H._chat,server._ragiona,server.strumenti_sessione):
            self.assertIn("jarvis_vi",inspect.getsource(funzione))

    def test_isolamento_moduli(self):
        from jarvis_vi import connected_tools as c
        stato=dict(canale="voce",locale=True,dialogo={"tipo":"analisi_mercato","attesa":"settore"},
                   _filo={"bozza":"privata"},_profilo_wa="privato")
        def passo(env,q,normalizzato,d,cerca,annuncia):
            self.assertNotIn("_filo",d)
            self.assertNotIn("_profilo_wa",d)
            self.assertNotIn("locale",d)
            d["dialogo"]["attesa"]="cliente"
            d["_bozza"]="spurio"
        with patch.object(c.missions,"continua",side_effect=passo),patch.object(
                c.azioni_vault,"gestisci",return_value=("prova",{})):
            c.gestisci({},None,"test","pane","pane",stato,None,None)
        self.assertNotIn("_bozza",stato)
        self.assertEqual(stato["dialogo"]["attesa"],"settore")

    def test_nessuna_elevazione(self):
        from jarvis_vi import connected_tools as c
        stato=dict(canale="whatsapp",locale=False,dialogo={})
        def cambia(*args):
            args[-1].update(locale=True,_ingresso_verificato=True,_consulta=True)
            return "prova",{}
        with patch.object(c.dialogo_vi,"gestisci",side_effect=cambia):
            c.gestisci({},None,"test","pane","pane",stato,None,None)
        self.assertFalse(stato["locale"])
        self.assertNotIn("_ingresso_verificato",stato)
        self.assertTrue(stato["_consulta"])
