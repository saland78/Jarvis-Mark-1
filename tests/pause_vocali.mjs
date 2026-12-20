import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {setImmediate as attendi} from 'node:timers/promises';

function pannello(risultato) {
  const ui = {}, comandi = [], azioni = [];
  let port, ora = 0;
  const $ = id => ui[id] ??= {dataset:{},setAttribute(){}, textContent:'Risposta corrente'};
  const ctx = vm.createContext({
    $, Blob, clearTimeout, setTimeout, clearInterval,
    window:{addEventListener(){}}, document:{addEventListener(){},documentElement:{classList:{add(){}}}},
    navigator:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[]})}},
    configurazione:Promise.resolve({mark_v:true}),
    elaboro:false, talking:true, sottoTimer:0, ascolto:false, turnoVoce:1, wakeOn:false,
    segnala(){}, fermaVoce(){azioni.push('stop')}, inviaDettatura(t){comandi.push(t)},
    fetch:async url=>({ok:true,json:async()=>url.endsWith('vad') ? {voce:true} :
      typeof risultato === 'function' ? risultato() : {...risultato}}),
    MediaRecorder:class {
      static isTypeSupported(){return true}
      start(){this.ondataavailable({data:new Blob(['audio'])}); this.onstop()}
    },
    performance:{now:()=>ora},
    audioCtx:()=>({state:'running',async suspend(){azioni.push('pausa')},async resume(){azioni.push('ripresa')}}),
    AudioContext:class {
      audioWorklet = {async addModule(){}};
      async resume(){}
      createMediaStreamSource(){return {connect(){}}}
    },
    AudioWorkletNode:class {constructor(){this.port = port = {}} connect(){}},
  });
  ctx.window.MediaRecorder = ctx.MediaRecorder;
  for (const f of ['dettatura','mark-v'])
    vm.runInContext(readFileSync(new URL('../web/'+f+'.js', import.meta.url), 'utf8'),ctx);
  return {ctx, $, comandi, azioni, async frame(t, n=1){
    ora=t;
    for(let i=0;i<n;i++) port.onmessage({data:new ArrayBuffer(640)});
    await attendi();
  }, async interrompi(){
    await attendi();
    await $('mark-v-barge').onclick();
    for(let i=0;i<6;i++) port.onmessage({data:new ArrayBuffer(640)});
    await attendi();
    ora = 2000;
    port.onmessage({data:new ArrayBuffer(640)});
    await attendi();
  }};
}

test('Parla conserva la risposta se non ci sono parole',async()=>{
  const p = pannello({ignorato:true,testo:''});
  await p.ctx.dettaComando();
  assert.deepEqual(p.comandi, []);
  assert.equal(p.$('reply').textContent,'Risposta corrente');
  assert.equal(p.$('m').disabled,false);
});
test('Mugugno durante una risposta, riprende la stessa frase',async()=>{
  const p = pannello({ignorato:true,testo:''});
  await p.interrompi();
  assert.deepEqual(p.comandi, []);
  assert.deepEqual(p.azioni,['pausa','ripresa']);
  assert.equal(p.ctx.turnoVoce,1);
  assert.equal(p.$('reply').textContent,'Risposta corrente');
});
test('Interruzione vera ferma la risposta e passa un solo comando',async()=>{
  const p = pannello({testo:'Stop'});
  await p.interrompi();
  assert.deepEqual(p.comandi,['Stop']);
  assert.equal(p.azioni.filter(a=>a==='stop').length,1);
  assert.equal(p.ctx.talking,false);
});
test('Frase incompleta, nuova voce durante la pausa, un solo turno completo',async()=>{
  const risposta = {testo:'Prepara una mail per',attendi:true};
  const p = pannello(risposta);
  await p.interrompi();
  assert.deepEqual(p.comandi, []);
  await p.frame(2400, 5);
  risposta.testo = 'Prepara una mail per un ristorante';
  risposta.attendi = false;
  await p.frame(3850);
  assert.deepEqual(p.comandi,[risposta.testo]);
});
test('La pausa lunga ha un limite',async()=>{
  const p = pannello({testo:'Prepara una mail per',attendi:true});
  await p.interrompi();
  assert.deepEqual(p.comandi, []);
  await p.frame(3500);
  assert.deepEqual(p.comandi,['Prepara una mail per']);
});
test('La voce riparte mentre la prima trascrizione è in corso', async()=>{
  let risolvi, n=0;
  const p = pannello(()=> ++n===1 ? new Promise(r=>{risolvi=r}) : {testo:'Prepara una mail per un hotel'});
  await p.interrompi();
  await p.frame(2100,5);
  risolvi({testo:'Prepara una mail'});
  await attendi();
  assert.deepEqual(p.comandi, []);
  await p.frame(3300);
  assert.deepEqual(p.comandi, ['Prepara una mail per un hotel']);
  assert.equal(n,2);
});
test('Nessuna ripresa di un turno ormai superato', async()=>{
  let risolvi;
  const p = pannello(()=> new Promise(r=>{risolvi=r}));
  await p.interrompi();
  p.ctx.turnoVoce++;
  p.$('reply').textContent='Risposta più recente';
  risolvi({testo:'Il primo'});
  await attendi();
  assert.deepEqual(p.comandi, []);
  assert.equal(p.$('reply').textContent,'Risposta più recente');
  assert.equal(p.azioni.includes('stop'), false);
});

test('Una conferma incerta compare a schermo senza consumare la richiesta',async()=>{
  const avviso='Signore, non ho capito con certezza. Me lo scriva per confermare.';
  for(const interrompe of [false,true]){
    const p=pannello({incerto:true,ignorato:true,testo:'',avviso});
    const note=[];
    p.ctx.messaggio=(chi,testo)=>note.push([chi,testo]);
    if(interrompe)await p.interrompi();else await p.ctx.dettaComando();
    assert.deepEqual(p.comandi,[]);
    assert.equal(p.$('reply').textContent,avviso);
    assert.deepEqual(note,[['jarvis',avviso]]);
    if(interrompe)assert.deepEqual(p.azioni,['pausa','ripresa']);
  }
});
