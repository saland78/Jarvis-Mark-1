// La registrazione viene inviata solo al server locale e resta in memoria.
let registratoreLocale = null;
let dettaturaInCorso = false;
let svegliaLocale = null;
const FORMATI_VOCE = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'];

function creaRegistratore(microfono) {
  const mimeType = FORMATI_VOCE.find(tipo => MediaRecorder.isTypeSupported(tipo));
  return new MediaRecorder(microfono, mimeType ? { mimeType } : undefined);
}

function fermaSvegliaLocale() {
  const sessione = svegliaLocale;
  if (!sessione) return;
  svegliaLocale = null;
  clearInterval(sessione.timer);
  if (sessione.registratore?.state === 'recording') sessione.registratore.stop();
  sessione.microfono?.getTracks().forEach(traccia => traccia.stop());
  sessione.fonte?.disconnect();
  sessione.richiesta?.abort();
  const pulsante = $('wake-locale');
  pulsante.setAttribute('aria-pressed', 'false');
  pulsante.textContent = 'Ascolto sveglia';
}

function ascoltaFraseSveglia(sessione) {
  if (svegliaLocale !== sessione || document.hidden) return;
  const registratore = creaRegistratore(sessione.microfono);
  const frammenti = [];
  const campioni = new Float32Array(sessione.analisi.fftSize);
  const inizio = performance.now();
  let ultimaVoce = 0;
  sessione.registratore = registratore;
  registratore.ondataavailable = evento => {
    if (evento.data.size) frammenti.push(evento.data);
  };
  registratore.onerror = () => fermaSvegliaLocale();
  registratore.onstop = async () => {
    clearInterval(sessione.timer);
    if (svegliaLocale !== sessione) return;
    try {
      if (ultimaVoce && frammenti.length) {
        const audio = new Blob(frammenti, {type: registratore.mimeType || frammenti[0].type});
        sessione.richiesta = new AbortController();
        const risposta = await fetch('/trascrivi', {method:'POST', body:audio, signal:sessione.richiesta.signal});
        const dati = await risposta.json();
        if (svegliaLocale !== sessione) return;
        if (risposta.ok && dati.sveglia) {
          fermaSvegliaLocale();
          inviaDettatura(dati.testo, dati.concorde);
          return;
        }
      }
      ascoltaFraseSveglia(sessione);
    } catch (_) {
      if (svegliaLocale === sessione) {
        fermaSvegliaLocale();
        $('reply').textContent = 'Ascolto interrotto. Tocca Ascolto sveglia per riprovare.';
      }
    }
  };
  registratore.start();
  sessione.timer = setInterval(() => {
    sessione.analisi.getFloatTimeDomainData(campioni);
    let energia = 0;
    for (const campione of campioni) energia += campione * campione;
    const rms = Math.sqrt(energia / campioni.length);
    const ora = performance.now();
    if (rms > 0.012) ultimaVoce = ora;
    if (ora - inizio > 6500 || (ultimaVoce && ora - ultimaVoce > 900)) {
      clearInterval(sessione.timer);
      if (registratore.state === 'recording') registratore.stop();
    }
  }, 70);
}

async function attivaSvegliaLocale() {
  if (svegliaLocale) { fermaSvegliaLocale(); return; }
  window.arrestaInterruzioneVocale?.();
  if (dettaturaInCorso || elaboro || talking || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) return;
  const sessione = {};
  svegliaLocale = sessione;
  try {
    const audio = audioCtx();
    const ripresa = audio.resume();
    ripresa.catch(() => {});
    sessione.microfono = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true}});
    if (svegliaLocale !== sessione || document.hidden) {
      sessione.microfono.getTracks().forEach(traccia => traccia.stop());
      return;
    }
    await ripresa;
    if (svegliaLocale !== sessione) return;
    sessione.fonte = audio.createMediaStreamSource(sessione.microfono);
    sessione.analisi = audio.createAnalyser();
    sessione.fonte.connect(sessione.analisi);
    $('wake-locale').setAttribute('aria-pressed', 'true');
    $('wake-locale').textContent = 'Ferma ascolto';
    $('reply').textContent = 'Ascolto la frase di sveglia.';
    ascoltaFraseSveglia(sessione);
  } catch (_) {
    if (svegliaLocale !== sessione) return;
    fermaSvegliaLocale();
    $('reply').textContent = 'Consenti il microfono per usare la sveglia.';
  }
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) fermaSvegliaLocale();
});
window.addEventListener('pagehide', fermaSvegliaLocale);

async function dettaComando() {
  if (registratoreLocale?.state === 'recording') {
    registratoreLocale.stop();
    return;
  }
  if (dettaturaInCorso || elaboro) return;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    $('reply').textContent = 'Il microfono richiede un navigatore compatibile e un indirizzo locale sicuro.';
    return;
  }

  const pulsante = $('m');
  const precedente = $('reply').textContent;
  let microfono, limite, avviso, testo, concorde, interrotta = false;
  dettaturaInCorso = true;
  pulsante.disabled = true;
  try {
    microfono = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const registratore = creaRegistratore(microfono);
    registratoreLocale = registratore;
    ++turnoVoce;
    fermaVoce();
    clearInterval(sottoTimer);
    talking = false;
    const frammenti = [];
    const registrazione = new Promise((risolvi, rifiuta) => {
      registratore.ondataavailable = evento => {
        if (evento.data.size) frammenti.push(evento.data);
      };
      registratore.onstop = () => risolvi(new Blob(frammenti, {
        type: registratore.mimeType || frammenti[0]?.type || '',
      }));
      registratore.onerror = () => rifiuta(new Error('La registrazione si è interrotta. Riprova.'));
    });
    registratore.start();
    ascolto = true;
    segnala('ascolto');
    pulsante.textContent = 'Fine ascolto';
    pulsante.disabled = false;
    $('reply').textContent = 'Ti ascolto. Premi Fine ascolto quando hai finito.';
    avviso = setTimeout(() => {
      $('reply').textContent = 'Restano 10 secondi. Premi Fine ascolto per inviare la frase completa.';
    }, 45000);
    limite = setTimeout(() => {
      if (registratore.state === 'recording') {
        interrotta = true;
        registratore.stop();
      }
    }, 55000);

    const audio = await registrazione;
    clearTimeout(avviso);
    clearTimeout(limite);
    if (interrotta) throw new Error('Raggiunto il limite di 55 secondi. Nessun comando eseguito. Dividi la richiesta in due parti.');
    microfono.getTracks().forEach(traccia => traccia.stop());
    microfono = null;
    ascolto = false;
    segnala('fine_ascolto');
    pulsante.disabled = true;
    $('reply').textContent = 'Trascrivo sul Mac…';
    if (!audio.size) throw new Error('La registrazione è vuota. Riprova.');
    const risposta = await fetch('/trascrivi', { method: 'POST', headers:{'X-Jarvis-Lingua':$('lingua-voce')?.dataset.lingua||'it'}, body: audio });
    const dati = await risposta.json();
    if (risposta.ok && dati.ignorato) {
      $('reply').textContent = dati.incerto ? dati.avviso : precedente;
      if (dati.incerto) messaggio('jarvis', dati.avviso);
      return;
    }
    if (!risposta.ok || !dati.testo) throw new Error(dati.errore || 'La trascrizione non è riuscita.');
    testo = dati.testo;
    concorde = dati.concorde;
  } catch (errore) {
    if (errore.name === 'NotAllowedError') {
      $('reply').textContent = 'Consenti l’accesso al microfono per questa pagina, poi riprova.';
    } else if (['NotFoundError', 'NotReadableError'].includes(errore.name)) {
      $('reply').textContent = 'Il microfono non è disponibile. Controlla l’ingresso audio del Mac.';
    } else {
      $('reply').textContent = errore.message || 'La dettatura si è interrotta. Riprova.';
    }
  } finally {
    clearTimeout(limite);
    clearTimeout(avviso);
    microfono?.getTracks().forEach(traccia => traccia.stop());
    if (ascolto) segnala('fine_ascolto');
    ascolto = false;
    registratoreLocale = null;
    dettaturaInCorso = false;
    pulsante.disabled = false;
    pulsante.textContent = 'Parla';
  }
  if (testo) {
    inviaDettatura(testo, concorde);
  }
}
