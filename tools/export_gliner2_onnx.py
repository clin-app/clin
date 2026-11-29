"""
Esporta il modello GLiNER2 addestrato da Clin (addestramento/addestra.py) in ONNX per l'estensione del browser.

Un solo file: encoder + teste. Ingressi: input_ids, attention_mask, text_positions (primo pezzo di ogni
parola), schema_positions ([P] e poi un [E] per etichetta). Uscite: punteggi (etichette, parole, larghezza)
gia' passati per la sigmoide, e i logit del conteggio (0 = nessun dato nel testo).

Si comprime solo la tabella dei vocaboli (Gather, int8), come per il modello precedente.

    addestramento/lavoro/venv/bin/python tools/export_gliner2_onnx.py <modello> <cartella di uscita>

Alla fine confronta ONNX e modello originale su frasi inventate: devono dare gli stessi dati.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import torch
from gliner2 import GLiNER2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import clin_ner  # noqa: E402  stessa preparazione dell'input usata dal servizio sul computer

LABELS, MAX_WIDTH = clin_ner.CLINER_LABELS, clin_ner.CLINER_WIDTH


class Wrap(torch.nn.Module):
    def __init__(self, m):
        super().__init__()
        self.encoder, self.count_pred, self.count_embed, self.span_rep = m.encoder, m.count_pred, m.count_embed, m.span_rep

    def forward(self, input_ids, attention_mask, text_positions, schema_positions):
        h = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state[0]
        words, schema = h[text_positions], h[schema_positions]
        queries = self.count_embed(schema[1:], 1)[0]            # il GRU va in avanti: l'istanza 0 non dipende dal conteggio
        # come SpanRepLayer.score_queries, ma con indici al posto di unfold (non esportabile con lunghezza variabile)
        sr = self.span_rep.span_rep_layer
        first, last = sr.out_project[0], sr.out_project[3]
        hid = words.shape[-1]
        start = torch.nn.functional.linear(sr.project_start(words).relu(), first.weight[:, :hid])
        end = torch.nn.functional.linear(sr.project_end(words).relu(), first.weight[:, hid:])
        end = torch.cat([end, torch.zeros(MAX_WIDTH - 1, end.shape[-1])])
        idx = torch.arange(words.shape[0]).unsqueeze(1) + torch.arange(MAX_WIDTH).unsqueeze(0)
        hidden = (start.unsqueeze(1) + end[idx] + first.bias).relu()                       # (parole, larghezza, 4H)
        logits = (hidden @ (queries @ last.weight).T + queries @ last.bias).permute(2, 0, 1)
        return torch.sigmoid(logits), self.count_pred(schema[:1])[0]


PROVE = [
    "Si dimette la sig.ra Ilaria Montanari, nata il 03/05/1961, residente in Via dei Tigli 14, 40121 Bologna.",
    "Paziente seguito dal dott. Renzo Bellucci presso l'Ospedale San Camillo di Trento, cartella n. 2024/118734",
    "Telefonare alla figlia Noemi Carbone al 347 5521890 oppure scrivere a noemi.carbone@esempio.it",
    "Emocromo nella norma. Glicemia 180 mg/dl. Prosegue metformina 500 mg due volte al giorno.",
    "Herr Jürgen Weißmann, geb. 12.04.1950, wohnhaft Lindenstraße 8, 80331 München, Tel. 089 1234567.",
]


def main():
    src, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    model = GLiNER2.from_pretrained(src).eval()
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(str(Path(src) / "tokenizer.json"))
    _, ex = clin_ner.cliner_inputs(tok, PROVE[0])
    with tempfile.TemporaryDirectory() as tmp:
        torch.onnx.export(Wrap(model), tuple(torch.from_numpy(v) for v in ex.values()), f"{tmp}/model.onnx",
                          input_names=list(ex), output_names=["scores", "count"], opset_version=17, dynamo=False,
                          dynamic_axes={"input_ids": {1: "seq"}, "attention_mask": {1: "seq"},
                                        "text_positions": {0: "words"}, "schema_positions": {0: "fields"}})
        from onnxruntime.quantization import QuantType, quantize_dynamic
        quantize_dynamic(f"{tmp}/model.onnx", str(out / "model.onnx"), op_types_to_quantize=["Gather"],
                         weight_type=QuantType.QUInt8)
    for f in ("tokenizer.json", "tokenizer_config.json"):
        shutil.copy2(Path(src) / f, out / f)
    (out / "gliner2_config.json").write_text(json.dumps({"labels": LABELS, "max_width": MAX_WIDTH, "single": clin_ner.CLINER_SINGLE,
                                                              "kinds": clin_ner.CLINER_KINDS}), encoding="utf-8")

    import onnxruntime as ort
    sess = ort.InferenceSession(str(out / "model.onnx"))
    attese = []
    for text in PROVE:
        words, x = clin_ner.cliner_inputs(tok, text)
        got = set(clin_ner.cliner_decode(text, words, *sess.run(None, x)))
        ref = model.extract_entities(text, LABELS, threshold=0.5, include_spans=True)["entities"]
        want = {(lab, v["start"], v["end"]) for lab, vals in ref.items() for v in vals}
        assert got == want, f"ONNX diverso dal modello su: {text}\n  onnx {sorted(got)}\n  modello {sorted(want)}"
        attese.append({"testo": text, "ids": x["input_ids"][0].tolist(), "dati": [[lab, text[a:b]] for lab, a, b in sorted(got, key=lambda e: e[1])]})
    # usate da tools/prova_estensione.py per controllare che ner.js prepari l'input allo stesso modo
    (out / "prove.json").write_text(json.dumps(attese, ensure_ascii=False), encoding="utf-8")
    print(f"Modello ONNX in {out} ({(out / 'model.onnx').stat().st_size / 1e6:.0f} MB): identico al modello su {len(PROVE)} prove")


if __name__ == "__main__":
    main()
