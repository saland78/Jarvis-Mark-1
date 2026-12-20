"""Prepara l'accesso Wi-Fi e il servizio di Jarvis Base per l'utente del Mac."""

import json
import os
import plistlib
import re
import secrets
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from rete_locale import DATI, _indirizzo
from impostazioni import _leggi_env


ROOT = Path(__file__).resolve().parent
ETICHETTA = "it.andreadesign.jarvis-base"
INSTALLAZIONE = Path.home() / "Library" / "Application Support" / "AndreaDesign" / "Jarvis Base"


def _esegui(*comando):
    return subprocess.check_output(comando, text=True, timeout=30).strip()


def _certificati(config):
    openssl = shutil.which("openssl")
    if not openssl:
        raise SystemExit("OpenSSL non è disponibile.")
    ca, chiave_ca = DATI / "ca.pem", DATI / "ca.key"
    nome = config["nome"]
    if not (ca.exists() and chiave_ca.exists()):
        subprocess.run(
            [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "3650",
             "-subj", "/CN=Jarvis Base - Rete locale",
             "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
             "-addext", "keyUsage=critical,keyCertSign,cRLSign",
             "-addext", f"nameConstraints=critical,permitted;DNS:{nome},permitted;IP:{config['ip_certificato']}/255.255.255.255",
             "-keyout", chiave_ca, "-out", ca],
            check=True, capture_output=True,
        )
    certificato = DATI / "mac.pem"
    if certificato.exists() and subprocess.run(
        [openssl, "x509", "-checkend", "2592000", "-noout", "-in", certificato], capture_output=True,
    ).returncode == 0:
        dettagli = subprocess.run(
            [openssl, "x509", "-noout", "-text", "-in", certificato], capture_output=True, text=True,
        ).stdout
        if "X509v3 Authority Key Identifier" in dettagli:
            return
    estensioni = DATI / "mac.ext"
    estensioni.write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        f"extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n"
        f"subjectAltName=DNS:{nome},IP:{config['ip_certificato']}\n"
    )
    richiesta, chiave = DATI / "mac.csr", DATI / "mac.key"
    subprocess.run(
        [openssl, "req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={nome}",
         "-keyout", chiave, "-out", richiesta], check=True, capture_output=True,
    )
    subprocess.run(
        [openssl, "x509", "-req", "-in", richiesta, "-CA", ca, "-CAkey", chiave_ca,
         "-CAcreateserial", "-out", certificato, "-days", "365", "-sha256", "-extfile", estensioni],
        check=True, capture_output=True,
    )


def _profilo():
    openssl = shutil.which("openssl")
    certificato = subprocess.check_output(
        [openssl, "x509", "-in", DATI / "ca.pem", "-outform", "DER"], timeout=10,
    )
    destinazione = DATI / "Jarvis-rete.mobileconfig"
    if destinazione.exists():
        return
    profilo = {
        "PayloadType": "Configuration", "PayloadVersion": 1,
        "PayloadIdentifier": "it.andreadesign.jarvis-base.rete", "PayloadUUID": str(uuid.uuid4()),
        "PayloadDisplayName": "Jarvis Base · Rete locale",
        "PayloadDescription": "Certificato per il pannello Jarvis Base sul tuo Mac.",
        "PayloadContent": [{
            "PayloadType": "com.apple.security.root", "PayloadVersion": 1,
            "PayloadIdentifier": "it.andreadesign.jarvis-base.rete.ca", "PayloadUUID": str(uuid.uuid4()),
            "PayloadDisplayName": "Jarvis Base - Rete locale", "PayloadCertificateFileName": "Jarvis-CA.cer",
            "PayloadContent": certificato,
        }],
    }
    destinazione.write_bytes(plistlib.dumps(profilo))
    (DATI / "Jarvis-CA.cer").write_bytes(certificato)


def _ambiente():
    file = ROOT / ".env"
    correnti = file.read_text().splitlines()
    imposta = {"JARVIS_HOST": "127.0.0.1", "JARVIS_WIFI": "1", "JARVIS_OLLAMA_AUTOSTART": "1"}
    righe = [r for r in correnti if r.split("=", 1)[0].strip() not in imposta]
    righe.extend(f"{chiave}={valore}" for chiave, valore in imposta.items())
    testo = "\n".join(righe) + "\n"
    if testo != file.read_text():
        temporaneo = file.with_suffix(".nuovo")
        temporaneo.write_text(testo)
        temporaneo.replace(file)


def prepara():
    os.umask(0o077)
    DATI.mkdir(mode=0o700, exist_ok=True)
    dati = DATI / "rete.json"
    if dati.exists():
        config = json.loads(dati.read_text())
    else:
        interfaccia = "en0"
        rete = _indirizzo(interfaccia)
        nome = _esegui("/usr/sbin/scutil", "--get", "LocalHostName").lower() + ".local"
        if not rete or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\.local", nome):
            raise SystemExit("Collega il Mac alla Wi-Fi per preparare l’accesso dal telefono.")
        config = {"nome": nome, "ip_certificato": str(rete.ip), "interfaccia": interfaccia,
                  "codice": f"{secrets.randbelow(100_000_000):08d}", "token": secrets.token_urlsafe(36)}
        dati.write_text(json.dumps(config))
    _certificati(config)
    _profilo()
    _ambiente()


def _copia_servizio():
    destinazione = INSTALLAZIONE
    destinazione.mkdir(mode=0o700, parents=True, exist_ok=True)
    if ROOT == destinazione:
        return
    for file in ROOT.glob("*.py"):
        shutil.copy2(file, destinazione / file.name)
    for cartella in ("web", ".rete-jarvis"):
        shutil.copytree(ROOT / cartella, destinazione / cartella, dirs_exist_ok=True)
    for cartella in (".venv", "modelli", "cervello"):
        if (ROOT / cartella).exists() and not (destinazione / cartella).exists():
            shutil.copytree(ROOT / cartella, destinazione / cartella, symlinks=True)
    voce = _leggi_env().get("JARVIS_VOCE_CONFIG", "")
    testo_env = (ROOT / ".env").read_text()
    if voce:
        sorgente = Path(voce).expanduser().resolve()
        profilo = destinazione / "profilo-voce"
        profilo.mkdir(mode=0o700, exist_ok=True)
        shutil.copy2(sorgente.with_name("italiano.py"), profilo / "italiano.py")
        shutil.copytree(sorgente.parent / "lingua", profilo / "lingua", dirs_exist_ok=True)
        configurazione = json.loads(sorgente.read_text())
        (profilo / "config.json").write_text(json.dumps({"elevenlabs": configurazione["elevenlabs"]}))
        righe = [r for r in testo_env.splitlines() if not r.startswith("JARVIS_VOCE_CONFIG=")]
        righe.append(f"JARVIS_VOCE_CONFIG={profilo / 'config.json'}")
        testo_env = "\n".join(righe) + "\n"
    (destinazione / ".env").write_text(testo_env)


def installa():
    prepara()
    _copia_servizio()
    cartella = Path.home() / "Library" / "LaunchAgents"
    cartella.mkdir(exist_ok=True)
    manifesto = cartella / f"{ETICHETTA}.plist"
    file = {
        "Label": ETICHETTA, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10, "Umask": 0o077,
        "ProgramArguments": [str(INSTALLAZIONE / ".venv/bin/python"), "-u", str(INSTALLAZIONE / "server.py")],
        "WorkingDirectory": str(INSTALLAZIONE),
        "EnvironmentVariables": {"PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        "StandardOutPath": str(INSTALLAZIONE / "server.log"), "StandardErrorPath": str(INSTALLAZIONE / "server.log"),
    }
    dominio = f"gui/{os.getuid()}"
    servizio = f"{dominio}/{ETICHETTA}"
    dati = plistlib.dumps(file)
    registrato = subprocess.run(["/bin/launchctl", "print", servizio], capture_output=True).returncode == 0
    if registrato and manifesto.exists() and manifesto.read_bytes() == dati:
        subprocess.run(["/bin/launchctl", "kickstart", "-k", servizio], check=True)
        return
    if registrato:
        subprocess.run(["/bin/launchctl", "bootout", servizio], check=True)
    manifesto.write_bytes(dati)
    subprocess.run(["/bin/launchctl", "enable", servizio], check=True)
    subprocess.run(["/bin/launchctl", "bootstrap", dominio, manifesto], check=True)


if __name__ == "__main__":
    installa() if "--installa" in sys.argv else prepara()
