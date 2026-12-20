'use strict';
const el = id => document.getElementById(id);
const moduli = {mail:el('mail'),fattura:el('fattura')};
let tipo='mail', pronto=false, disponibile=false, attesa=false, prova=null, bloccata=false;
const accesso=location.hash.slice(1);
history.replaceState(null,'',location.pathname);
function esito(testo='',errore=false){
  el('esito').textContent=testo;
  el('esito').classList.toggle('errore',errore);
}
async function richiesta(azione,dati={}){
  const r=await fetch('/invii',{method:'POST',cache:'no-store',redirect:'error',
    headers:{'Content-Type':'application/json','X-Jarvis-Invii':'1'},
    body:JSON.stringify({...dati,azione})});
  const risultato=await r.json();
  if(!r.ok)throw new Error(risultato.errore||'Richiesta non riuscita.');
  return risultato;
}
function aggiorna(){
  for(const [k,form] of Object.entries(moduli)){
    form.hidden=tipo!==k||!!prova;
    form.querySelector('button').disabled=attesa||!pronto||(k==='mail'&&!disponibile);
  }
  for(const [nome,val] of [['posta','mail'],['documento','fattura']]){
    el(nome).setAttribute('aria-pressed',String(tipo===val));
    el(nome).disabled=attesa||!!prova||!pronto;
  }
  el('guidaMail').hidden=tipo!=='mail';
  el('guidaFattura').hidden=tipo!=='fattura';
  el('anteprima').hidden=!prova;
  el('modifica').disabled=attesa||!prova;
  el('conferma').disabled=attesa||!prova||bloccata;
}
function cambia(k){if(!attesa&&!prova){tipo=k;esito();aggiorna()}}
function compila(form,dati){
  for(const [k,v] of Object.entries(dati)){
    const c=form.elements.namedItem(k);
    if(!c)continue;
    c.value=v;
    if(dati.bozza||k==='iva')c.readOnly=true;
  }
}
function riga(nome,valore){
  const dt=document.createElement('dt'), dd=document.createElement('dd');
  dt.textContent=nome;dd.textContent=valore;
  el('riepilogo').append(dt,dd);
}
function mostra(p){
  el('riepilogo').replaceChildren();
  if(tipo==='mail')riga('Mittente aziendale',p.dati.da);
  if(tipo==='fattura'){
    riga('Totale documento',p.totale.replace('.',',')+' €');
    riga('Verifica formale','Schema XML '+p.schema+' · TD01 · FPR12');
  }
  for(const c of moduli[tipo].elements){
    if(!c.name||c.type==='hidden'||!p.dati[c.name])continue;
    const valore=c.tagName==='SELECT'?c.selectedOptions[0].textContent:p.dati[c.name];
    riga(c.labels[0].firstChild.textContent,valore);
  }
  bloccata=!!p.bloccata;
  el('domanda').textContent=p.domanda;
  el('conferma').textContent=tipo==='mail'?'Apri conferma sul Mac':'Confermo, scarica XML';
  prova=p.id;
}
for(const [k,form] of Object.entries(moduli)){
  form.addEventListener('submit',async e=>{
    e.preventDefault();
    if(attesa||prova||k!==tipo||!pronto)return;
    attesa=true;esito('Verifica in corso…');aggiorna();
    try{
      const dati=Object.fromEntries(new FormData(form));
      for(const chiave of ['codice','provincia','provinciaCliente']){
        if(dati[chiave])dati[chiave]=dati[chiave].toUpperCase();
      }
      const p=await richiesta(tipo,dati);
      mostra(p);esito(bloccata?'Azione sospesa. Per rileggere le regole, modifica e riapri l’anteprima.':'Anteprima valida per cinque minuti.');
    }catch(err){esito(err.message,true)}
    finally{attesa=false;aggiorna();if(prova)el('titolo').focus()}
  });
}
el('modifica').onclick=async()=>{
  if(attesa||!prova)return;
  attesa=true;aggiorna();
  try{await richiesta('annulla',{id:prova});prova=null;esito()}
  catch(_){esito('Annullamento non verificato. Non procedere con questa anteprima.',true);prova=null}
  finally{attesa=false;aggiorna()}
};
el('conferma').onclick=async e=>{
  if(!e.isTrusted||attesa||!prova||bloccata)return;
  attesa=true;aggiorna();
  const mail=tipo==='mail';
  esito(mail?'Verifica la finestra del Mac. Puoi annullare senza inviare.':'Verifico di nuovo il documento…');
  try{
    const r=await richiesta(mail?'conferma_mail':'esporta',{id:prova});
    if(!mail){
      const a=document.createElement('a');
      a.href=URL.createObjectURL(new Blob([r.xml],{type:'application/xml;charset=utf-8'}));
      a.download=r.nome;
      document.body.append(a);a.click();a.remove();
      setTimeout(()=>URL.revokeObjectURL(a.href),60000);
    }
    if(mail&&r.stato==='accettata')moduli.mail.reset();
    esito(r.messaggio,mail&&['incerto','bloccata'].includes(r.stato));
  }catch(err){
    esito(mail?'Verifica la posta inviata e in uscita prima di riprovare. '+err.message:err.message,true);
  }finally{prova=null;attesa=false;aggiorna();el('esito').scrollIntoView({block:'center'})}
};
el('posta').onclick=()=>cambia('mail');
el('documento').onclick=()=>cambia('fattura');
async function avvia(){
  if(accesso==='fattura')tipo='fattura';
  aggiorna();
  try{
    const stato=await richiesta('stato');
    disponibile=stato.disponibile;
    el('da').textContent=disponibile?'Da '+stato.da:'Casella aziendale non disponibile in Mail. Invio bloccato.';
    compila(moduli.fattura,stato.titolare);
    if(!stato.titolare.iva)el('fonte').textContent='Partita IVA emittente assente o ambigua nel Second Brain. Esportazione bloccata.';
    pronto=true;
    if(/^[a-zA-Z0-9_-]{43}$/.test(accesso)){
      const p=await richiesta('apri',{id:accesso});
      tipo=p.tipo;
      compila(moduli[tipo],p.dati);
    }
  }catch(err){esito(err.message,true)}
  finally{aggiorna()}
}
avvia();
