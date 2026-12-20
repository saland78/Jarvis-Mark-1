import {readFileSync} from "node:fs"
import vm from "node:vm"
import assert from "node:assert/strict"
import test from "node:test"
const html = readFileSync(new URL('../web/index.html',import.meta.url),'utf8')
function avvia({reduce=false,sistema=false}={}){
  const el={},ac={currentTime:23},fonte={playbackRate:{value:1.5}},buffer={duration:6}
  let clock=0, step;
  const env = {performance:{now:()=>clock},$:()=>el,ac,fonte,buffer,reduce,
    pezzo:"1234567890",prima:"Prima.",setInterval:f=>step=f,clearInterval:()=>step=null}
  const fn=html.slice(html.indexOf("let sottoTimer="),html.indexOf("function speakSistema("))
  const invoke=sistema?'sottotitola(pezzo,4,prima)':html.match(/sottotitola\(pezzo,[^;]+;/)[0]
  vm.runInNewContext(fn+'\n'+invoke,env)
  return (wall,audio)=>{clock=wall;ac.currentTime=23+audio;step?.();return el.textContent}
}
test('in pausa il sottotitolo non avanza',()=>{let t=avvia();assert.equal(t(3000,1),t(4000,1));assert.equal(t(5000,1),'Prima. 123')})
test('ripresa alla velocità impostata senza saltare la frase',()=>{let t=avvia(); t(1000,1);t(4000,1);assert.equal(t(5000,2),'Prima. 12345');assert.equal(t(7000,4),'Prima. 1234567890')})
test('riproduzione normale e prefisso',()=>{let t=avvia();assert.equal(t(1000,1),'Prima. 123');assert.equal(t(4000,4),'Prima. 1234567890')})
test('movimento ridotto mostra tutta la frase',()=>assert.equal(avvia({reduce:true})(0,0),'Prima. 1234567890'))
test('voce di sistema priva di AudioContext',()=>assert.equal(avvia({sistema:true})(2000,0),'Prima. 12345'))

const fn=html.slice(html.indexOf("async function parlaStream"),html.indexOf("async function speak(text,pezzi)"))
async function player(){
 const el={textContent:""},ac={currentTime:1,resume:async()=>{},createAnalyser:()=>({connect(){},disconnect(){}}),
  createBufferSource:()=>({start(){},connect(){},playbackRate:{}}),
  createBuffer:(_,n,sr)=>({length:n,duration:n/sr,getChannelData:()=>new Float32Array(n)})}
 let tick,next;const wait=new Promise(resolve=>next=resolve)
 let count=0; const read=async()=> ++count===1?{value:new Uint8Array(24000)}:wait
 const env={audioCtx:()=>ac, AbortController, fetch:async()=>({ok:true,body:{getReader:()=>({read})}}),CFG:{personale:true},
   setTimeout:f=>f(),setInterval:f=>tick=f,clearInterval(){},sorgenti:[],turnoVoce:1,$:()=>el}
 vm.runInNewContext(fn+'\nparlaStream("12345678901234567890",1)',env)
 await new Promise(r=>setImmediate(r))
 return {at:t=>{ac.currentTime=t;tick();return el.textContent},finish:async()=>{next({done:true});await new Promise(r=>setImmediate(r))}}
}
test('nessun anticipo se il contesto audio è sospeso prima della partenza',async()=>{const p=await player();assert.equal(p.at(1),'')})
test('un ritardo della rete non porta avanti le parole',async()=>{const p=await player();assert.equal(p.at(1.7),p.at(3))})
test('quando la durata diventa nota, la scritta non arretra',async()=>{const p=await player();let t=p.at(1.36);await p.finish();assert.ok(p.at(1.36).startsWith(t))})
