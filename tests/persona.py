"""Nei test, la persona che controlla le copie e dice ok. Nessuna finestra si apre (CLIN_FINESTRA=0)."""
import os
import sys
from pathlib import Path

os.environ["CLIN_FINESTRA"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clin_approva  # noqa: E402


def approva_tutto(ok: bool = True) -> int:
    import tempfile
    import clin
    # mai sulla coda vera: i test danno ok solo dentro una cartella temporanea
    assert Path(clin.MAP_DIR).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()), "cartella dati non di prova"
    attese = [v for v in clin_approva.voci() if v["stato"] == "attesa"]
    for v in attese:
        clin_approva.decidi(v["id"], clin_approva.impronta(v["file"]), ok)
    return len(attese)


def crea(args: dict) -> str:
    """tool_crea_copie_anonime, poi l'ok a tutte le copie."""
    import clin_mcp
    out = clin_mcp.tool_crea_copie_anonime(args)
    approva_tutto()
    return out


if __name__ == "__main__":      # per le prove in tools/: ok a tutto, nella cartella dati di CLIN_DATI
    approva_tutto()
