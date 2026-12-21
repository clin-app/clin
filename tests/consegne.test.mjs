// Shifter: logica di attribuzione al paziente.   node --test tests/consegne.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../docs/consegne/logica.js";

test("indizi di letto", () => {
  assert.equal(L.indizio("Al letto 12 c'è il signor Rossi.").letto, "12");
  assert.equal(L.indizio("Al letto 12 c'è il signor Rossi.").nome, "Rossi");
  assert.equal(L.indizio("Letto numero sette, la signora De Luca.").letto, "7");
  assert.equal(L.indizio("Stanza 3 letto 2, tutto tranquillo.").letto, "3-2");
  assert.equal(L.indizio("Letto 5 bis, entrato stanotte.").letto, "5 bis");
  assert.equal(L.indizio("Passiamo al 7, la signora Bianchi.").letto, "7");
  assert.equal(L.indizio("Tornando al 12, ha la febbre.", new Set(["12"])).letto, "12");
  assert.equal(L.indizio("Il 12 dicembre ha fatto la tac."), null);
  assert.equal(L.indizio("Alle 18 va fatto il prelievo."), null);
  assert.equal(L.indizio("Il 20 mg lo fa la sera.", new Set(["20"])), null);
  assert.equal(L.indizio("Ha la febbre da ieri."), null);
});

test("frasi inventate dal riconoscimento", () => {
  assert.ok(L.inventata("Sottotitoli creati dalla comunità Amara.org"));
  assert.ok(L.inventata(" [Musica] "));
  assert.ok(!L.inventata("Al letto 3 la signora ha la febbre."));
});

test("righe del modello", () => {
  const seg = { reparto: "Medicina", letto: "4", nome: "Conti", testo: "" };
  const v = L.leggiRighe(`<think>boh</think>
DA FARE: sollecitare il referto
- **TERAPIA**: furosemide 20 mg
[letto 4] SITUAZIONE: stabile
riga a caso`, seg);
  assert.deepEqual(v.map((x) => [x.reparto, x.letto, x.nome, x.cat]), [["Medicina", "4", "Conti", "DA FARE"], ["Medicina", "4", "Conti", "TERAPIA"], ["Medicina", "4", "Conti", "SITUAZIONE"]]);
});

test("rete di sicurezza: niente di inventato, niente di perso", () => {
  const seg = { reparto: "Medicina", letto: "9", nome: "Luca Bassi", testo: "Alletto 9 è arrivato il signor Luca Bassi, dolore abominale. È in furose mide 20 mg, due volte al giorno. È allergico alla penicillina. Deve fare la tac alle venti. Ha la dieta per diabetici." };
  const v = L.controlla([
    { cat: "TERAPIA", testo: "Furosemide 20 mg due volte al giorno" },       // corregge il termine: resta
    { cat: "TERAPIA", testo: "Furosemide 40 mg" },                           // numero mai detto: via
    { cat: "DA FARE", testo: "TC alle ventidue" },                           // numero in lettere mai detto: via
    { cat: "SITUAZIONE", testo: "Allergico alla penicillina" },              // avviso: in Attenzione
    { cat: "DA FARE", testo: "Controllare la pressione ogni ora" },          // inventata: via
    { cat: "SITUAZIONE", testo: "Letto 9" },                                 // chiacchiera: via
  ], seg);
  const t = v.map((x) => x.cat + ": " + x.testo);
  assert.ok(t.includes("TERAPIA: Furosemide 20 mg due volte al giorno"));
  assert.ok(t.includes("ATTENZIONE: Allergico alla penicillina"));
  assert.ok(!t.some((x) => /40 mg|ventidue|pressione|^SITUAZIONE: Letto 9$/.test(x)));
  // le frasi che nessuna nota copre tornano come sono state dette
  assert.ok(t.some((x) => /tac alle venti/.test(x)) && t.some((x) => /dieta per diabetici/.test(x)) && t.some((x) => /olore abominale/.test(x)));
  assert.ok(!t.some((x) => /signor Luca Bassi/.test(x)));                     // chi è sta nell'intestazione, non tra le note
});

test("fusione: salti tra pazienti e cognome senza letto", () => {
  const p = L.fondi([
    { letto: "12", nome: "Rossi", cat: "SITUAZIONE", testo: "Polmonite" },
    { letto: "3", nome: "", cat: "SITUAZIONE", testo: "Frattura di femore" },
    { letto: "?", nome: "Rossi", cat: "DA FARE", testo: "Emocromo alle 18" },
    { letto: "12", nome: "", cat: "SITUAZIONE", testo: "Polmonite." },
    { letto: "generale", nome: "", cat: "DA FARE", testo: "Ritirare i farmaci" },
  ]);
  assert.deepEqual(p.map(L.titolo), ["Letto 3", "Letto 12 · Rossi", "Generale"]);
  assert.equal(p[1].note.length, 2);
});

test("senza modello: consegna caotica", () => {
  const t = "Buongiorno. Al letto 12 c'è il signor Rossi, polmonite, in ossigeno a 2 litri. Letto 3, la signora Bianchi, frattura di femore operata ieri. " +
    "Tornando al 12, è allergico alla penicillina. La signora Bianchi deve fare l'emocromo di controllo alle 18.";
  const p = L.fondi(L.segmenti(t).flatMap((x, i) => L.estraiConRegole(x, i)));
  const di = (l) => p.find((x) => x.letto === l).note.map((n) => n.testo).join(" ");
  assert.match(di("12"), /polmonite/i); assert.match(di("12"), /penicillina/);
  assert.match(di("3"), /femore/i); assert.match(di("3"), /emocromo/);
  assert.match(L.comeTesto({ creato: 0, pazienti: p }), /LETTO 12 · ROSSI/);
});

test("reparto: contesto che resta finché non cambia", () => {
  assert.equal(L.repartoIn("Allora, siamo in cardiologia."), "Cardiologia");
  assert.equal(L.repartoIn("Passiamo alla medicina B, letto 3."), "Medicina B");
  assert.equal(L.repartoIn("Manca un saturimetro, l'ho chiesto in cardiologia."), "");
  assert.equal(L.repartoIn("Viene dal pronto soccorso, dolore toracico."), "");
  const t = "Consegne della cardiologia. Al letto 3 c'è il signor Mario Rossi, infarto, stabile. Letto 5, la signora Verdi, scompenso, in furosemide. " +
    "Passiamo alla medicina 2. Al letto 3 c'è il signor Neri, polmonite, in antibiotico. Letto 8, la signora Anna Gallo, diabete. " +
    "Rossi invece deve fare l'ecocardiogramma domani mattina. Per il reparto, manca un saturimetro, l'ho chiesto in cardiologia.";
  const p = L.fondi(L.segmenti(t).flatMap((x, i) => L.estraiConRegole(x, i)));
  assert.deepEqual(p.map((x) => [x.reparto, x.letto, x.nome]), [["Cardiologia", "3", "Mario Rossi"], ["Cardiologia", "5", "Verdi"], ["Medicina 2", "3", "Neri"], ["Medicina 2", "8", "Anna Gallo"], ["Medicina 2", "generale", ""]]);
  assert.match(p[0].note.map((n) => n.testo).join(" "), /ecocardiogramma/);        // detto in medicina, ma Rossi è in cardiologia
  assert.match(L.comeTesto({ creato: 0, pazienti: p }), /REPARTO: CARDIOLOGIA[\s\S]*LETTO 3 · MARIO ROSSI[\s\S]*REPARTO: MEDICINA 2/);
});

test("ascolto rumoroso: parole storpiate dal riconoscimento", () => {
  const t = "Allora, cominciamo con le consigne della cardiologia. Alletto un c'è il signor Mario Ferri, scompenso cardiaco. Letto 2, la signora Anna Galli, infarto. " +
    "Dimenticavo, la signora Gallia Lemoglobina 8,2. La signora Rita Rinaldi ha la polmonite. La signora Rinaldi è in isolamento. Al letto 6 c'è la signora Rinaldi.";
  const p = L.fondi(L.segmenti(t).flatMap((x, i) => L.estraiConRegole(x, i)));
  assert.deepEqual(p.map((x) => [x.reparto, x.letto, x.nome]), [["Cardiologia", "1", "Mario Ferri"], ["Cardiologia", "2", "Anna Galli"], ["Cardiologia", "6", "Rita Rinaldi"]]);
  assert.match(p[1].note.map((n) => n.testo).join(" "), /8,2/);
  assert.equal(p[2].note.length, 2);
});

test("taglio dell'audio sulle pause", () => {
  const parla = Array(80).fill(0.1), zitto = Array(7).fill(0.001);
  assert.equal(L.dovetagliare(parla, 0.01), -1);
  assert.equal(L.dovetagliare([...parla, ...zitto], 0.01), 87);
  assert.ok(L.dovetagliare(Array(271).fill(0.1), 0.01) > 220);
});

test("modelli secondo il dispositivo", () => {
  assert.equal(L.modelliPer({ gpu: false }).llm, null);
  assert.match(L.modelliPer({ gpu: true, f16: true, mobile: true, memoria: 4 }).llm.id, /0\.8B/);
  assert.match(L.modelliPer({ gpu: true, f16: true, mobile: false, memoria: 8 }).voce.id, /turbo/);
});

test("audio conservato: interi a 16 bit e file WAV", () => {
  const voce = Float32Array.from([0, 0.5, -0.5, 1, -1, 2]);
  const i = L.inInteri(voce);
  assert.deepEqual([...i], [0, 16383, -16383, 32767, -32767, 32767]);       // fuori scala: tagliato, non ribaltato
  assert.ok(Math.abs(L.inReali(i)[1] - 0.5) < 1e-4);
  const file = L.wav([i, i]);
  assert.equal(file.size, 44 + 24);
  assert.equal(file.type, "audio/wav");
});

test("onda in caratteri: sempre la stessa griglia, più piena con più forza", () => {
  const piano = L.onda(3, 0), forte = L.onda(3, 1);
  assert.deepEqual(piano.split("\n").map((r) => r.length), [...Array(9).fill(52), 0]);
  const pieni = (s) => [...s].filter((c) => "=+*#".includes(c)).length;
  assert.equal(pieni(piano), 0);
  assert.ok(pieni(forte) > 50);
});

test("peso da scaricare: ogni scelta di modelli ha il suo, scritto in MB o GB", () => {
  for (const gpu of [false, true]) for (const f16 of [false, true]) for (const mobile of [false, true]) for (const memoria of [4, 8]) {
    const m = L.modelliPer({ gpu, f16, mobile, memoria });
    for (const x of [m.voce, m.llm].filter(Boolean)) assert.ok(L.daScaricare({ voce: x }) > 0, "manca il peso di " + x.id + " " + JSON.stringify(x.dtype));
  }
  assert.equal(L.quanto(L.daScaricare(L.modelliPer({ gpu: false }))), "80 MB");
  assert.equal(L.quanto(L.daScaricare(L.modelliPer({ gpu: true, f16: true, mobile: true, memoria: 4 }))), "882 MB");
  assert.equal(L.quanto(L.daScaricare(L.modelliPer({ gpu: true, f16: true, mobile: true, memoria: 8 }))), "1,84 GB");
  assert.equal(L.quanto(L.daScaricare(L.modelliPer({ gpu: true, f16: true, mobile: false, memoria: 8 }))), "3,04 GB");
});
