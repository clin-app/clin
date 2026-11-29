"""
Corpora clinici pubblici con i dati personali gia' etichettati, portati nel formato della fabbrica
(«input», «output.entities» con le nostre etichette) e divisi in addestramento e prova.

    lavoro/venv/bin/python corpora.py        # legge lavoro/corpora/<nome>/, scrive lavoro/corpora/*.jsonl

Scaricati a mano in lavoro/corpora/ (testi inventati o con dati sostitutivi, licenze libere):
  multigrascco  Zenodo 19489040, CC-BY 4.0: 63 lettere cliniche in 10 lingue, italiano compreso. SOLO PROVA.
  meddocan      bigbio/meddocan, CC-BY 4.0: 1000 casi clinici spagnoli (divisione ufficiale).
  sparcling     Matt00n/SPARCLING-DE, Apache-2.0: 1019 lettere di dimissione tedesche, con esche non personali.
  parhaf        HealthDataHub/PARHAF-pseudo-annotated, CC-BY 4.0: 509 referti francesi scritti da medici.

Cio' che i corpora segnano ma il modello non deve cercare (date, eta', citta', titoli, professioni: le
gestiscono le regole di Clin o non identificano) finisce in meta.ignora: nella misura non conta ne' come
dato mancato ne' come errore.
"""
import json
import zlib
from pathlib import Path

C = Path(__file__).resolve().parent / "lavoro" / "corpora"

MAP = {
    # MultiGraSCCo
    "NAME_PATIENT": "person", "NAME_DOCTOR": "person", "NAME_RELATIVE": "person", "NAME_EXT": "person",
    "LOCATION_STREET": "address", "LOCATION_HOSPITAL": "healthcare_facility", "ID": "medical_record_number",
    "CONTACT_PHONE": "phone_number", "CONTACT_FAX": "phone_number", "CONTACT_EMAIL": "email",
    # MEDDOCAN
    "NOMBRE_SUJETO_ASISTENCIA": "person", "NOMBRE_PERSONAL_SANITARIO": "person", "CALLE": "address",
    "ID_SUJETO_ASISTENCIA": "medical_record_number", "ID_CONTACTO_ASISTENCIAL": "medical_record_number",
    "ID_ASEGURAMIENTO": "national_id_number", "ID_TITULACION_PERSONAL_SANITARIO": "document_number",
    "CORREO_ELECTRONICO": "email", "NUMERO_TELEFONO": "phone_number", "NUMERO_FAX": "phone_number",
    "HOSPITAL": "healthcare_facility", "CENTRO_SALUD": "healthcare_facility",
    # SPARCLING-DE
    "STAFF_NAME": "person", "PATIENT_NAME": "person", "RELATIVE_NAME": "person", "OTHER_PERSON_NAME": "person",
    "INSTITUTION": "healthcare_facility", "ADDRESS": "address", "DATE_BIRTH": "date_of_birth",
    "PHONE": "phone_number", "FAX": "phone_number", "EMAIL": "email", "ID_CASE": "medical_record_number",
    "ID_PATIENT": "medical_record_number", "ID_OTHER": "medical_record_number", "ID_INSURANCE": "national_id_number",
    # PARHAF
    "LAST_NAME": "person", "FIRST_NAME": "person", "PATIENT_BIRTHDATE": "date_of_birth", "PHONE_NUMBER": "phone_number",
}


def example(text, spans, source, negatives=(), train=False):
    """spans: (inizio, fine, etichetta del corpus)."""
    ents, skip = {}, []
    if train:
        spans = joined(text, spans)
    for s, e, lab in sorted(spans):
        if lab in MAP:
            ents.setdefault(MAP[lab], []).append({"text": text[s:e], "start": s, "end": e})
        else:
            skip.append([s, e])
    return {"input": text, "output": {"entities": ents},
            "meta": {"fonte": source, "ignora": skip, "negativi": [text[s:e] for s, e in negatives]}}


PLACE = {"ZIP", "CITY", "LOCATION_ZIP", "LOCATION_CITY"}


def joined(text, spans):
    """
    Per l'addestramento, stesse convenzioni della fabbrica: nome e cognome attaccati sono una persona sola,
    via + CAP + citta' attaccati un indirizzo solo (i corpora li segnano a pezzi).
    """
    out = []
    for s, e, lab in sorted(spans):
        kind = MAP.get(lab) or ("address" if lab in PLACE else None)
        if out and out[-1][3] == kind and kind in ("person", "address") and len(text[out[-1][1]:s]) <= 3 \
                and not text[out[-1][1]:s].strip(" ,\n"):
            if lab in PLACE and out[-1][2] in PLACE:
                out[-1][2] = lab                       # CAP + citta' da soli: restano un luogo, non un indirizzo
            else:
                out[-1][2] = out[-1][2] if out[-1][2] in MAP else lab
            out[-1][1] = e
        else:
            out.append([s, e, lab, kind])
    return [(s, e, lab) for s, e, lab, _ in out]


def pieces(ex, size=1200):
    """Documenti lunghi a pezzi di righe intere, senza tagliare un dato."""
    text = ex["input"]
    ents = sorted((v["start"], v["end"], lab) for lab, vals in ex["output"]["entities"].items() for v in vals)
    start = 0
    while start < len(text):
        end = len(text) if len(text) - start <= size else (text.rfind("\n", start + size // 2, start + size) + 1 or start + size)
        for s, e, _ in ents:
            if s < end < e:
                end = e
        chunk = {}
        for s, e, lab in ents:
            if start <= s and e <= end:
                chunk.setdefault(lab, []).append({"text": text[s:e], "start": s - start, "end": e - start})
        if text[start:end].strip():
            yield {"input": text[start:end], "output": {"entities": chunk}, "meta": {"fonte": ex["meta"]["fonte"]}}
        start = end


def multigrascco():
    for f in sorted((C / "multigrascco" / "MultiGraSCCo_v2").glob("*_PHI.json")):
        lang = f.name.split("_")[0].lower()
        for d in json.loads(f.read_text(encoding="utf-8")):
            yield "mgrascco_it" if lang == "italian" else "mgrascco_altre", example(
                d["text"], [(a["start"], a["end"], a["type"]) for a in d["entities"]], "multigrascco/" + lang)


def meddocan():
    import pandas as pd
    for split in ("train", "validation", "test"):
        for _, r in pd.read_parquet(C / "meddocan" / f"{split}.parquet").iterrows():
            spans = [(int(o[0]), int(o[1]), a["type"]) for a in r["text_bound_annotations"] for o in a["offsets"]]
            yield "meddocan" if split == "test" else "train", example(r["text"], spans, "meddocan", train=split != "test")


def sparcling():
    for line in open(C / "sparcling" / "dataset.jsonl", encoding="utf-8"):
        d = json.loads(line)
        test = zlib.crc32(d["doc_id"].encode()) % 100 < 15      # 15% di prova, sempre gli stessi documenti
        yield "sparcling" if test else "train", example(
            d["text"], [(s["start"], s["end"], s["label"]) for s in d["spans"]], "sparcling",
            [(n["start"], n["end"]) for n in d["negatives"]], train=not test)


def parhaf():
    import pandas as pd
    for split in ("train", "dev"):
        spans = pd.read_parquet(C / "parhaf" / f"spans_{split}.parquet")
        by = {k: g for k, g in spans.groupby("report")}
        for _, r in pd.read_parquet(C / "parhaf" / f"document_metadata_{split}.parquet").iterrows():
            g = by.get(r["report"])
            sp = [] if g is None else [(int(b), int(e), c) for b, e, c in zip(g["begin"], g["end"], g["attribute_Categorie"])]
            yield "parhaf" if split == "dev" else "train", example(r["full_text"], sp, "parhaf", train=split != "dev")


def main():
    out, bad = {}, 0
    for corpus in (multigrascco, meddocan, sparcling, parhaf):
        for name, ex in corpus():
            if any(v["text"] != ex["input"][v["start"]:v["end"]] or not v["text"].strip()
                   for vals in ex["output"]["entities"].values() for v in vals):
                bad += 1            # posizioni che non tornano: fuori
                continue
            out.setdefault(name, []).append(ex)
    assert not {r["input"] for r in out["train"]} & {r["input"] for k, v in out.items() if k != "train" for r in v}, \
        "un documento di prova e' anche nell'addestramento"
    out["train"] = [p for r in out["train"] for p in pieces(r)]
    for name, rows in out.items():
        path = C / ("train.jsonl" if name == "train" else f"test_{name}.jsonl")
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        n = sum(len(v) for r in rows for v in r["output"]["entities"].values())
        print(f"{path.name:<26} {len(rows):>5} documenti  {n:>6} dati")
    print("scartati per posizioni errate:", bad)
    mix(out["train"])


def mix(rows, per_corpus=800, factory=(900, 300), dev=150):
    """
    Miscela per l'addestramento: parti uguali dei tre corpora, piu' un quarto di documenti della fabbrica
    (italiano e tutti i tipi di dato, perche' il modello non dimentichi cio' che i corpora non hanno).
    """
    import itertools
    import random
    rnd = random.Random(7)
    by = {}
    for r in rows:
        by.setdefault(r["meta"]["fonte"], []).append(r)
    train, held = [], []
    for group in by.values():
        rnd.shuffle(group)
        train += group[:per_corpus]
        held += group[per_corpus:per_corpus + dev // len(by)]
    work = C.parent
    for name, n in zip(("train_testo.jsonl", "train_file.jsonl"), factory):
        with open(work / name, encoding="utf-8") as fh:
            train += [json.loads(l) for l in itertools.islice(fh, n)]
    with open(work / "dev.jsonl", encoding="utf-8") as fh:
        held += [json.loads(l) for l in itertools.islice(fh, dev)]
    rnd.shuffle(train)
    for name, part in (("miscela.jsonl", train), ("miscela_dev.jsonl", held)):
        (C / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part), encoding="utf-8")
        print(f"{name:<26} {len(part):>5} esempi")


if __name__ == "__main__":
    main()
