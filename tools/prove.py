"""
Tutti i test, senza toccare il servizio vero: con accesso.json compilato Clin chiede l'account, e i test lavorano da soli.
Si fa una copia del progetto, li' si toglie l'indirizzo del servizio (anche dall'estensione gia' compilata) e si prova quella.

    python3 tools/prove.py                  # unittest
    python3 tools/prove.py --browser        # anche le prove in Chromium (prima: extension/build.py)
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
BROWSER = ("prova_accesso", "prova_registrazione", "prova_barra", "prova_estensione", "prova_cruscotto", "prova_insegna", "prova_approva")


def main(a: list) -> int:
    with tempfile.TemporaryDirectory(prefix="clin-prove-") as tmp:
        copia = Path(tmp) / "clin"
        if subprocess.run(["cp", "-Rc", str(RADICE), str(copia)], capture_output=True).returncode:      # istantanea su APFS
            shutil.rmtree(copia, ignore_errors=True)
            shutil.copytree(RADICE, copia, symlinks=True)
        for f in ("accesso.json", "extension/dist/accesso.json", "web/dist/accesso.json"):
            if (copia / f).exists():
                (copia / f).write_text(json.dumps({"servizio": "", "chiave": ""}))
        male = []
        prove = [["-W", "ignore", "-m", "unittest", "discover", "-s", "tests"]]
        if "--browser" in a:
            prove += [[f"tools/{p}.py", str(Path(tmp) / "foto")] for p in BROWSER]
        for p in prove:
            print("\n==", " ".join(p), flush=True)
            if subprocess.run([sys.executable, *p], cwd=copia).returncode:
                male.append(p[0] if p[0].startswith("tools") else "unittest")
    print("\nFallite: " + ", ".join(male) if male else "\nTutto a posto.")
    return bool(male)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
