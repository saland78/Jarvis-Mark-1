// Nessun avvio del ponte o accesso al token. Solo risoluzione di percorsi fittizi.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { runInNewContext } from "node:vm";
import test from "node:test";

const HOME = "/Users/mac";
const source = readFileSync(join(homedir(), ".jarvis/jarvis-mac.mjs"), "utf8");
const env = new Set([HOME, HOME + "/Documents", HOME + "/Desktop", HOME + "/Desktop/Documenti",
  HOME + "/Desktop/Documenti/Banca dati", HOME + "/Desktop/Documenti/Banca dati/Foto"]);
const inside = runInNewContext(source.slice(source.indexOf("const ALIAS"),source.indexOf("const permError"))+
  "\ninsideHome", { HOME, join, resolve, existsSync: p => env.has(p), readdirSync: () => [] });

test("Percorsi assoluti del vault", () => {
  for (const fine of ["","/Foto"]) {
    const path = HOME + "/Desktop/Documenti/Banca dati" + fine;
    assert.equal(inside(path),path);
  }
});
test("Alias della home", () => {
  assert.equal(inside("documenti"),HOME+"/Documents");
  assert.equal(inside("~/Scrivania/Documenti"),HOME+"/Desktop/Documenti");
});
test("Precedenza al percorso reale", () => {
  env.add(HOME + "/Documenti");
  assert.equal(inside("~/Documenti"),HOME+"/Documenti");
});
test("Unica traduzione anche in scrittura, creazione e spostamento", () => {
  assert.equal(source.match(/ALIAS\[/g)?.length,1);
  assert.equal(source.match(/traduciAlias\(/g)?.length,5);
});
