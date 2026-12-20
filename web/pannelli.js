/* Finestre del pannello, connessione al Mac e cronologia tecnica della sessione. */
const InterfacciaJarvis = (() => {
  const pannelli = Array.from(document.querySelectorAll('.finestra'));
  const comandi = new Map(Array.from(document.querySelectorAll('[data-apri]'), b => [b.dataset.apri, b]));
  const spazioAmpio = matchMedia('(min-width:1060px) and (min-height:640px)');
  const spazioStretto = matchMedia('(max-width:720px)');
  const consoleVoce = document.querySelector('.console');
  const testata = document.querySelector('.testata');
  const log = document.getElementById('log');
  const rete = document.getElementById('stato-rete');
  const lista = document.getElementById('servizi');
  const ora = new Intl.DateTimeFormat('it-IT', {hour:'2-digit', minute:'2-digit'});
  const eventi = {
    ascolto:'Microfono in ascolto',
    fine_ascolto:'Registrazione terminata',
    riproduzione_finita:'Risposta vocale riprodotta',
    riproduzione_interrotta:'Riproduzione interrotta',
    sintesi_fallita:'Voce non disponibile',
    decodifica_fallita:'Audio illeggibile',
    audio_bloccato:'Audio bloccato dal navigatore',
    ricerca:'Ricerca in corso',
  };
  let ultimoEvento = '';
  let ultimoIstante = 0;
  let ultimoPannello = null;

  function evento(nome) {
    const testo = eventi[nome] || (nome.startsWith('rete_') ? nome.slice(5) : '');
    if (!testo) return;
    if (ultimoEvento === testo && Date.now() - ultimoIstante < 1200) return;
    ultimoEvento = testo;
    ultimoIstante = Date.now();
    const riga = document.createElement('li');
    const tempo = document.createElement('time');
    tempo.dateTime = new Date().toISOString();
    tempo.textContent = ora.format(ultimoIstante);
    riga.append(tempo, testo);
    log.querySelector('.nessun-dato')?.remove();
    log.prepend(riga);
    if (log.children.length > 10) log.lastElementChild.remove();
  }

  function aggiornaRete(stato, testo) {
    if (rete.dataset.stato !== stato) evento('rete_' + testo);
    rete.dataset.stato = stato;
    rete.lastElementChild.textContent = testo;
  }

  function servizi(dati) {
    if (!Array.isArray(dati.servizi)) throw new Error('Dati di stato mancanti');
    aggiornaRete('connesso', 'Mac raggiungibile');
    const righe = dati.servizi.map(servizio => {
      const riga = document.createElement('div');
      riga.className = 'row';
      const punto = document.createElement('i');
      punto.className = servizio.ok ? 'dot' : 'dot off';
      punto.setAttribute('aria-hidden', 'true');
      const nome = document.createElement('span');
      nome.textContent = servizio.nome;
      const stato = document.createElement('span');
      stato.className = 's';
      stato.textContent = servizio.nota || (servizio.ok ? 'attivo' : 'non attivo');
      riga.append(punto, nome, stato);
      return riga;
    });
    lista.replaceChildren(...righe);
    document.getElementById('motore').textContent = dati.motore || '—';
    document.getElementById('profilo-voce').textContent = dati.voce || '—';
    document.getElementById('voce-compatta').textContent = dati.voce || '—';
  }

  function disconnesso() {
    aggiornaRete('disconnesso', 'Mac non raggiungibile');
    const errore = document.createElement('p');
    errore.className = 'nessun-dato';
    errore.textContent = 'Stato dei servizi non disponibile.';
    lista.replaceChildren(errore);
    for (const id of ['motore','profilo-voce','voce-compatta']) document.getElementById(id).textContent = '—';
  }

  function primoPiano(pannello) {
    ultimoPannello = pannello;
    for (const altro of pannelli) altro.style.zIndex = altro === pannello ? '3' : '';
  }

  function riduci(pannello, chiuso) {
    const tasto = pannello.querySelector('[data-riduci]');
    const nome = pannello.querySelector('h2').textContent.toLowerCase();
    pannello.dataset.ridotta = String(chiuso);
    pannello.querySelector('.finestra-corpo').hidden = chiuso;
    tasto.setAttribute('aria-expanded', String(!chiuso));
    tasto.setAttribute('aria-label', (chiuso ? 'Espandi ' : 'Riduci ') + nome);
    tasto.firstElementChild.textContent = chiuso ? '+' : '−';
    comandi.get(pannello.id).setAttribute('aria-expanded', String(!chiuso && !pannello.hidden));
  }

  function mostra(pannello, mostra, focus = false) {
    if (mostra && spazioStretto.matches) {
      for (const altro of pannelli) if (altro !== pannello && !altro.hidden) mostraPannello(altro, false);
    }
    mostraPannello(pannello, mostra);
    if (mostra) {
      primoPiano(pannello);
      vincola(pannello);
    }
    if (focus) {
      const tasto = mostra ? pannello.querySelector('[data-chiudi]') : comandi.get(pannello.id);
      tasto.focus({preventScroll:true});
    }
  }

  function mostraPannello(pannello, visibile) {
    pannello.hidden = !visibile;
    riduci(pannello, false);
  }

  function guardaPosizione(pannello, x, y) {
    const base = Math.ceil(testata.getBoundingClientRect().bottom + 7);
    const fine = Math.floor(consoleVoce.getBoundingClientRect().top - 8);
    const margine = 8;
    const maxX = Math.max(margine, innerWidth - pannello.offsetWidth - margine);
    const maxY = Math.max(base, fine - pannello.offsetHeight);
    pannello.style.left = Math.max(margine, Math.min(maxX, x)) + 'px';
    pannello.style.right = 'auto';
    pannello.style.top = Math.max(base, Math.min(maxY, y)) + 'px';
  }

  function vincola(pannello) {
    if (pannello.hidden) return;
    if (spazioStretto.matches) {
      pannello.style.removeProperty('left');
      pannello.style.removeProperty('right');
      pannello.style.removeProperty('top');
    } else if (pannello.style.left) {
      const rett = pannello.getBoundingClientRect();
      guardaPosizione(pannello, rett.left, rett.top);
    }
  }

  for (const pannello of pannelli) {
    const maniglia = pannello.querySelector('[data-maniglia]');
    const tasto = comandi.get(pannello.id);
    let gesto = null;
    tasto.addEventListener('click', () => {
      if (!pannello.hidden && pannello.dataset.ridotta === 'true') {
        riduci(pannello, false);
        primoPiano(pannello);
        vincola(pannello);
      } else {
        mostra(pannello, pannello.hidden);
      }
    });
    pannello.querySelector('[data-riduci]').addEventListener('click', () => {
      riduci(pannello, pannello.dataset.ridotta !== 'true');
      primoPiano(pannello);
      vincola(pannello);
    });
    pannello.querySelector('[data-chiudi]').addEventListener('click', () => mostra(pannello, false, true));
    pannello.addEventListener('pointerdown', () => primoPiano(pannello));
    maniglia.addEventListener('pointerdown', e => {
      if (!e.isPrimary || e.button !== 0 || e.target.closest('button')) return;
      const rett = pannello.getBoundingClientRect();
      gesto = {id:e.pointerId, x:rett.left-e.clientX, y:rett.top-e.clientY};
      maniglia.setPointerCapture(e.pointerId);
    });
    maniglia.addEventListener('pointermove', e => {
      if (gesto?.id === e.pointerId) guardaPosizione(pannello, e.clientX + gesto.x, e.clientY + gesto.y);
    });
    maniglia.addEventListener('lostpointercapture', () => { gesto = null; });
    if (spazioAmpio.matches && !pannello.hasAttribute('data-contesto')) mostra(pannello, true);
  }

  addEventListener('resize', () => {
    if (spazioStretto.matches && ultimoPannello && !ultimoPannello.hidden) {
      for (const pannello of pannelli) if (pannello !== ultimoPannello && !pannello.hidden) mostraPannello(pannello, false);
    }
    for (const pannello of pannelli) vincola(pannello);
  }, {passive:true});
  addEventListener('keydown', e => {
    if (e.key !== 'Escape' || document.getElementById('nota').style.display === 'block') return;
    const pannello = [ultimoPannello, ...pannelli].find(x => x && !x.hidden);
    if (pannello) mostra(pannello, false, true);
  });
  function risultato(tipo, dati, testo) {
    const pannello = document.getElementById('risultato');
    const corpo = document.getElementById('corpo-risultato');
    const titolo = {meteo: 'Meteo', file: 'Anteprima file', ricerca: 'Ricerca', integrazione: 'Collegamento',
                    capacita: 'Strumenti', diagnostica: dati?.titolo?.startsWith('Resoconto') ? 'Resoconto' : 'Diagnostica', lettura: 'Lettura sul Mac', strategia: 'Strategia Instagram'}[tipo];
    if (!titolo) return;

    pannello.querySelector('h2').textContent = titolo;
    comandi.get(pannello.id).textContent = titolo;
    comandi.get(pannello.id).hidden = false;
    corpo.replaceChildren();

    function aggiungi(tag, valore, classe) {
      const nodo = document.createElement(tag);
      nodo.textContent = valore;
      if (classe) nodo.className = classe;
      corpo.append(nodo);
      return nodo;
    }

    function fonte(url) {
      let collegamento;
      try { collegamento = new URL(url); } catch (_) { return; }
      if (collegamento.protocol !== 'https:' || collegamento.username || collegamento.password) return;
      const nodo = document.createElement('a');
      nodo.href = collegamento.href;
      nodo.target = '_blank';
      nodo.rel = 'noopener noreferrer';
      nodo.textContent = 'Fonte · ' + collegamento.hostname;
      corpo.append(nodo);
    }

    if (tipo === 'ricerca' && dati?.testo) {
      aggiungi('h3', dati.titolo);
      aggiungi('pre', dati.testo);
      for (const url of new Set(dati.fonti || [])) fonte(url);
    } else if (tipo === 'meteo' && dati) {
      aggiungi('h3', [dati.citta, dati.zona].filter(Boolean).join(' · '));
      aggiungi('p', dati.temperatura === null ? `${dati.minima}° / ${dati.massima}°` : `${dati.temperatura} °C`, 'risultato-gradi');
      aggiungi('p', dati.giorno.split('-').reverse().join('/'));
      if (dati.condizioni) aggiungi('p', dati.condizioni);
      if (dati.consiglio) aggiungi('p', dati.consiglio);
      aggiungi('p', `Min ${dati.minima} °C · Max ${dati.massima} °C`);
      if (!dati.discordanti && dati.pioggia != null) aggiungi('p', `Probabilità di precipitazioni ${dati.pioggia}%`);
      if (dati.umidita != null) aggiungi('p', `Umidità ${dati.umidita}% · Vento ${dati.vento} km/h`);
      if (dati.consultato) aggiungi('p', 'Consultato alle ' + dati.consultato.slice(11, 16) + ' locali');
      fonte(dati.fonte);
    } else if (tipo === 'capacita' && dati) {
      aggiungi('h3', dati.titolo);
      for (const voce of dati.strumenti) {
        aggiungi('h3', voce.nome + ' · ' + voce.stato);
        aggiungi('p', voce.motivo || voce.descrizione);
        if (voce.conferma) aggiungi('p', voce.conferma);
        aggiungi('p', '«' + voce.esempi[0] + '»', 'percorso-risultato');
      }
    } else if (tipo === 'diagnostica' && dati) {
      aggiungi('h3', dati.titolo);
      for (const voce of dati.voci) aggiungi('p', voce.nome + ' · ' + voce.valore).style.whiteSpace='pre-line';
    } else if (tipo === 'file' && dati) {
      aggiungi('p', `${dati.area} / ${dati.file}`, 'percorso-risultato');
      if (dati.prima !== null) {
        aggiungi('h3', 'Versione attuale');
        aggiungi('pre', dati.prima);
      }
      aggiungi('h3', 'Contenuto da salvare');
      aggiungi('pre', dati.dopo);
      aggiungi('p', 'Può dire «confermo», «sì», «procedi pure» oppure «annulla».');
    } else if (tipo === 'integrazione' && dati) {
      aggiungi('h3', dati.titolo);
      aggiungi('p', dati.requisiti);
      aggiungi('p', dati.stato);
      fonte(dati.fonte);
    } else if (tipo === 'lettura' && dati?.titolo) {
      aggiungi('h3', dati.titolo);
      if (dati.invii === 'mail' || dati.invii === 'fattura') {
        const azione = aggiungi('button', dati.invii === 'mail' ? 'Controlla email' : 'Prepara XML per lo SdI');
        azione.type = 'button';
        const codice = /^[A-Za-z0-9_-]{43}$/.test(dati.apertura || '') ? dati.apertura : dati.invii;
        azione.addEventListener('click', () => window.open('/invii.html#' + codice, '_blank', 'noopener'));
      }
      if (dati.area && dati.percorso) aggiungi('p', `${dati.area} / ${dati.percorso}`, 'percorso-risultato');
      for (const [i, scelta] of (dati.opzioni || []).entries()) aggiungi('p', `${i+1}. ${scelta.nome} · ${scelta.area} / ${scelta.percorso}`);
      for (const [i, elemento] of (dati.elementi || []).entries()) aggiungi('p', `${i+1}. ${elemento.tipo} · ${elemento.nome}`);
      if (dati.omessi) aggiungi('p', `Altri ${dati.omessi} elementi.`);
      if (dati.testo !== undefined) aggiungi('pre', dati.testo);
      for (const url of dati.fonti_libri || []) {
        if (/^https:\/\/www\.amazon\.com\/dp\/[A-Z0-9]{10}$/.test(url)) fonte(url);
      }
      if (dati.evento_ics?.startsWith('BEGIN:VCALENDAR\r\n') && !/ATTENDEE|ORGANIZER|METHOD:|VALARM/i.test(dati.evento_ics)) {
        const bozza = aggiungi('a', 'Scarica la bozza per Calendario');
        bozza.href = 'data:text/calendar;charset=utf-8,' + encodeURIComponent(dati.evento_ics);
        bozza.download = 'Appuntamento.ics';
      }
      if (dati.indizi?.length) aggiungi('p', 'Corrispondenze · ' + dati.indizi.join(' · '), 'percorso-risultato');
      if (dati.estratto) aggiungi('p', 'Prima parte del documento.');
    } else if (tipo === 'strategia' && dati) {
      aggiungi('h3', `${dati.brief.settore} · ${dati.brief.territorio}`);
      aggiungi('p', `Obiettivo · ${dati.brief.obiettivo}`);
      if (dati.fonti.length) {
        aggiungi('h3', 'Siti pubblici consultati');
        for (const sito of dati.fonti) {
          aggiungi('p', sito.nome, 'percorso-risultato');
          aggiungi('p', sito.evidenza);
          fonte(sito.fonte);
          if (sito.instagram) fonte(sito.instagram);
        }
      }
      if (dati.profili.length) {
        aggiungi('h3', 'Profili indicizzati da verificare');
        for (const profilo of dati.profili) {
          aggiungi('p', profilo.nome);
          fonte(profilo.url);
        }
      }
      if (dati.piano.length) {
        aggiungi('h3', 'Proposta editoriale');
        for (const sezione of dati.piano) {
          aggiungi('p', sezione.titolo, 'percorso-risultato');
          aggiungi('p', sezione.testo);
        }
      } else {
        aggiungi('p', testo);
      }
    } else {
      const citazioni = [...testo.matchAll(/\[FONTE:\s*(https:\/\/[^\s\]]+)\]/gi)];
      aggiungi('p', testo.replace(/\[FONTE:[^\]]+\]/gi, '').trim());
      for (const citazione of citazioni) fonte(citazione[1]);
    }
    for (const altro of pannelli) if (altro !== pannello && !altro.hidden) mostraPannello(altro, false);
    document.getElementById('nota').style.display = 'none';
    mostra(pannello, true);
  }
  function pulisciRisultato() {
    const pannello = document.getElementById('risultato');
    mostraPannello(pannello, false);
    document.getElementById('corpo-risultato').replaceChildren();
    comandi.get(pannello.id).hidden = true;
  }
  return {evento, servizi, disconnesso, risultato, pulisciRisultato};
})();
