import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
import assert from 'node:assert/strict';

const html=readFileSync(new URL('../web/index.html',import.meta.url),'utf8');
const play=html.slice(html.indexOf('async function speakFile('),html.indexOf('// ===== Voce in streaming:'));
async function file(personale,testo,pezzi){
  const letture=[];
  const ctx=vm.createContext({CFG:{personale},turnoVoce:2,scaricaVoce:async s=>s,
    suona:async (url,t)=>{letture.push(t);return true},$:()=>({}),window:{},
    aggiornaStato(){},clearInterval(){},sottoTimer:0,testo,pezzi});
  await vm.runInContext(play+'\nspeakFile(testo,pezzi,2)',ctx);
  return letture;
}
test('in riserva il Mac legge la risposta dello stesso turno',async()=>{
  const t='Domani a Modena sono previsti 2 mm di pioggia.';
  assert.deepEqual(await file(true,t,['Risposta precedente.']),[t]);
});
test('il filtro riceve insieme il prezzo e la condizione',async()=>{
  const pezzi=['Il prezzo è 600 euro.', 'Non include il rinnovo.'];
  assert.deepEqual(await file(true,pezzi.join(' '),pezzi),[pezzi.join(' ')]);
  assert.deepEqual(await file(false,pezzi.join(' '),pezzi),pezzi);
});
test('se il turno è superato durante il caricamento non parte un secondo audio',async()=>{
  const letture=[];
  const ctx=vm.createContext({CFG:{personale:true},turnoVoce:2,scaricaVoce:async()=>{ctx.turnoVoce++;return 'url'},
    suona:async()=>letture.push('stale')});
  await vm.runInContext(play+'\nspeakFile("Prova.",[],2)',ctx);
  assert.deepEqual(letture,[]);
});
test('se cade lo streaming spegne i frammenti prima di avviare il file',async()=>{
  const fn=html.slice(html.indexOf('async function speak(text,pezzi)'),html.indexOf('function say(text,pezzi)'));
  const passi=[];
  const ctx=vm.createContext({CFG:{personale:true},turnoVoce:1,sottoTimer:null,clearInterval(){},
    VOCE_STREAM:true,fermaVoce(){passi.push('stop')},
    parlaStream:async()=>{passi.push('audio');throw Error('flusso interrotto')},
    speakFile:async()=>passi.push('file')});
  await vm.runInContext(fn+'\nspeak("Prova.")',ctx);
  assert.deepEqual(passi,['stop','audio','stop','file']);
});
test('il saluto conserva il proprio turno passando al file di riserva',async()=>{
  const fn=html.slice(html.indexOf('async function speak(text,pezzi)'),html.indexOf('function say(text,pezzi)'));
  const ctx=vm.createContext({CFG:{personale:true},turnoVoce:0,sottoTimer:null,clearInterval(){},
    VOCE_STREAM:true,fermaVoce(){},parlaStream:async()=>false,speakFile:async()=>{}});
  const prom=vm.runInContext(fn+'\nspeak("Buongiorno.")',ctx);
  const turno=ctx.turnoVoce;
  await prom;
  assert.equal(ctx.turnoVoce,turno);
});
test('un vecchio turno in attesa di riattivare il Mac non sostituisce il flusso nuovo',async()=>{
  const fn=html.slice(html.indexOf('async function parlaStream('),html.indexOf('async function speak(text,pezzi)'));
  const altro=new AbortController();
  const ctx=vm.createContext({turnoVoce:2,controllo:altro,AbortController,
    audioCtx:()=>({resume:async()=>{ctx.turnoVoce++}}),fetch:async()=>({ok:false})});
  await vm.runInContext(fn+'\nparlaStream("Prima.",2)',ctx);
  assert.equal(ctx.controllo,altro);
});
