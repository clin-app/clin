"""
Clin - adattamento di CLINER alle cartelle di un ospedale, sul computer dell'ospedale.

Parte dal modello gia' installato (non scarica altri pesi): dai file ONNX ricostruisce i pesi, riallena solo gli
ultimi strati sulle cartelle di esempio e salva un file con i soli strati cambiati. clin_ner.py lo sovrappone
a CLINER quando lo carica; tolto il file, si torna all'originale.

* Nessuna rete durante l'addestramento; i testi passano al processo dallo standard input, mai da un file.
* Nei testi usati per imparare nomi, numeri, codici e indirizzi sono sostituiti con altri inventati: il modello
  impara la forma dei moduli, non le persone.
* Insieme alle cartelle dell'ospedale rivede documenti inventati di ogni genere (assets/generali.jsonl.gz), e alla
  fine si controlla su altri documenti inventati che non sia peggiorato nel resto.

Ambiente separato in ~/.clin/adatta (torch, transformers, onnx), creato da `clin ospedale prepara`.
Con CLIN_ADATTA_PYTHON si indica un Python che ha gia' quei pacchetti.
"""
from __future__ import annotations

import gzip
import json
import os
import random
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import clin_ner

PACKAGES = ["torch>=2.2", "transformers>=4.50,<6", "onnx>=1.16", *clin_ner.PACKAGES]
GENERALI = Path(__file__).resolve().parent / "assets" / "generali.jsonl.gz"
STRATI = 3                 # ultimi strati dell'encoder riallenati (su 12): il resto resta quello di CLINER
VARIANTI = 12              # quante volte si rilegge ogni cartella, ogni volta con nomi e codici diversi
MAX_PEZZI = 1500           # i passaggi intermedi restano in memoria: circa 0,6 MB l'uno


# --------------------------------------------------------------------------- lato Clin
def env_python() -> Path:
    scelto = os.environ.get("CLIN_ADATTA_PYTHON")
    return Path(scelto).expanduser() if scelto else clin_ner.data_dir() / "adatta" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def pronto() -> str:
    """"" se si puo' partire, altrimenti cosa manca, in parole semplici."""
    if clin_ner.cliner_dir() is None:
        return "Serve CLINER: installarlo con «clin ner installa»."
    if not env_python().exists():
        return "Serve il pacchetto per l’adattamento (circa 1 GB, una volta sola)."
    return ""


def prepara(avanza=lambda riga: None) -> None:
    env = clin_ner.data_dir() / "adatta"
    env.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not env_python().exists():
        subprocess.run([sys.executable, "-m", "venv", str(env)], check=True)
    avanza("Scarico il pacchetto per l’adattamento…")
    # su Linux il pacchetto normale porta con se' diversi GB per le schede grafiche: qui basta quello per processore
    indice = ["--extra-index-url", "https://download.pytorch.org/whl/cpu"] if sys.platform.startswith("linux") else []
    subprocess.run([str(env_python()), "-m", "pip", "install", "-q", "--disable-pip-version-check", *indice, *PACKAGES], check=True)


def esegui(esempi: List[dict], uscita: Path, avanza=lambda fase, quota: None, annullato=lambda: False, partenza: Optional[Path] = None) -> Dict[str, Any]:
    """Addestra sugli `esempi` controllati ({"testo", "dati": [[inizio, fine, tipo]]}) e scrive `uscita`, solo se non peggiora
    sugli altri documenti (esito["tenuto"]). `partenza`: un adattamento gia' fatto, da cui continuare."""
    from clin_ospedale import TIPI
    manca = pronto()
    if manca:
        raise ValueError(manca)
    lavoro = {"modello": str(clin_ner.cliner_dir()), "uscita": str(uscita), "partenza": str(partenza or ""),
              "esempi": [{"testo": e["testo"], "dati": [[s, f, TIPI[t][1]] for s, f, t in e["dati"]]} for e in esempi]}
    uscita.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    proc = subprocess.Popen([str(env_python()), str(Path(__file__).resolve()), "addestra"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                            env={**os.environ, "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "PYTORCH_ENABLE_MPS_FALLBACK": "1"})
    errori: List[str] = []
    lettore = threading.Thread(target=lambda: errori.extend(proc.stderr), daemon=True)
    lettore.start()
    esito = None
    try:
        proc.stdin.write(json.dumps(lavoro, ensure_ascii=False))
        proc.stdin.close()
        for riga in proc.stdout:
            if annullato():
                raise InterruptedError("Adattamento interrotto.")
            if riga.startswith("{"):
                m = json.loads(riga)
                if "esito" in m:
                    esito = m["esito"]
                else:
                    avanza(m["fase"], m["quota"])
        proc.wait()
        lettore.join(2)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    if esito is None:
        # mai il testo intero dell'errore: potrebbe citare una cartella
        raise RuntimeError("Adattamento non riuscito: " + (errori[-1].split(":")[0].strip() if errori else f"codice {proc.returncode}"))
    return esito


# --------------------------------------------------------------------------- preparazione dei testi
def generali() -> List[dict]:
    with gzip.open(GENERALI, "rt", encoding="utf-8") as fh:
        return [json.loads(r) for r in fh]


def inventa(valore: str, etichetta: str, nomi: List[str], rng: random.Random) -> str:
    """Un dato con la stessa forma ma inventato: «ROSSI M.» -> «VITTANI K.», «AB/2291» -> «QF/7305»."""
    cifra = lambda m: str(rng.randint(0, 9))
    if etichetta == "healthcare_facility":          # il nome dell'ospedale non e' di un paziente, ed e' giusto impararlo
        return valore
    if etichetta == "date_of_birth":
        return re.sub(r"\d+", lambda m: str(rng.randint(1928, 2012)) if len(m.group()) == 4 else str(rng.randint(1, 12)).zfill(len(m.group())), valore)
    if etichetta in ("person", "address", "email"):
        def parola(m):
            p = m.group()
            if etichetta == "address" and (m.start() == 0 or len(p) < 4 or p.islower()):
                return p                            # «Via dei», «n.», provincia
            if etichetta == "email" and m.start() > valore.find("@"):
                return p
            if len(p) == 1:
                return rng.choice("ABCDEFGHILMNOPRSTVZ" if p.isupper() else "abcdefghilmnoprstvz")
            if etichetta == "person" and p.islower() and len(p) <= 3 and not valore.islower():
                return p                            # particelle
            nuovo = rng.choice(nomi)
            return nuovo.upper() if p.isupper() else nuovo.lower() if p.islower() else nuovo.capitalize()
        return re.sub(r"\d", cifra, re.sub(r"[^\W\d_]+", parola, valore))
    # codici: cifre e lettere maiuscole a caso; le parole minuscole («n.», «prot.») restano
    return re.sub(r"[A-Z]", lambda m: rng.choice("ABCDEFGHILMNOPQRSTUVZ"), re.sub(r"\d", cifra, valore))


def variante(testo: str, dati: List[list], nomi: List[str], rng: random.Random) -> Tuple[str, List[list]]:
    out, nuovi, fine, lungo = [], [], 0, 0
    stessi: Dict[Tuple[str, str], str] = {}         # lo stesso nome due volte nella cartella resta lo stesso
    for s, f, et in sorted(dati):
        if s < fine:
            continue
        v = stessi.setdefault((testo[s:f], et), inventa(testo[s:f], et, nomi, rng))
        out += [testo[fine:s], v]
        lungo += s - fine
        nuovi.append([lungo, lungo + len(v), et])
        lungo += len(v)
        fine = f
    return "".join(out) + testo[fine:], nuovi


def pezzi(testo: str, dati: List[list]) -> List[Tuple[str, List[list]]]:
    """Tratti lunghi come quelli che il servizio legge, senza tagliare un dato a meta'."""
    out, inizio = [], 0
    while inizio < len(testo):
        fine = min(len(testo), inizio + clin_ner.CHUNK)
        if fine < len(testo):
            taglio = max(testo.rfind("\n", inizio, fine), testo.rfind(" ", inizio, fine))
            fine = taglio if taglio > inizio + clin_ner.CHUNK // 2 else fine
            for s, f, _ in dati:
                if s < fine < f and s > inizio:
                    fine = s
        if testo[inizio:fine].strip():
            out.append((testo[inizio:fine], [[s - inizio, f - inizio, e] for s, f, e in dati if inizio <= s and f <= fine]))
        inizio = fine
    return out


# --------------------------------------------------------------------------- lato addestramento (ambiente separato)
class Rete:
    """CLINER in PyTorch, dai pesi del file ONNX. `origine` ricorda da quale voce del file viene ogni peso."""

    def __init__(self, cartella: Path, dispositivo: str):
        import numpy as np
        import onnx
        import torch
        from onnx import numpy_helper
        from transformers import DebertaV2Config, DebertaV2Model
        g = onnx.load(str(cartella / "model.onnx")).graph
        file = {i.name: numpy_helper.to_array(i) for i in g.initializer}
        conf = DebertaV2Config(hidden_size=768, num_hidden_layers=12, num_attention_heads=12, intermediate_size=3072, vocab_size=250112,
                               position_buckets=256, relative_attention=True, max_relative_positions=-1, pos_att_type=["p2c", "c2p"], share_att_key=True,
                               norm_rel_ebd="layer_norm", position_biased_input=False, layer_norm_eps=1e-7, pad_token_id=0, type_vocab_size=0)
        self.encoder = DebertaV2Model(conf)
        # nel file i pesi dei livelli lineari hanno un nome di servizio e sono trasposti: li si ritrova dal nodo che li usa
        uso = {x: n.name for n in g.node if n.op_type == "MatMul" for x in n.input if x in file}
        self.origine: Dict[str, Tuple[str, bool]] = {}
        stato = {}
        for nome in self.encoder.state_dict():
            pieno = "encoder." + nome
            if pieno in file:
                self.origine[nome] = (pieno, False)
        for voce, nodo in uso.items():
            if nodo.startswith("/encoder/"):
                self.origine[nodo.strip("/").removesuffix("/MatMul").replace("/", ".").removeprefix("encoder.") + ".weight"] = (voce, True)
        for nome, (voce, trasposto) in self.origine.items():
            stato[nome] = torch.from_numpy(np.array(file[voce].T if trasposto else file[voce]))
        e = "encoder.embeddings.word_embeddings.weight"
        stato["embeddings.word_embeddings.weight"] = torch.from_numpy(
            (file[e + "_quantized"].astype(np.float32) - float(file[e + "_zero_point"])) * np.float32(file[e + "_scale"]))
        self.encoder.load_state_dict(stato, strict=True, assign=True)
        # teste: nome nostro -> voce del file, tutte con i pesi come (ingresso, uscita)
        t, s = "_Transposed", "span_rep.span_rep_layer."
        voci = {f"{s}{p}.{n}.weight": f"{s}{p}.{n}.weight{t}" for p in ("project_start", "project_end") for n in (0, 3)}
        voci.update({f"count_pred.{n}.weight": f"count_pred.{n}.weight{t}" for n in (0, 2)})
        voci["gru.hh"] = f"count_embed.gru.weight_hh_l0{t}"
        per_nodo = {n: v for v, n in uso.items()}
        voci["gru.ih"] = per_nodo["/count_embed/gru/MatMul"]
        voci.update({f"projector.{n}.weight": per_nodo[f"/count_embed/projector/projector.{n}/MatMul"] for n in (0, 2)})
        self.teste = {k: torch.from_numpy(np.array(file[v])) for k, v in voci.items()}
        for k in [x for x in file if x.startswith((s, "count_pred.", "count_embed.")) and not x.endswith(t)]:
            self.teste[k.replace("count_embed.projector", "projector").replace("count_embed.gru.", "gru.")] = torch.from_numpy(np.array(file[k]))
        self.voci_teste = {k: voci[k] for k in voci if k.startswith("count_pred")} | {k: k for k in self.teste if k.startswith("count_pred") and k.endswith("bias")}
        self.teste["posizione"] = torch.from_numpy(np.array(next(v for k, v in file.items() if k.startswith("onnx::Expand")))).reshape(1, -1)
        self.encoder.eval().to(dispositivo)
        self.teste = {k: v.to(dispositivo) for k, v in self.teste.items()}
        for p in self.encoder.parameters():
            p.requires_grad_(False)
        self.dispositivo = dispositivo

    def sovrapponi(self, adattato: Path) -> None:
        """Riparte da un adattamento gia' fatto."""
        import numpy as np
        import torch
        with np.load(adattato) as f, torch.no_grad():
            pesi = self.encoder.state_dict()
            for nome, (voce, trasposto) in self.origine.items():
                if voce in f:
                    pesi[nome].copy_(torch.from_numpy((f[voce].T if trasposto else f[voce]).astype(np.float32)))
            for nome, voce in self.voci_teste.items():
                self.teste[nome].copy_(torch.from_numpy(f[voce].astype(np.float32)))

    def strati(self, h, primo: int, ultimo: int, posizioni=None, relative=None):
        import torch
        enc = self.encoder.encoder
        maschera = torch.ones((1, 1, h.shape[1], h.shape[1]), dtype=torch.long, device=h.device)
        posizioni = enc.get_rel_pos(h) if posizioni is None else posizioni
        relative = enc.get_rel_embedding() if relative is None else relative
        for strato in enc.layer[primo:ultimo]:
            h = strato(h, maschera, relative_pos=posizioni, rel_embeddings=relative)[0]
        return h

    def sotto(self, ids):
        """Uscita degli strati che non cambiano: si calcola una volta sola per testo."""
        return self.strati(self.encoder.embeddings(input_ids=ids, mask=ids.new_ones(ids.shape)), 0, 12 - STRATI)

    def sopra(self, h, parole, schema):
        """Punteggi (etichetta, parola, larghezza) e conteggio, prima della sigmoide. Gli stessi calcoli di tools/export_gliner2_onnx.py."""
        import torch
        w = self.teste
        h = self.strati(h, 12 - STRATI, 12)[0]
        p, q = h[parole], h[schema]
        conta = (q[:1] @ w["count_pred.0.weight"] + w["count_pred.0.bias"]).relu() @ w["count_pred.2.weight"] + w["count_pred.2.bias"]
        q = q[1:]
        ih = (w["posizione"] @ w["gru.ih"] + w["gru.bias_ih_l0"]).expand(len(q), -1).chunk(3, 1)
        hh = (q @ w["gru.hh"] + w["gru.bias_hh_l0"]).chunk(3, 1)
        r, z = torch.sigmoid(ih[0] + hh[0]), torch.sigmoid(ih[1] + hh[1])
        g = (1 - z) * torch.tanh(ih[2] + r * hh[2]) + z * q
        q = (torch.cat([g, q], 1) @ w["projector.0.weight"] + w["projector.0.bias"]).relu() @ w["projector.2.weight"] + w["projector.2.bias"]
        s, largo = "span_rep.span_rep_layer.", clin_ner.CLINER_WIDTH
        ramo = lambda x, n: ((x @ w[f"{s}{n}.0.weight"] + w[f"{s}{n}.0.bias"]).relu() @ w[f"{s}{n}.3.weight"] + w[f"{s}{n}.3.bias"]).relu()
        primo, ultimo = w[s + "out_project.0.weight"], w[s + "out_project.3.weight"]
        a = ramo(p, "project_start") @ primo[:, :768].T
        b = ramo(p, "project_end") @ primo[:, 768:].T
        b = torch.cat([b, b.new_zeros(largo - 1, b.shape[1])])
        i = torch.arange(len(p), device=p.device)[:, None] + torch.arange(largo, device=p.device)[None]
        nascosto = (a[:, None] + b[i] + w[s + "out_project.0.bias"]).relu()
        return (nascosto @ (q @ ultimo).T + q @ w[s + "out_project.3.bias"]).permute(2, 0, 1), conta[0]


def bersaglio(parole, dati: List[list]):
    """(punteggi voluti, dove contarli). I dati piu' lunghi di quanto CLINER veda in una volta non insegnano ne' si' ne' no."""
    import numpy as np
    largo = clin_ner.CLINER_WIDTH
    y = np.zeros((len(clin_ner.CLINER_LABELS), len(parole), largo), np.float32)
    conta = np.ones_like(y)
    for k in range(largo):
        conta[:, len(parole) - k:, k] = 0
    for s, f, et in dati:
        dentro = [i for i, (_, a, b) in enumerate(parole) if a < f and b > s]
        if not dentro:
            continue
        e = clin_ner.CLINER_LABELS.index(et)
        if len(dentro) <= largo:
            y[e, dentro[0], len(dentro) - 1] = 1
        else:
            conta[e, max(0, dentro[0] - largo):dentro[-1] + 1] = 0
    return y, conta


def qualita(rete: Rete, tokenizer, documenti: List[dict]) -> Tuple[float, float]:
    """(dati trovati, risposte giuste) su documenti con le soluzioni, con la stessa lettura dei punteggi del servizio."""
    import torch
    buoni = voluti = dati = 0
    with torch.no_grad():
        for d in documenti:
            for testo, attesi in pezzi(d["testo"], d["dati"]):
                parole, x = clin_ner.cliner_inputs(tokenizer, testo)
                x = {k: torch.from_numpy(v).to(rete.dispositivo) for k, v in x.items()}
                punti, conta = rete.sopra(rete.sotto(x["input_ids"]), x["text_positions"], x["schema_positions"])
                trovati = {(a, b) for _, a, b in clin_ner.cliner_decode(testo, parole, torch.sigmoid(punti).cpu().numpy(), conta.cpu().numpy())}
                attesi = {(s, f) for s, f, _ in attesi}
                buoni += len(trovati & attesi)
                voluti += len(attesi)
                dati += len(trovati)
    return buoni / max(1, voluti), buoni / max(1, dati)


def controlla_ricostruzione(rete: Rete, tokenizer, cartella: Path) -> float:
    """Scarto massimo fra il modello ricostruito e il file ONNX su un testo inventato."""
    import numpy as np
    import onnxruntime
    import torch
    sess = onnxruntime.InferenceSession(str(cartella / "model.onnx"), providers=["CPUExecutionProvider"])
    _, x = clin_ner.cliner_inputs(tokenizer, "Si dimette la sig.ra Ilaria Montanari, nata il 03/05/1961, residente in Via dei Tigli 14, 40121 Bologna, cartella n. 2024/118734.")
    punti, conta = sess.run(None, x)
    with torch.no_grad():
        t = {k: torch.from_numpy(v).to(rete.dispositivo) for k, v in x.items()}
        p, c = rete.sopra(rete.sotto(t["input_ids"]), t["text_positions"], t["schema_positions"])
    n = punti.shape[1]
    validi = np.array([[i + k < n for k in range(punti.shape[2])] for i in range(n)])
    return float(max(np.abs(torch.sigmoid(p).cpu().numpy() - punti)[:, validi].max(), np.abs(c.cpu().numpy() - conta).max() / 10))


def addestra(lavoro: dict, giri: int = 3, passo: float = 3e-5, seme: int = 7) -> dict:
    import numpy as np
    import torch
    from tokenizers import Tokenizer
    torch.manual_seed(seme)
    rng = random.Random(seme)
    di = lambda fase, quota: print(json.dumps({"fase": fase, "quota": round(quota, 3)}), flush=True)
    di("carica", 0)
    cartella = Path(lavoro["modello"])
    tokenizer = Tokenizer.from_file(str(cartella / "tokenizer.json"))
    rete = Rete(cartella, "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")
    scarto = controlla_ricostruzione(rete, tokenizer, cartella)
    if scarto > 0.02:
        raise SystemExit("Modello di partenza diverso da quello previsto")
    if lavoro.get("partenza"):
        rete.sovrapponi(Path(lavoro["partenza"]))
    tutti = generali()
    ripasso, controllo = tutti[:-100], tutti[-100:]
    prima = qualita(rete, tokenizer, controllo)

    nomi = sorted({p for d in tutti for s, f, e in d["dati"] if e == "person" for p in re.findall(r"[^\W\d_]{3,}", d["testo"][s:f])})
    lista: List[Tuple[str, Optional[List[list]]]] = []
    for e in lavoro["esempi"]:
        for _ in range(VARIANTI):
            lista += pezzi(*variante(e["testo"], e["dati"], nomi, rng))
    rng.shuffle(lista)
    # ripasso, perche' non dimentichi il resto: qui non ci sono soluzioni, il modello deve rispondere come rispondeva prima
    vecchi = [(t, None) for g in ripasso for t, _ in pezzi(g["testo"], g["dati"])]
    rng.shuffle(vecchi)
    lista = lista[:MAX_PEZZI - min(len(vecchi), MAX_PEZZI // 3)] + vecchi[:MAX_PEZZI // 3]

    pronti = []
    with torch.no_grad():
        for i, (testo, dati) in enumerate(lista):
            parole, x = clin_ner.cliner_inputs(tokenizer, testo)
            if not parole:
                continue
            y, conta = (torch.from_numpy(v) for v in bersaglio(parole, dati or []))
            h = rete.sotto(torch.from_numpy(x["input_ids"]).to(rete.dispositivo))
            p, q = torch.from_numpy(x["text_positions"]), torch.from_numpy(x["schema_positions"])
            quanti = torch.tensor(int(bool(dati)))
            if dati is None:
                y, quanti = (v.cpu() for v in rete.sopra(h, p.to(rete.dispositivo), q.to(rete.dispositivo)))
                y, quanti = torch.sigmoid(y), torch.softmax(quanti, 0)
            pronti.append((h.half().cpu(), p, q, y, conta, quanti))
            if i % 10 == 0:
                di("legge", i / len(lista))

    da_cambiare = {f"encoder.layer.{i}.{n}": p for i in range(12 - STRATI, 12) for n, p in rete.encoder.encoder.layer[i].named_parameters()}
    conteggio = {k: rete.teste[k] for k in rete.voci_teste}
    for p in (*da_cambiare.values(), *conteggio.values()):
        p.requires_grad_(True)
    ottimo = torch.optim.AdamW([*da_cambiare.values(), *conteggio.values()], lr=passo, weight_decay=0.01)
    gruppo, totale = 8, giri * len(pronti)
    fatti = 0
    for _ in range(giri):
        rng.shuffle(pronti)
        for h, parole, schema, y, conta, presenti in pronti:
            d = rete.dispositivo
            punti, quanti = rete.sopra(h.to(d).float(), parole.to(d), schema.to(d))
            perdita = torch.nn.functional.binary_cross_entropy_with_logits(punti, y.to(d), weight=conta.to(d), reduction="sum")
            perdita = perdita + torch.nn.functional.cross_entropy(quanti[None], presenti[None].to(d))
            (perdita / gruppo).backward()
            fatti += 1
            if fatti % gruppo == 0 or fatti == totale:
                quota = fatti / totale
                for g in ottimo.param_groups:        # parte piano e finisce piano
                    g["lr"] = passo * min(1, quota * 10) * (1 - 0.9 * quota)
                torch.nn.utils.clip_grad_norm_([*da_cambiare.values(), *conteggio.values()], 1.0)
                ottimo.step()
                ottimo.zero_grad()
                di("impara", quota)

    di("controlla", 0)
    dopo = qualita(rete, tokenizer, controllo)
    tenuto = dopo[0] >= prima[0] - 0.01 and dopo[1] >= prima[1] - 0.02
    if tenuto:
        pesi = {"base": np.int64((cartella / "model.onnx").stat().st_size)}
        for nome, p in da_cambiare.items():
            voce, trasposto = rete.origine["encoder." + nome.removeprefix("encoder.")]
            v = p.detach().cpu().numpy()
            pesi[voce] = (v.T if trasposto else v).astype(np.float16)
        for nome, voce in rete.voci_teste.items():
            pesi[voce] = conteggio[nome].detach().cpu().numpy().astype(np.float16)
        fd = os.open(lavoro["uscita"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            np.savez(fh, **pesi)
    return {"tenuto": tenuto, "prima": [round(v, 4) for v in prima], "dopo": [round(v, 4) for v in dopo], "testi": len(pronti), "scarto": round(scarto, 5)}


if __name__ == "__main__" and sys.argv[1:] == ["addestra"]:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"esito": addestra(json.load(sys.stdin))}), flush=True)
