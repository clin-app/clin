"""
Confronto dei modelli per i dati personali sugli stessi testi, con le stesse misure.

    addestramento/lavoro/venv/bin/python addestramento/valuta.py --modelli attuale gliner2 nvidia openai \
        lavoro/run1/best --uscita lavoro/risultati.json

Misure, pensate per l'anonimizzazione (si copre qualunque dato trovato, l'etichetta conta poco):
  * richiamo: dati coperti quasi per intero (90% dei caratteri alfanumerici), per gruppo
    (persone, contatti, identificativi, nascita, strutture) e in totale;
  * precisione: tratti coperti dal modello che toccano davvero un dato;
  * contenuto clinico intatto: eponimi, farmaci, microrganismi, esami che dovevano restare.
Le date generiche non contano: in Clin le spostano le regole, non il modello.

Insiemi di prova (nessuno usato per l'addestramento):
  clin_it      150 referti italiani di tests/benchmark/generate.py
  clin_multi   referti in 8 lingue di tests/benchmark/generate_multi.py
  fabbrica     esempi della fabbrica con un seme mai usato in addestramento (testo e file veri)
  spy_med / spy_legal   SPY (Savkin et al., NAACL 2025), consulti medici e quesiti legali in inglese
  e3           E3-JSI synthetic-multi-pii-ner-v1, solo i tipi personali (nomi, telefoni, email, indirizzi)
"""
import argparse
import json
import os
import random
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tests" / "benchmark"))
sys.path.insert(0, str(ROOT))
BENCH = HERE / "lavoro" / "bench"

GROUP = {"PERSONA": "persone", "CONTATTO": "contatti", "ID_UFFICIALE": "identificativi", "ID_CLINICO": "identificativi",
         "IBAN": "identificativi", "NASCITA_ETA": "nascita", "STRUTTURA": "strutture",
         "person": "persone", "address": "contatti", "phone_number": "contatti", "email": "contatti",
         "date_of_birth": "nascita", "national_id_number": "identificativi", "medical_record_number": "identificativi",
         "document_number": "identificativi", "iban": "identificativi", "healthcare_facility": "strutture",
         "NAME": "persone", "EMAIL": "contatti", "PHONE_NUM": "contatti", "ADDRESS": "contatti", "ID_NUM": "identificativi",
         "URL": "contatti", "USERNAME": "identificativi"}


# --------------------------------------------------------------------------- insiemi di prova
def _clin(docs):
    out = []
    for d in docs:
        t = d["text"]
        gold = []
        for s in d["spans"]:
            if s["label"] == "DATA" or (s["label"] == "NASCITA_ETA" and "anni" in s["text"]):
                continue   # date ed eta': le gestiscono le regole di Clin
            st = s["start"] if t[s["start"]:s["start"] + len(s["text"])] == s["text"] else t.find(s["text"])
            if st >= 0:
                gold.append((st, st + len(s["text"]), GROUP[s["label"]]))
        negs = [n["text"] if isinstance(n, dict) else n for n in d.get("negatives", [])]
        out.append({"text": t, "gold": gold, "neg": negs})
    return out


def set_clin_it(n):
    import generate
    return _clin(generate.generate(n))


def set_clin_multi(n):
    import generate_multi
    return _clin(generate_multi.generate(max(1, n // 8)))


def set_fabbrica(n):
    path = HERE / "lavoro" / "test.jsonl"
    rows = [json.loads(l) for l in open(path, encoding="utf-8")][:n]
    out = []
    for r in rows:
        gold = [(e["start"], e["end"], GROUP[lab]) for lab, vals in r["output"]["entities"].items() for e in vals]
        out.append({"text": r["input"], "gold": gold, "neg": r.get("meta", {}).get("negativi", [])})
    return out


def _corpus(name):
    """Parte di prova di un corpus clinico pubblico (corpora.py): mai vista in addestramento."""
    def load(n):
        rows = [json.loads(l) for l in open(HERE / "lavoro" / "corpora" / f"test_{name}.jsonl", encoding="utf-8")]
        rows = random.Random(7).sample(rows, min(n, len(rows)))
        return [{"text": r["input"], "neg": r["meta"]["negativi"],
                 "ign": {i for s, e in r["meta"]["ignora"] for i in range(s, e)},
                 "gold": [(e["start"], e["end"], GROUP[lab]) for lab, vals in r["output"]["entities"].items() for e in vals]}
                for r in rows]
    return load


def _spy(name, n):
    import pandas as pd
    from faker import Faker
    fk = Faker("en_US")
    Faker.seed(42)
    gen = {"EMAIL": [fk.ascii_email, fk.ascii_free_email], "NAME": [fk.name], "URL": [lambda: fk.uri(deep=1)],
           "PHONE_NUM": [fk.phone_number], "ID_NUM": [fk.ssn, fk.msisdn, fk.iban, fk.credit_card_number, fk.bban],
           "ADDRESS": [fk.street_address], "USERNAME": [fk.user_name]}
    df = pd.read_parquet(BENCH / f"spy_{name}.parquet").sample(n=n, random_state=7)
    rnd = random.Random(42)
    out = []
    for _, row in df.iterrows():
        text, gold = "", []
        for tok, tag in zip(row["tokens"], row["ent_tags"]):
            if tag.startswith("B-"):
                kind = tag[2:]
                val = rnd.choice(gen[kind])()
                trail = tok[len(tok.rstrip()):]
                gold.append((len(text), len(text) + len(val), GROUP[kind]))
                text += val + trail
            elif tag.startswith("I-"):
                continue
            else:
                text += tok
        out.append({"text": text, "gold": gold, "neg": []})
    return out


def set_spy_med(n):
    return _spy("med", n)


def set_spy_legal(n):
    return _spy("legal", n)


E3_KEYS = re.compile(r"(?i)\b(?:ime|priimek|name|nom|nome|cognome|naam|achternaam|vorname|nachname|όνομα|επώνυμο|"
                     r"oseba|person|persona|patient|pacient|paziente|patiënt|ασθεν|telef|phone|τηλ|e-?mail|mail|"
                     r"naslov|address|indirizzo|adresse|adres|anschrift|διεύθυνση|rojstv|birth|nascita|naissance|geburt|"
                     r"geboorte|γέννησ|emšo|tax|davčna|fiscale|ssn|insurance|zavarovan)")


def set_e3(n):
    import pandas as pd
    df = pd.read_parquet(BENCH / "e3.parquet")
    df = df[df["domain"].str.contains("health|medic", case=False, regex=True)] if "domain" in df else df
    out = []
    for _, row in df.sample(n=min(n, len(df)), random_state=7).iterrows():
        t, gold = row["text"], []
        for e in row["entities"]:
            types = " ".join(e["types"])
            if E3_KEYS.search(types):
                i = t.find(e["entity"])
                if i >= 0:
                    g = "persone" if re.search(r"(?i)ime|name|nom|naam|person|pacient|patient|όνομα|επώνυμο", types) else "contatti"
                    gold.append((i, i + len(e["entity"]), g))
        if gold:
            out.append({"text": t, "gold": gold, "neg": []})
    return out


SETS = {"clin_it": set_clin_it, "clin_multi": set_clin_multi, "fabbrica": set_fabbrica,
        "spy_med": set_spy_med, "spy_legal": set_spy_legal, "e3": set_e3,
        **{k: _corpus(k) for k in ("mgrascco_it", "mgrascco_altre", "meddocan", "sparcling", "parhaf")}}


# --------------------------------------------------------------------------- modelli
OUR = ["person", "address", "date_of_birth", "phone_number", "email", "national_id_number", "medical_record_number",
       "document_number", "iban", "healthcare_facility"]
V1_LABELS = ["person", "address", "date of birth", "phone number", "email", "social security number",
             "medical record number", "iban", "passport number", "organization"]
G2_BASE = ["person", "address", "date_of_birth", "phone_number", "email", "national_id_number", "passport_number",
           "iban", "account_id", "tax_id"]


def chunks(text, size=1400, over=100):
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind("\n", start + size // 2, end)
            cut = cut if cut > 0 else text.rfind(" ", start + size // 2, end)
            end = cut if cut > 0 else end
        yield start, text[start:end]
        if end >= len(text):
            break
        start = max(end - over, start + 1)


class G2:
    def __init__(self, path, labels, thr=0.5):
        from gliner2 import GLiNER2
        self.m, self.labels, self.thr = GLiNER2.from_pretrained(path), labels, thr

    def labelled(self, text):
        out = []
        for off, part in chunks(text):
            r = self.m.extract_entities(part, self.labels, threshold=self.thr, include_spans=True)
            for lab, vals in (r.get("entities") or {}).items():
                for v in vals:
                    if isinstance(v, dict) and "start" in v:
                        out.append((off + v["start"], off + v["end"], lab))
                    elif isinstance(v, str):
                        for m in re.finditer(re.escape(v), part):
                            out.append((off + m.start(), off + m.end(), lab))
        return out

    def spans(self, text):
        return [(s, e) for s, e, _ in self.labelled(text)]


class V1:
    def __init__(self, path, thr=0.5):
        from gliner import GLiNER
        self.m, self.thr = GLiNER.from_pretrained(path), thr

    def labelled(self, text):
        return [(off + e["start"], off + e["end"], e["label"]) for off, part in chunks(text)
                for e in self.m.predict_entities(part, V1_LABELS, threshold=self.thr)]

    def spans(self, text):
        return [(s, e) for s, e, _ in self.labelled(text)]


class Cliner:
    """CLINER come gira nell'app: file ONNX e preparazione dell'input di clin_ner."""
    def __init__(self, path):
        import clin_ner
        import onnxruntime
        from tokenizers import Tokenizer
        self.ner = clin_ner
        self.s = onnxruntime.InferenceSession(str(Path(path) / "model.onnx"), providers=["CPUExecutionProvider"])
        self.t = Tokenizer.from_file(str(Path(path) / "tokenizer.json"))

    def labelled(self, text):
        out = []
        for off, part in chunks(text):
            words, x = self.ner.cliner_inputs(self.t, part)
            if words:
                out += [(off + a, off + b, lab) for lab, a, b in self.ner.cliner_decode(part, words, *self.s.run(None, x))]
        return out

    def spans(self, text):
        return [(s, e) for s, e, _ in self.labelled(text)]


class Clin:
    """Come nell'app: le regole di Clin, piu' i nomi e gli indirizzi proposti da un modello (o nessuno)."""
    KINDS = {"person": "PERSONA", "address": "INDIRIZZO"}      # il modello di prima da' solo questi all'app

    def __init__(self, inner=None):
        os.environ["CLIN_DATI"] = tempfile.mkdtemp()      # mai la cartella vera dei dati di Clin
        import anonymize_engine
        import clin_llm
        self.inner, self.ae, self.llm = inner, anonymize_engine, clin_llm
        if isinstance(inner, Cliner):
            self.KINDS = inner.ner.CLINER_KINDS

    def spans(self, text):
        found = self.inner.labelled(text) if self.inner else []
        self.llm.set_external([(text[s:e], self.KINDS[lab]) for s, e, lab in found if lab in self.KINDS])
        return [(m.start, m.end) for m in self.ae.find_matches(text)]


class OpenAIFilter:
    def __init__(self):
        from transformers import pipeline
        self.p = pipeline("token-classification", model="openai/privacy-filter", aggregation_strategy="simple",
                          device="mps")

    def spans(self, text):
        out = []
        for off, part in chunks(text):
            for e in self.p(part):
                out.append((off + e["start"], off + e["end"]))
        return out


def build(name):
    if name == "regole":
        return Clin()
    if name.startswith("clin+"):
        return Clin(build(name[5:]))
    if name == "attuale":
        return V1("urchade/gliner_multi_pii-v1")
    if name == "nvidia":
        return V1("nvidia/gliner-PII")
    if name == "openai":
        return OpenAIFilter()
    if name == "gliner2":
        return G2("fastino/gliner2-privacy-filter-PII-multi", G2_BASE + ["organization"])
    if (Path(name) / "model.onnx").exists():
        return Cliner(name)
    return G2(name, OUR)   # modello addestrato da noi


# --------------------------------------------------------------------------- misura
def alnum(t, s, e):
    return [i for i in range(s, e) if t[i].isalnum()]


def score(model, data):
    rec, tot = Counter(), Counter()
    tp = fp = 0
    neg_ok = neg_tot = 0
    t0 = time.time()
    for d in data:
        t = d["text"]
        cover = set()
        pred = model.spans(t)
        for s, e in pred:
            cover.update(range(s, e))
        for s, e, g in d["gold"]:
            chars = alnum(t, s, e)
            tot[g] += 1
            if chars and sum(i in cover for i in chars) >= 0.9 * len(chars):
                rec[g] += 1
        gold_chars = set(i for s, e, _ in d["gold"] for i in range(s, e))
        for s, e in pred:
            if set(range(s, e)) & gold_chars:
                tp += 1
            elif not set(range(s, e)) & d.get("ign", set()):   # date, citta', eta' segnate dal corpus: non sono errori
                fp += 1
        for n in d["neg"]:
            i = t.find(n)
            if i >= 0:
                neg_tot += 1
                neg_ok += not (set(range(i, i + len(n))) & cover)
    res = {g: round(rec[g] / tot[g], 3) for g in sorted(tot)}
    res["TOTALE"] = round(sum(rec.values()) / max(1, sum(tot.values())), 3)
    res["precisione"] = round(tp / max(1, tp + fp), 3)
    res["clinico_intatto"] = round(neg_ok / neg_tot, 3) if neg_tot else None
    res["s_per_testo"] = round((time.time() - t0) / max(1, len(data)), 3)
    res["n_dati"] = sum(tot.values())
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelli", nargs="+", required=True)
    ap.add_argument("--insiemi", nargs="+", default=list(SETS))
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--uscita", default=str(HERE / "lavoro" / "risultati.json"))
    a = ap.parse_args()
    data = {s: SETS[s](a.n if s != "clin_it" else 150) for s in a.insiemi}
    results = json.loads(Path(a.uscita).read_text()) if Path(a.uscita).exists() else {}
    for name in a.modelli:
        model = build(name)
        for s, d in data.items():
            results.setdefault(name, {})[s] = score(model, d)
            print(name, s, results[name][s], flush=True)
            Path(a.uscita).write_text(json.dumps(results, indent=1, ensure_ascii=False))
        del model
    print("\n" + f"{'modello':<28}" + "".join(f"{s:>12}" for s in a.insiemi) + "   (richiamo totale / persone / precisione)")
    for name, r in results.items():
        print(f"{Path(name).name if '/' in name else name:<28}" + "".join(
            f"{r[s]['TOTALE']:>5}/{r[s].get('persone', 0):<4}/{r[s]['precisione']:<4}" if s in r else f"{'-':>12}" for s in a.insiemi))


if __name__ == "__main__":
    main()
