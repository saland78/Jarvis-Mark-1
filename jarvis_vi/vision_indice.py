"""Processo Vision persistente, canale privato binario, nessun file immagine su disco."""
import os
import select
import subprocess
import time
from . import ocr_documenti as ocr


class Lettore:
    processo=None
    def __init__(self,solo_soggetti=False):
        self.opzioni=['--solo-soggetti'] if solo_soggetti else []

    def close(self):
        p,self.processo=self.processo,None
        if p:
            if p.poll() is None:p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()

    def leggi(self,raw):
        if not 0<len(raw)<=ocr._LIMITE:raise ValueError
        if not self.processo:
            with ocr._lock:
                _,exe=ocr._strumento()
            self.processo=subprocess.Popen(['/usr/bin/nice','-n','10',str(exe),'--indice','--serie',*self.opzioni],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
        p=self.processo
        fine=time.monotonic()+24
        def ricevi(n):
            dati=bytearray()
            while len(dati)<n:
                if not select.select([p.stdout],[],[],max(0,fine-time.monotonic()))[0]:raise TimeoutError
                blocco=os.read(p.stdout.fileno(),n-len(dati))
                if not blocco:raise EOFError
                dati.extend(blocco)
            return dati
        try:
            vista=memoryview(len(raw).to_bytes(4,'big')+raw)
            os.set_blocking(p.stdin.fileno(),False)
            while vista:
                if not select.select([],[p.stdin],[],max(0,fine-time.monotonic()))[1]:raise TimeoutError
                vista=vista[os.write(p.stdin.fileno(),vista):]
            n=int.from_bytes(ricevi(4),'big')
            if n>256000:raise ValueError
            return ricevi(n).decode().rstrip()
        except (OSError,ValueError,EOFError) as e:
            self.close()
            raise ValueError("Vision non disponibile") from e
