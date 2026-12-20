"use strict";
const $=id=>document.getElementById(id);
const numero=x=>x==null?"—":x.toLocaleString("it-IT",{maximumFractionDigits:2});
const euro=x=>x==null?"—":x.toLocaleString("it-IT",{style:"currency",currency:"EUR"});
const data=x=>x?x.slice(0,10).split("-").reverse().join("/")+x.slice(10):"";
let q, aperta, occupato=false, modificato=false;

function el(tag,txt="",classe=""){
  const n=document.createElement(tag);
  n.textContent=txt;
  n.className=classe;
  return n;
}
function bottone(testo,fn,classe="nome"){
  const b=el("button",testo,classe);
  b.type="button";
  b.onclick=fn;
  return b;
}
function scheda(c,titolo=c.nome){return bottone(titolo,()=>apri(c));}
function riga(id,...celle){
  const tr=el("tr");
  for(const item of celle){
    const td=el("td");
    td.append(item);
    tr.append(td);
  }
  $(id).append(tr);
  return tr;
}
function lista(id,...parti){
  const n=el("div","","voce");
  n.append(...parti);
  $(id).append(n);
}
function selezione(input,lista,v){
  input.replaceChildren();
  for(const [val,txt] of Array.isArray(lista)?lista.map(x=>[x,x]):Object.entries(lista))input.add(new Option(txt,val));
  input.value=v??"";
}
function vuoto(id,n,testo){
  if(!$(id).childElementCount)riga(id,testo).firstChild.colSpan=n;
}
function relazioni(){
  if(!q)return;
  $("righe").replaceChildren();
  const cerca=$("cerca").value.trim().toLowerCase(), fase=$("fase").value;
  for(const c of q.contatti){
    if(fase&&c.fase!==fase)continue;
    if(![c.nome,c.dominio,...c.email].join(" ").toLowerCase().includes(cerca))continue;
    const s=c.scambi[0], a=c.avvisi[0];
    const nome=el("div");
    nome.append(scheda(c),el("small",c.dominio||c.email[0]||"Recapito da verificare"));
    const ultimo=el("div",s?data(s.quando):c.messaggi==null?"Non verificato":"Nessuno associato");
    if(s)ultimo.append(el("small",s.tipo+" per "+s.criterio+" · "+c.messaggi+" in totale"),el("small",s.casella));
    const az=el("div",a?a.testo:c.azione||"—",a?.oggi?"attenzione":"");
    az.append(el("small",data(a?.data||c.data)));
    riga("righe",nome,c.fase,ultimo,az);
  }
  vuoto("righe",4,"Nessuna scheda corrispondente.");
}
function storico(c){
  return (c.storico||[]).map(x=>euro(x.importo)+" · "+[x.progetto,x.fonte].filter(Boolean).join(" · ")).join(" / ");
}
function disegna(){
  const g=q.posta, car=q.carico;
  const fonti=Object.entries(g.caselle);
  $("stato").textContent="Obsidian · "+q.vault+"   /   Mail sul Mac";
  for(const [email,fonte] of fonti){
    const esito=fonte.stato==="ok"?numero(fonte.associati)+" associazioni · ultima email "+(data(fonte.ultimo)||"non rilevata"):fonte.stato;
    $("stato").append(el("small",email+" · "+esito));
  }
  const avvisi=[];
  if(q.problemi)avvisi.push(q.problemi+" fonti da controllare.");
  if(g.stato!=="ok")avvisi.push("Storico di posta incompleto. Verifichi le caselle sopra.");
  if(q.vault!=="sincronizzato")avvisi.push("Controlli il registro in Obsidian.");
  if(q.salvato)avvisi.unshift("Salvato sul Mac.");
  $("avviso").textContent=avvisi.join(" ");
  const azioni=q.contatti.flatMap(c=>c.avvisi.map(a=>({a,c}))).sort((x,y)=>x.a.data.localeCompare(y.a.data));
  const jobs=q.contatti.flatMap(c=>c.lavori.map(j=>({j,c})));
  for(const id of ["numeri","priorita","richieste","progetti","rischi","statistiche","storici","proposte"])$(id).replaceChildren();
  for(const [titolo,val] of [["Schede",q.contatti.length],["Email associate",g.associati],["Verifiche entro oggi",azioni.filter(x=>x.a.oggi).length],["Commesse in corso",jobs.filter(x=>x.j.stato==="in corso").length]]){
    const card=el("div");
    card.append(el("small",titolo),el("strong",numero(val)));
    if(titolo==="Email associate"&&g.diretti!=null)card.append(el("small",g.diretti+" per indirizzo · "+(g.associati-g.diretti)+" per dominio"));
    $("numeri").append(card);
  }
  selezione($("fase"),{"":"Tutte le fasi",...Object.fromEntries(q.fasi.map(x=>[x,x]))},$("fase").value);
  relazioni();
  if(g.richieste.length)$("richieste").append(el("h3","Possibili richieste non associate · ultime email non lette"));
  for(const r of g.richieste)lista("richieste",bottone(r.email,()=>apri({email:[r.email],canale:"email"})),data(r.quando)+" · "+r.casella);
  for(const {a,c} of azioni)lista("priorita",el("span",data(a.data)+"  ·  ",a.oggi?"attenzione":""),scheda(c),a.testo);
  if(!azioni.length)$("priorita").textContent="Nessuna verifica in scadenza registrata.";
  $("capacita").textContent="Entro il "+data(car.fino)+" · "+numero(car.ore)+" ore residue note. "+
    (car.eventi==null?"Calendario non verificato.":car.eventi+" impegni in calendario. "+
    (car.disponibili==null?"Scelga un orario per confrontare il carico.":numero(car.disponibili)+" ore disponibili."))+
    (car.incompleti?" Commesse con dati incompleti sul carico · "+car.incompleti:"");
  for(const r of car.rischi)lista("rischi",el("strong",r,"attenzione"));
  for(const {j,c} of jobs){
    const stato=el("div",j.stato);
    stato.append(el("small",data(j.fine)));
    const ore=el("div",numero(j.ore)+" / "+numero(j.previste));
    if(j.restano!=null)ore.append(el("small",numero(j.restano)+" residue"));
    const margine=el("div",euro(j.margine));
    if(j.percentuale!=null)margine.append(el("small",numero(j.percentuale)+"% · "+j.tipo));
    const note=el("div",j.allarmi.join(" · "),"attenzione");
    if(j.mancanti.length)note.append(el("small","Da inserire · "+j.mancanti.join(", ")));
    riga("progetti",scheda(c,c.nome+" · "+j.nome),stato,ore,margine,euro(j.resa),note);
  }
  vuoto("progetti",6,"Nessuna commessa registrata. Apra una scheda in Relazioni e scelga Aggiungi commessa.");
  const riferimenti=q.contatti.filter(c=>c.storico?.length);
  if(riferimenti.length)$("storici").append(el("h3","Importi storici da Obsidian · da verificare per commessa"));
  for(const c of riferimenti)lista("storici",scheda(c),storico(c));
  for(const [canale,k] of Object.entries(q.kpi)){
    riga("statistiche",canale,k.schede,k.contatto,k["risposta utile"],k.appuntamento,k["preventivo inviato"],k["preventivo accettato"],numero(k.ore)+(k.senza_ore?" · "+k.senza_ore+" da completare":""));
    if(k.proposta){
      const collegati=q.contatti.filter(c=>!["esclusa","persa","conclusa"].includes(c.fase)&&c.attivita.some(a=>a.canale===canale));
      lista("proposte",el("strong",canale+" · "),k.proposta+". ",
        ...collegati.map(c=>bottone("Proponi azione per "+c.nome,()=>apri(c,k.proposta),"")));
    }
  }
  const f=$("impostazioni").elements;
  selezione(f.orario,q.orari,q.opzioni.orario);
  f.soglia.value=q.opzioni.soglia??"";
}
function campo(box,nome,label,v,tipo="text",opzioni={}){
  const l=el("label",label);
  const i=el(typeof tipo==="string"?"input":"select");
  if(i.tagName==="SELECT")selezione(i,tipo,v);
  else{
    i.type=tipo;
    if(tipo==="number")Object.assign(i,{step:".01",min:0});
    i.value=v??"";
  }
  i.name=nome;
  Object.assign(i,opzioni);
  l.append(i);
  box.append(l);
  return i;
}
function lavoro(j={}){
  const box=el("fieldset");
  box.append(el("legend",j.nome||"Nuova commessa"));
  campo(box,"nome","Commessa",j.nome,"text",{required:true,maxLength:85});
  campo(box,"stato","Stato",j.stato||"stima",["stima","in corso","conclusa"]);
  campo(box,"fine","Consegna",j.fine,"date");
  for(const [k,t] of Object.entries({compenso:"Compenso €",costi:"Costi diretti €",previste:"Ore previste",ore:"Ore svolte",residue:"Ore ancora necessarie"}))campo(box,k,t,j[k],"number");
  box.append(bottone("Rimuovi",()=>{
    if(!j.nome||confirm("Rimuovere questa commessa al prossimo salvataggio?")){box.remove();modificato=true;}
  },""));
  $("incarichi").append(box);
}
function apri(c={},proposta=""){
  aperta=c;
  for(const id of ["campi","eventoCampi","scambi","incarichi","errore"])$(id).replaceChildren();
  $("titolo").textContent=c.nome||"Nuova scheda";
  $("fonte").textContent=c.nota?"Obsidian · "+c.nota+" · "+c.stato_fonte:"Scheda locale";
  const f=$("campi");
  if(!c.id)campo(f,"nome","Nome",c.nome,"text",{required:true,maxLength:100});
  campo(f,"fase","Fase",c.fase||q.fasi[0],q.fasi);
  campo(f,"canale","Canale di acquisizione",c.canale,{"":"Da indicare",...Object.fromEntries(q.canali.map(x=>[x,x]))});
  campo(f,"email","Email, anche più indirizzi separati da virgola",c.email?.join(", "));
  campo(f,"dominio","Dominio aziendale",c.dominio);
  campo(f,"azione","Prossima azione",[c.azione,proposta].filter(Boolean).join(" · "),"text",{maxLength:160});
  campo(f,"data","Scadenza dell’azione",c.data,"date");
  if(c.messaggi!=null)lista("scambi",c.diretti+" per indirizzo · "+(c.messaggi-c.diretti)+" per dominio. Ultime 12 email al massimo.");
  for(const p of c.preventivi||[])lista("scambi",p.nota+" · "+(data(p.scadenza)||"Scadenza da verificare")+(p.calcolata?" (calcolata)":""));
  for(const a of c.attivita||[])lista("scambi",[data(a.data),a.canale,a.esito,a.nota,a.ore!=null?numero(a.ore)+" h":""].filter(Boolean).join(" · "));
  for(const s of c.scambi||[])lista("scambi",data(s.quando)+" · Email "+s.tipo+" · "+s.casella+" · corrispondenza per "+s.criterio);
  if(!$("scambi").childElementCount)$("scambi").textContent="Nessuna attività associata.";
  if(c.origine?.fase==="persa"){
    $("fonte").append(el("small","Trattativa chiusa in Obsidian. Per riaprirla aggiorni prima la nota."));
    for(const k of ["fase","azione","data"])f.querySelector('[name="'+k+'"]').disabled=true;
  }
  const e=$("eventoCampi");
  $("evento").open=false;
  campo(e,"nota","Nota per registrare l’attività","","text",{maxLength:200});
  campo(e,"data","Data",q.giorno,"date",{max:q.giorno});
  campo(e,"canale","Canale",c.canale||"email",q.canali);
  campo(e,"esito","Esito","contatto",q.esiti);
  campo(e,"ore","Ore commerciali impiegate","","number",{max:24});
  $("riferimenti").textContent=storico(c);
  (c.lavori||[]).forEach(lavoro);
  modificato=Boolean(proposta);
  $("scheda").showModal();
  $("scheda").scrollTop=0;
}
const valori=box=>Object.fromEntries(Array.from(box.querySelectorAll("[name]"),x=>[x.name,x.value]));
async function carica(percorso,modifica){
  if(occupato)return;
  occupato=true;
  const dialogo=$("scheda").open;
  const avviso=dialogo?$("errore"):$("avviso");
  avviso.textContent=modifica?"Salvataggio…":"Aggiornamento…";
  for(const b of document.querySelectorAll("button"))b.disabled=true;
  try{
    const r=await fetch("/crm/"+percorso,modifica?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(modifica)}:{cache:"no-store"});
    const risultato=await r.json();
    if(!r.ok)throw Error(risultato.errore||"Operazione non riuscita.");
    q=risultato;
    disegna();
    modificato=false;
    if(dialogo)$("scheda").close();
  }catch(err){
    avviso.textContent=err.message+" Verifichi i dati prima di riprovare.";
  }finally{
    occupato=false;
    for(const b of document.querySelectorAll("button"))b.disabled=!q&&b!==$("aggiorna");
  }
}
$("modifica").oninput=()=>{modificato=true;};
$("modifica").onsubmit=e=>{
  e.preventDefault();
  const d={id:aperta.id||"",rev:aperta.rev||0,origine:aperta.origine,...valori($("campi")),lavori:Array.from($("incarichi").children,valori)};
  const evento=valori($("eventoCampi"));
  if(evento.nota.trim())d.evento=evento;
  else if(evento.ore||evento.esito!=="contatto"){
    $("evento").open=true;
    $("errore").textContent="Inserisca una nota per l’attività.";
    return;
  }
  if(["esclusa","persa","conclusa"].includes(d.fase)&&(d.azione||d.data)&&!confirm("Chiudere la scheda e togliere la prossima azione?"))return;
  carica("salva",d);
};
$("impostazioni").onsubmit=e=>{
  e.preventDefault();
  carica("salva",{id:"opzioni",rev:q.opzioni.rev,...valori($("impostazioni"))});
};
$("cerca").oninput=$("fase").onchange=relazioni;
$("aggiorna").onclick=()=>carica("aggiorna");
$("nuovo").onclick=()=>apri();
$("aggiungi").onclick=()=>{lavoro();modificato=true;$("incarichi").lastChild.querySelector("input").focus();};
$("chiudi").onclick=$("annulla").onclick=()=>{
  if(!occupato&&(!modificato||confirm("Abbandonare le modifiche?"))){modificato=false;$("scheda").close();}
};
$("scheda").oncancel=e=>{e.preventDefault();$("chiudi").click();};
window.addEventListener("beforeunload",e=>{if(modificato){e.preventDefault();e.returnValue="";}});
for(const b of document.querySelectorAll("nav button"))b.onclick=()=>{
  for(const t of document.querySelectorAll("nav button"))t.setAttribute("aria-pressed",String(t===b));
  for(const s of document.querySelectorAll("main section"))s.hidden=s.id!==b.dataset.pagina;
};
carica("dati");
