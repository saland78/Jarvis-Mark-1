"""Registro delle capacità realmente disponibili. Nessuna esecuzione dinamica."""
from dataclasses import dataclass
import registro_strumenti

@dataclass(frozen=True)
class Sessione:
    mark_iv: object
    mark_v: object
    sentinella: object

    def elenco(self, env):
        return registro_strumenti.costruisci(env=env,mark_iv=self.mark_iv,mark_v=self.mark_v,
                                             sentinella=self.sentinella)
