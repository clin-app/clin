"""
Rende obbligatorio l'account nelle copie di Clin che si compilano da qui in poi.

    python3 tools/attiva.py https://clin.esempio.it     # legge la chiave pubblica dal servizio e scrive accesso.json
    python3 tools/attiva.py --spegni                    # torna alle copie senza account

Dopo: compilare e pubblicare app web, estensione e plugin (tools/pubblica.py). Non tocca le copie gia' installate.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "accesso.json"


def main(a: list) -> int:
    if a == ["--spegni"]:
        servizio = chiave = ""
    elif len(a) == 1 and re.fullmatch(r"https://[\w.\-]+(?::\d+)?/?", a[0]):
        servizio = a[0].rstrip("/")
        with urllib.request.urlopen(servizio + "/v1/chiave", timeout=20) as r:
            chiave = json.load(r)["chiave"]
        if not re.fullmatch(r"[\w\-]{80,100}", chiave):      # punto P-256 non compresso: 65 byte
            raise SystemExit("Il servizio non ha risposto con una chiave valida.")
    else:
        print(__doc__)
        return 2
    FILE.write_text(json.dumps({"servizio": servizio, "chiave": chiave}) + "\n", encoding="utf-8")
    print(f"accesso.json: {servizio or 'account non richiesto'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
