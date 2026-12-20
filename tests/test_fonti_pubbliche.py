import io
import json
import unittest
from unittest.mock import patch

import ricerca_pubblica


_FONTE_A = "https://esempio.test/archivio"
_FONTE_B = "https://esempio.test/bollettino"


def _risposta(parti, supporti, fonti=(_FONTE_A,)):
    return {"candidates": [{
        "content": {"parts": parti},
        "groundingMetadata": {
            "groundingChunks": [{"web": {"uri": fonte}} for fonte in fonti],
            "groundingSupports": supporti,
        },
    }]}


def _supporto(testo, *, parte=None, prima="", fonte=0, fine=None):
    segmento = {"endIndex": len((prima + testo).encode("utf-8")) if fine is None else fine, "text": testo}
    if prima:
        segmento["startIndex"] = len(prima.encode("utf-8"))
    if parte is not None:
        segmento["partIndex"] = parte
    return {"segment": segmento, "groundingChunkIndices": [fonte]}


class FontiPubbliche(unittest.TestCase):
    def ricerca(self, risposta):
        corpo = io.BytesIO(json.dumps(risposta).encode("utf-8"))
        with patch.object(ricerca_pubblica, "_sospesa_fino", 0), \
                patch.object(ricerca_pubblica.urllib.request, "urlopen", return_value=corpo) as chiamata:
            esito = ricerca_pubblica.google("Domanda di prova", "https://gemini.test/", "prova",
                                            {"x-goog-api-key": "finta"})
        chiamata.assert_called_once()
        return esito

    def test_tutte_le_frasi_sono_coperte_con_offset_utf8(self):
        prima = "L’Aquila è in Abruzzo. "
        seconda = "L’Umbria è distinta"
        testo = prima + seconda + "."
        risposta = _risposta([{"text": testo}], [
            _supporto(prima.rstrip(". ")),
            _supporto(seconda, prima=prima, fonte=1),
        ], (_FONTE_A, _FONTE_B))
        self.assertEqual(self.ricerca(risposta), testo + f"\n[FONTE: {_FONTE_A}]\n[FONTE: {_FONTE_B}]")

    def test_frase_o_numero_non_coperti_attivano_il_fallback(self):
        prima = "L’Italia ha venti regioni"
        for seguito in (". La capitale è Berlino.", " e 400 province.", " e una temperatura di -5 °C."):
            with self.subTest(seguito=seguito):
                risposta = _risposta([{"text": prima + seguito}], [_supporto(prima)])
                self.assertIsNone(self.ricerca(risposta))

    def test_gli_indici_riguardano_le_parti_incluse_quelle_di_ragionamento(self):
        prima = "Roma è la capitale. "
        seconda = "Il Tevere la attraversa."
        risposta = _risposta([{"thought": True, "text": "ragionamento interno"},
                             {"text": prima}, {"text": seconda}], [
            _supporto(prima, parte=1), _supporto(seconda, parte=2),
        ])
        self.assertEqual(self.ricerca(risposta), prima + seconda + f"\n[FONTE: {_FONTE_A}]")
        risposta["candidates"][0]["groundingMetadata"]["groundingSupports"] = [_supporto(prima)]
        self.assertIsNone(self.ricerca(risposta))

    def test_spostamento_in_caratteri_al_posto_dei_byte_non_e_accettato(self):
        testo = "L’Aquila è in Abruzzo."
        self.assertIsNone(self.ricerca(_risposta([{"text": testo}],
                                                [_supporto(testo, fine=len(testo))])))

    def test_indici_fuori_intervallo_o_finti_non_sono_fonti(self):
        testo = "Roma è la capitale."
        for argomenti in ({"fonte": True}, {"fonte": 1}, {"fonte": -1}, {"parte": 1}, {"fine": 500}):
            with self.subTest(argomenti=argomenti):
                self.assertIsNone(self.ricerca(_risposta([{"text": testo}], [_supporto(testo, **argomenti)])))

    def test_riferimento_non_valido_non_e_accettato(self):
        testo = "Roma è la capitale."
        for fontea in ("http://esempio.test", "https://utente@esempio.test", "https://localhost/a",
                       "https://esempio.test:444/a", "https://esempio.test/a[forzato]", "https://esempio.test/a\n"):
            with self.subTest(fonte=fontea):
                self.assertIsNone(self.ricerca(_risposta([{"text": testo}], [_supporto(testo)], (fontea,))))

    def test_rifiuta_estratto_incoerente_o_risposta_malformata(self):
        testo = "Roma è la capitale."
        for risposta in (_risposta([{"text": testo}], [_supporto("Lima è la capitale.")]),
                         _risposta([{"text": testo}], [None]),
                         _risposta([{"text": testo}], [])):
            self.assertIsNone(self.ricerca(risposta))


if __name__ == "__main__":
    unittest.main()
