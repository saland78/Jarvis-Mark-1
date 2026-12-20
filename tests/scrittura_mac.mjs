// Ponte reale in VM con home temporanea. Nessun token, server o file del Mac.
import test from "node:test";
import assert from "node:assert/strict";
import * as fs from "node:fs";
import { randomBytes } from "node:crypto";
import { homedir, tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { runInNewContext } from "node:vm";

const src = fs.readFileSync(join(homedir(), ".jarvis/jarvis-mac.mjs"), "utf8");
const env = src.slice(src.indexOf("const ALIAS"), src.indexOf("const permError"));
const fn = src.slice(src.indexOf("  async scrivi_file("), src.indexOf("  async crea_cartella("));
function setup(t) {
  const HOME = fs.mkdtempSync(join(tmpdir(), "jarvis-"));
  t.after(() => fs.rmSync(HOME, {recursive:true, force:true}));
  const root = join(HOME, "Desktop/Documenti/Banca dati");
  const out = join(root, "outputs/jarvis");
  fs.mkdirSync(out, {recursive:true});
  const save = runInNewContext(env + "\n({" + fn + "}).scrivi_file",
    {...fs, HOME, join, resolve, randomBytes, process:{env:{}}});
  return {HOME, root, out, save};
}

test("Originale intatto anche in aggiunta. Un marcatore nel corpo non vale", async t => {
  const {out, save} = setup(t);
  const percorso = join(out,"Archivio.md");
  const originale = "# Esempio\njarvis: 1\n";
  fs.writeFileSync(percorso, originale);
  for (const aggiungi of [false,true]) {
    await assert.rejects(save({percorso, testo:"Altro", aggiungi}), /originale|protett/i);
    assert.equal(fs.readFileSync(percorso,"utf8"), originale);
  }
});

test("Creazione e revisione con versione recuperabile", async t => {
  const {out,save} = setup(t);
  const percorso = join(out, "Prova.md");
  await save({percorso, testo:"Prima"});
  const prima = fs.readFileSync(percorso,"utf8");
  assert.match(prima,/^---\njarvis: 1\n/);
  const risultato = await save({percorso, testo:"Seconda"});
  assert.equal(fs.readFileSync(percorso,"utf8"), prima);
  const versioni = fs.readdirSync(out).filter(p => p !== "Prova.md");
  assert.equal(versioni.length,1);
  assert.ok(risultato.includes(versioni[0]));
  assert.match(fs.readFileSync(join(out,versioni[0]),"utf8"), /^---\njarvis: 1\n[\s\S]*Seconda/);
});

test("Fascicoli, archivi e collegamenti protetti", async t => {
  const {HOME,root,out,save} = setup(t);
  fs.symlinkSync(out,join(HOME,"collegamento"));
  const file = join(out,"Originale.md");
  fs.writeFileSync(file, "Originale");
  fs.symlinkSync(file,join(out,"link.md"));
  for (const percorso of [join(root,"projects/clienti/prova/a.md"),join(root,"_archivio/a.md"),
      join(out,"link.md"),join(HOME,"collegamento/a.md"),join(out,"node_modules/nota.md")]) {
    await assert.rejects(save({percorso,testo:"Altro"}));
  }
  assert.equal(fs.readFileSync(file,"utf8"), "Originale");
});

test("Documento normale esterno al vault", async t => {
  const {HOME,save} = setup(t);
  const percorso = join(HOME,"Documents/Prova.txt");
  await save({percorso,testo:"Primo"});
  await save({percorso,testo:" e secondo",aggiungi:true});
  assert.equal(fs.readFileSync(percorso,"utf8"),"Primo e secondo");
});
