"""
Addestramento di GLiNER2-PII sui dati della fabbrica (fabbrica.py, fabbrica_file.py).

    addestramento/lavoro/venv/bin/python addestramento/addestra.py --train lavoro/train.jsonl \
        --eval lavoro/dev.jsonl --uscita lavoro/run1 --epoche 2

Addestramento completo del modello (non solo adattatori): encoder con un passo piccolo, teste con uno piu'
grande, come raccomanda GLiNER2. Salva il modello migliore sulla perdita di validazione.
"""
import argparse
import json
import os

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from gliner2 import GLiNER2  # noqa: E402
from gliner2.training.config import TrainingConfig  # noqa: E402
from gliner2.training.trainer import ExtractorTrainer  # noqa: E402
import torch  # noqa: E402


class Trainer(ExtractorTrainer):
    """GLiNER2 sceglie la GPU solo se e' NVIDIA: sul Mac userebbe la CPU. Qui l'acceleratore Apple (MPS)."""

    def _setup_device(self):
        if torch.backends.mps.is_available():
            self.device = torch.device("mps")
            self.is_distributed = False
            self.model.to(self.device)
        else:
            super()._setup_device()

BASE = "fastino/gliner2-privacy-filter-PII-multi"


def load(path, limit=-1):
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            r.pop("meta", None)
            rows.append(r)
            if 0 < limit <= len(rows):
                break
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="+", required=True)
    ap.add_argument("--eval", required=True)
    ap.add_argument("--uscita", required=True)
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--epoche", type=float, default=2)
    ap.add_argument("--passi", type=int, default=-1, help="solo per le prove di velocita'")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--accumulo", type=int, default=2)
    ap.add_argument("--lr-encoder", type=float, default=1e-5)
    ap.add_argument("--lr-teste", type=float, default=1e-4)
    ap.add_argument("--max-eval", type=int, default=1500)
    ap.add_argument("--ogni", type=int, default=2000, help="valutazione e salvataggio ogni N passi")
    ap.add_argument("--lora", action="store_true", help="solo adattatori LoRA (molto piu' leggero)")
    ap.add_argument("--cpu", action="store_true", help="niente acceleratore Apple")
    a = ap.parse_args()

    model = GLiNER2.from_pretrained(a.base)
    train = [r for p in a.train for r in load(p)]
    dev = load(a.eval, a.max_eval)
    cfg = TrainingConfig(
        output_dir=a.uscita, experiment_name="clin-pii", num_epochs=max(1, int(round(a.epoche))),
        max_steps=a.passi, batch_size=a.batch, eval_batch_size=16, gradient_accumulation_steps=a.accumulo,
        encoder_lr=a.lr_encoder, task_lr=a.lr_teste, warmup_ratio=0.05, scheduler_type="cosine",
        eval_strategy="steps", eval_steps=a.ogni, save_total_limit=2, save_best=True, logging_steps=50,
        num_workers=0, pin_memory=False, fp16=False, bf16=False, seed=7,
        use_lora=a.lora, lora_r=16, lora_alpha=32,
    )
    if a.cpu:
        Trainer._setup_device = ExtractorTrainer._setup_device
    trainer = Trainer(model, cfg)
    summary = trainer.train(train_data=train, eval_data=dev)
    print(json.dumps({k: v for k, v in summary.items() if not isinstance(v, (list, dict))}, default=str))


if __name__ == "__main__":
    main()
