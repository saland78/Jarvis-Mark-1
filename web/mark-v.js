(() => {
  let ascoltatore = null;
  const visione = $('mark-v-visione');
  const interruzione = $('mark-v-barge');

  async function inviaCampione(indirizzo, corpo) {
    const opzioni = {method:'POST', body:corpo};
    if (indirizzo !== '/mark-v/visione' && typeof AbortSignal !== 'undefined' && AbortSignal.timeout)
      opzioni.signal = AbortSignal.timeout(12000);
    const r = await fetch(indirizzo, opzioni);
    const dati = await r.json();
    if (!r.ok) throw new Error(dati.errore || 'Il servizio locale non risponde.');
    return dati;
  }

  async function mostraFinestra() {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      $('reply').textContent = 'Questo navigatore non offre la condivisione di una finestra.';
      return;
    }
    let flusso;
    visione.disabled = true;
    try {
      flusso = await navigator.mediaDevices.getDisplayMedia({video:{displaySurface:'window'}, audio:false});
      const video = document.createElement('video');
      video.muted = true;
      video.srcObject = flusso;
      await video.play();
      if (!(video.videoWidth && video.videoHeight)) throw new Error('La finestra non è visibile.');
      const canvas = document.createElement('canvas');
      const scala = Math.min(1, 1440 / Math.max(video.videoWidth, video.videoHeight));
      canvas.width = Math.max(1, Math.round(video.videoWidth * scala));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scala));
      canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
      flusso.getTracks().forEach(traccia => traccia.stop());
      video.srcObject = null;
      const immagine = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.87));
      if (!immagine) throw new Error('Non sono riuscito a leggere il fotogramma.');
      $('reply').textContent = 'Analizzo la finestra sul Mac…';
      const esito = await inviaCampione('/mark-v/visione', immagine);
      InterfacciaJarvis.risultato('lettura', {titolo:'Visione locale', testo:esito.testo}, esito.testo);
      messaggio('jarvis', esito.testo);
      $('reply').textContent = esito.testo;
    } catch (errore) {
      $('reply').textContent = errore.name === 'NotAllowedError'
        ? 'Selezione annullata o permesso di condivisione da concedere.'
        : (errore.message || 'La visione locale non è disponibile.');
    } finally {
      flusso?.getTracks().forEach(traccia => traccia.stop());
      visione.disabled = false;
    }
  }

  function riprendi(sessione) {
    if (!sessione.uscita) return;
    const uscita = sessione.uscita;
    sessione.uscita = null;
    uscita.resume().catch(() => {
      $('reply').textContent = 'Riproduzione sospesa. Tocca Parla per riprovare.';
    });
  }

  function arresta() {
    const sessione = ascoltatore;
    if (!sessione) return;
    ascoltatore = null;
    riprendi(sessione);
    sessione.microfono?.getTracks().forEach(traccia => traccia.stop());
    sessione.nodo?.disconnect();
    sessione.audio?.close().catch(() => {});
    if (sessione.registra || sessione.trascrive) dettaturaInCorso = false;
    interruzione.setAttribute('aria-pressed', 'false');
    interruzione.textContent = 'Interrompi a voce';
  }

  function cominciaComando(sessione) {
    sessione.registra = sessione.recente.slice();
    sessione.inizioVoce = sessione.ultimaVoce = performance.now();
    sessione.parziale = null;
    sessione.revisione = 0;
    dettaturaInCorso = true;
    // Il microfono usa un AudioContext separato. Sospendi solo la riproduzione
    // finché non sappiamo se il VAD ha sentito un comando o un'esitazione.
    sessione.turno = turnoVoce;
    sessione.precedente = $('reply').textContent;
    sessione.uscita = audioCtx();
    sessione.uscita.suspend().catch(() => {});
    segnala('ascolto');
  }

  function concludi(sessione, esito) {
    sessione.registra = null;
    sessione.recente = [];
    sessione.pacchetto = [];
    sessione.parziale = null;
    dettaturaInCorso = false;
    segnala('fine_ascolto');
    const attuale = sessione.turno === turnoVoce;
    if (!attuale || esito.ignorato || !esito.testo) {
      if (attuale && esito.incerto) {
        $('reply').textContent = esito.avviso;
        messaggio('jarvis', esito.avviso);
      } else if (attuale) $('reply').textContent = esito.errore || sessione.precedente;
      riprendi(sessione);
      return;
    }
    ++turnoVoce;
    window.afterSpeak = null;
    fermaVoce();
    clearInterval(sottoTimer);
    talking = false;
    riprendi(sessione);
    inviaDettatura(esito.testo);
  }

  async function valutaPausa(sessione) {
    if (sessione.trascrive || sessione.inAnalisi) return;
    const revisione = sessione.revisione;
    if (!sessione.parziale) {
      // La prima lettura è provvisoria. Il microfono continua ad accumulare
      // i frame e il rilevatore può invalidarla se Andrea riprende a parlare.
      sessione.trascrive = true;
      const audio = new Blob(sessione.registra, {type:'application/octet-stream'});
      try {
        const esito = await inviaCampione('/mark-v/trascrivi', audio);
        if (ascoltatore !== sessione || revisione !== sessione.revisione) return;
        sessione.parziale = esito;
      } catch (errore) {
        if (ascoltatore === sessione && revisione === sessione.revisione)
          concludi(sessione, {errore:errore.message});
        return;
      } finally {
        sessione.trascrive = false;
      }
    }
    if (sessione.inAnalisi) return;
    if (sessione.parziale.attendi && performance.now() - sessione.ultimaVoce < 3200) return;
    concludi(sessione, sessione.parziale);
  }

  async function analizzaPacchetto(sessione, pacchetto, turno) {
    sessione.inAnalisi = true;
    try {
      const audio = new Blob(pacchetto, {type:'application/octet-stream'});
      const dati = await inviaCampione('/mark-v/vad', audio);
      if (ascoltatore !== sessione || !dati.voce || turno !== turnoVoce) return;
      if (sessione.registra) {
        sessione.ultimaVoce = performance.now();
        sessione.revisione++;
        sessione.parziale = null;
      }
      else if (turno === turnoVoce && talking && !elaboro && !dettaturaInCorso) cominciaComando(sessione);
    } catch (_) {
      if (ascoltatore === sessione) {
        arresta();
        $('reply').textContent = 'Interruzione vocale sospesa. Il rilevatore locale non risponde.';
      }
    } finally {
      sessione.inAnalisi = false;
    }
  }

  function riceviFrame(sessione, frame) {
    if (ascoltatore !== sessione) return;
    if (!sessione.registra && (!talking || elaboro || dettaturaInCorso)) {
      sessione.recente = [];
      sessione.pacchetto = [];
      return;
    }
    sessione.recente.push(frame);
    if (sessione.recente.length > 30) sessione.recente.shift();
    if (sessione.registra) {
      sessione.registra.push(frame);
      const adesso = performance.now();
      const durata = adesso - sessione.inizioVoce;
      if (durata > 55000 || sessione.registra.length >= 2800) {
        arresta();
        segnala('fine_ascolto');
        $('reply').textContent = 'Limite di 55 secondi. Nessun comando eseguito. Ripeti in due parti.';
        return;
      }
      if (durata > 45000) $('reply').textContent = 'Restano meno di dieci secondi.';
      if (sessione.turno !== turnoVoce) return concludi(sessione, {ignorato:true});
      if (adesso - sessione.ultimaVoce >= 1050 && sessione.pacchetto.length < 5) {
        valutaPausa(sessione);
        if (!sessione.registra) return;
      }
    }
    sessione.pacchetto.push(frame);
    if (sessione.pacchetto.length > 6) sessione.pacchetto.shift();
    if (sessione.pacchetto.length === 6 && !sessione.inAnalisi) {
      const pacchetto = sessione.pacchetto;
      sessione.pacchetto = [];
      analizzaPacchetto(sessione, pacchetto, turnoVoce);
    }
  }

  async function commutaInterruzione() {
    if (ascoltatore) { arresta(); return; }
    if (dettaturaInCorso || elaboro) return;
    fermaSvegliaLocale();
    if (wakeOn) { wakeOn = false; mode = 'idle'; wakeRec?.stop(); setW(); }
    const sessione = {recente:[], pacchetto:[]};
    ascoltatore = sessione;
    try {
      sessione.audio = new AudioContext();
      const ripresa = sessione.audio.resume();
      ripresa.catch(() => {});
      sessione.microfono = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true, noiseSuppression:true}});
      if (ascoltatore !== sessione) {
        sessione.microfono.getTracks().forEach(traccia => traccia.stop());
        return;
      }
      await ripresa;
      await sessione.audio.audioWorklet.addModule('/mark-v-pcm.js');
      if (ascoltatore !== sessione) return;
      sessione.nodo = new AudioWorkletNode(sessione.audio, 'frame-mark-v');
      sessione.nodo.port.onmessage = evento => riceviFrame(sessione, evento.data);
      sessione.audio.createMediaStreamSource(sessione.microfono).connect(sessione.nodo);
      sessione.nodo.connect(sessione.audio.destination);
      interruzione.setAttribute('aria-pressed', 'true');
      interruzione.textContent = 'Disattiva interruzione vocale';
    } catch (_) {
      if (ascoltatore !== sessione) return;
      arresta();
      $('reply').textContent = 'Consenti il microfono in un navigatore compatibile.';
    }
  }

  configurazione.then(cfg => {
    if (!cfg.mark_v) return;
    document.documentElement.classList.add('mark-v');
    $('strumenti-mark-v').hidden = false;
    visione.onclick = mostraFinestra;
    interruzione.onclick = commutaInterruzione;
    window.arrestaInterruzioneVocale = arresta;
    document.addEventListener('visibilitychange', () => { if (document.hidden) arresta(); });
    window.addEventListener('pagehide', arresta);
  });
})();
