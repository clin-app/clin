"""Cartelle abilitate (clin_cartelle.py): protezione, documenti preparati da soli, stato di ogni file, menu del Finder."""
import contextlib
import hashlib
import io
import json
import os
import plistlib
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
os.environ["CLIN_LLM"] = "0"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import persona  # noqa: E402

import clin  # noqa: E402
import clin_cartelle as cc  # noqa: E402
import clin_guard  # noqa: E402
import clin_settings  # noqa: E402

REFERTO = "Paziente: {}, nato il 02/03/1961, CF RSSMRA85T10A562S. Esame TC-2024: frattura di femore.\n"


class TestCartelle(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        dati = self.dir / "dati-di-prova"
        self.c = self.dir / "Referti"
        (self.c / "Rossi Mario").mkdir(parents=True)
        self.scrivi("vecchio.txt")
        self.launchctl = mock.Mock(return_value=True)
        self.sistema = mock.Mock(return_value=mock.Mock(returncode=0))
        self.avvisi = []
        for target, nome, val in ((clin, "MAP_DIR", dati), (clin, "MAP_FILE", dati / "tabella.json"), (clin_settings, "DATA_DIR", dati),
                                  (clin_settings, "PATH", dati / "impostazioni.json"), (clin_guard, "READS_DIR", dati / "letture"),
                                  (cc, "FERMO", 0), (cc, "_launchctl", self.launchctl), (cc, "_sistema", self.sistema), (clin, "notify", self.avvisi.append),
                                  (cc.platform, "system", lambda: "Darwin")):
            p = mock.patch.object(target, nome, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"HOME": str(self.dir / "casa")})      # menu e servizio: mai quelli veri
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("CLIN_DATI", None)
        os.environ.pop("CLIN_CARTELLE", None)
        import anonymize_engine
        self.addCleanup(setattr, anonymize_engine, "DATE_SHIFT", None)

    def scrivi(self, nome, testo=None):
        f = self.c / nome
        f.write_text(testo or REFERTO.format("ROSSI MARIO"), encoding="utf-8")
        return f

    def copie(self):
        return sorted(f for f in (self.c / "Clin_anonimizzati").rglob("*") if f.is_file() and not f.name.startswith("."))

    def conta(self):
        return {k: len(v) for k, v in cc.esamina(self.c).items() if v}

    def guardia(self, tool, ti, cwd=None, evento="PreToolUse", **altro):
        buf = io.StringIO()
        dati = {"hook_event_name": evento, "tool_name": tool, "cwd": str(cwd or self.dir), "tool_input": ti, **altro}
        with contextlib.redirect_stdout(buf), mock.patch("sys.stdin", io.StringIO(json.dumps(dati))):
            clin_guard.main()
        out = json.loads(buf.getvalue() or "{}")
        return out.get("decision") or out.get("hookSpecificOutput", {}).get("permissionDecision", "passa")

    def test_dal_file_nuovo_alla_copia_approvata(self):
        cc.abilita(self.c)
        nuovo = self.scrivi("Rossi Mario/nuovo.txt")
        originali = {f: f.read_bytes() for f in (nuovo, self.c / "vecchio.txt")}
        self.assertEqual(self.conta(), {"da_fare": 2})
        cc.aggiorna()
        self.assertEqual(self.conta(), {"attesa": 2})       # pronte, ma nessuna persona ha detto ok
        self.assertEqual(self.copie(), [])
        persona.approva_tutto()
        self.assertEqual(self.conta(), {"pronti": 2})
        self.assertNotIn("ROSSI", "".join(f.read_text() for f in self.copie()))
        self.assertEqual({f: f.read_bytes() for f in originali}, originali)
        # secondo giro: niente da rifare, nemmeno le copie; un documento cambiato torna a chiedere l'ok
        with mock.patch("clin_mcp.tool_crea_copie_anonime", side_effect=AssertionError("rielaborato")):
            cc.aggiorna()
        nuovo.write_text(REFERTO.format("ROSSI MARIO") + "Dimesso.\n", encoding="utf-8")
        self.assertEqual(self.conta(), {"pronti": 1, "da_fare": 1})
        cc.aggiorna()
        self.assertEqual(self.conta(), {"pronti": 1, "attesa": 1})
        self.assertEqual(len(self.copie()), 1)              # la copia vecchia non resta al posto della nuova

    def test_file_ancora_in_copia(self):
        cc.abilita(self.c)
        with mock.patch.object(cc, "FERMO", 60):
            cc.aggiorna()
        self.assertEqual(self.conta(), {"da_fare": 1})

    def test_non_pronto_si_vede_e_non_si_riprova_all_infinito(self):
        cc.abilita(self.c)
        (self.c / "rotto.pdf").write_bytes(b"non e' un PDF")
        (self.c / "vecchio.xls").write_bytes(b"x")
        (self.c / "referto.html").write_text("x")
        cc.aggiorna()
        self.assertEqual(self.conta(), {"attesa": 1, "non_pronti": 2, "altri": 1})
        self.assertEqual(len(self.avvisi), 1)
        with mock.patch("clin_mcp.tool_crea_copie_anonime", side_effect=AssertionError("riprovato")):
            cc.aggiorna()
        self.assertEqual(len(self.avvisi), 1)
        self.assertNotIn("rotto", cc.riepilogo())           # a un programma solo i numeri
        self.assertIn("2 NON PRONTI", cc.riepilogo())
        self.assertIn("rotto.pdf", cc.riepilogo(nomi=True))
        self.assertIn(".html", cc.riepilogo())

    def test_un_errore_di_accesso_non_sembra_una_cartella_vuota(self):
        cc.abilita(self.c)
        with mock.patch.object(cc.os, "listdir", side_effect=PermissionError):
            cc.aggiorna()
            self.assertIn("Ferma: il Mac non permette", cc.riepilogo())
        import clin_accesso
        with mock.patch.object(clin_accesso, "richiedi", side_effect=clin_accesso.Accesso("serve l'account")):
            cc.aggiorna()
        self.assertIn("serve l'account", cc.riepilogo())
        self.assertEqual(self.conta(), {"da_fare": 1})
        cc.aggiorna()                                       # tornato l'accesso, riprende da sola
        self.assertNotIn("Ferma", cc.riepilogo())

    def test_i_file_dell_agente_non_chiedono_l_ok(self):
        cc.abilita(self.c)
        cc.aggiorna()
        dopo = time.time() + 5
        os.utime(self.scrivi("analisi.csv", "paziente,esito\nPAZ-0001,vivo\n"), (dopo, dopo))
        self.assertEqual(self.conta(), {"attesa": 1})

    def test_abilitare_disabilitare(self):
        self.assertIn("abilitata", cc.abilita(self.c))
        self.assertTrue((self.c / ".clin-protetto").is_file())
        self.assertIn("già compresa", cc.abilita(self.c / "Rossi Mario"))
        with self.assertRaises(ValueError):                 # dalla sottocartella non si spegne tutta la cartella
            cc.disabilita(self.c / "Rossi Mario")
        for no in (Path(os.environ["HOME"]).parent, Path("/"), clin_settings.DATA_DIR, self.c / "vecchio.txt"):
            with self.assertRaises(ValueError, msg=no):
                cc.abilita(no)
        cc.aggiorna()
        persona.approva_tutto()
        cc.disabilita(self.c)
        self.assertEqual(cc.abilitate(), [])
        self.assertFalse((self.c / ".clin-protetto").exists())
        self.assertFalse(cc._plist().exists())
        self.assertEqual(len(self.copie()), 1)
        # la cartella piu' grande prende il posto di quella che contiene
        cc.abilita(self.c / "Rossi Mario")
        cc.abilita(self.c)
        self.assertEqual(cc.abilitate(), [self.c])
        # /clin off toglie anche dall'elenco
        with contextlib.redirect_stdout(io.StringIO()):
            clin.main(["disattiva", str(self.c)])
        self.assertEqual(cc.abilitate(), [])

    def test_servizio_e_menu_del_finder(self):
        cc.installa()
        app = Path(os.environ["HOME"]) / "Applications" / "Clin nel Finder.app"
        menu = app / "Contents" / "PlugIns" / "Clin.appex"
        info = [plistlib.loads((p / "Contents" / "Info.plist").read_bytes()) for p in (app, menu)]
        self.assertEqual(info[0]["ClinProgramma"][-1], str(ROOT / "clin.py"))
        self.assertEqual(info[1]["ClinElenco"], str(cc._file().resolve()))
        self.assertTrue(info[1]["CFBundleIdentifier"].startswith(info[0]["CFBundleIdentifier"] + "."))
        for p in (app, menu):
            self.assertTrue((p / "Contents" / "Resources" / "clin.icns").is_file())
        self.assertTrue(os.access(menu / "Contents" / "MacOS" / "Clin", os.X_OK))
        self.assertFalse([c for c in self.sistema.call_args_list if "-e" in c.args])      # l'interruttore lo accende la persona
        self.assertFalse(cc._plist().exists())              # nessuna cartella, nessun servizio
        cc.abilita(self.c)
        self.assertEqual(plistlib.loads(cc._plist().read_bytes())["ProgramArguments"][-2:], ["cartelle", "aggiorna"])
        cc.rimuovi()
        self.assertFalse(app.exists())
        self.sistema.return_value.returncode = 1            # firma rifiutata: niente app a meta'
        with self.assertRaises(ValueError):
            cc.installa()
        self.assertFalse(app.exists())
        self.assertFalse(cc._plist().exists())
        self.assertTrue((self.c / ".clin-protetto").is_file())

    def test_eseguibile_del_finder_aggiornato(self):
        """assets/clin-finder viene da finder/clin_finder.m com'e' adesso: se no, sh finder/compila.sh."""
        impronta = hashlib.sha256((ROOT / "finder" / "clin_finder.m").read_bytes()).hexdigest()
        self.assertEqual((ROOT / "assets" / "clin-finder").read_bytes().count(f"clin-sorgente:{impronta}".encode()), 2)

    def test_letture_dirette_fermate(self):
        """Documenti arrivati dopo l'attivazione, da dentro e da fuori la cartella."""
        cc.abilita(self.c)
        self.scrivi("dopo.txt")                             # «TC-2024» somiglia a un codice, ma non e' un file dell'agente
        self.scrivi("dopo.csv", "Paziente,Codice\nROSSI MARIO,ID-0007\n")
        self.assertEqual(self.guardia("Read", {"file_path": str(self.c / "dopo.txt")}), "deny")
        persona.approva_tutto()
        self.assertEqual(self.guardia("Read", {"file_path": str(self.c / "dopo.txt")}), "allow")
        for cmd in ("cat dopo.txt", "cat dopo.csv", 'cat "$(ls)"', "cat `ls`", "cat {dopo,vecchio}.txt", "cp -R . /tmp/x", "tar cf /tmp/a.tar .",
                    "cd 'Rossi Mario' && cat ../dopo.txt"):
            self.assertEqual(self.guardia("Bash", {"command": cmd}, self.c), "deny", cmd)
        for cmd in ("cat Referti/dopo.txt", "cd Referti && cat dopo.txt", "(cd Referti; cat dopo.txt)", "bash -c 'cd Referti && cat dopo.txt'",
                    "cp -R Referti /tmp/x", "zip -r a.zip Referti", "grep -r femore .", "rg femore", "ls -R", "find . -type f",
                    f"python3 -c \"print(open('{self.c}/dopo.txt').read())\"", f"{ROOT / 'clin.py'} cartelle disabilita {self.c}"):
            self.assertEqual(self.guardia("Bash", {"command": cmd}), "deny", cmd)
        self.assertEqual(self.guardia("Monitor", {"command": "tail -f Referti/dopo.txt"}), "deny")
        self.assertEqual(self.guardia("Grep", {"pattern": "femore"}), "deny")
        self.assertEqual(self.guardia("Glob", {"pattern": "**/*"}), "deny")
        self.assertEqual(self.guardia(None, {}, evento="UserPromptSubmit", prompt="riassumi @Referti/dopo.txt"), "block")
        for tool, ti in (("Bash", {"command": "ls"}), ("Bash", {"command": "echo ciao"}), ("Grep", {"pattern": "x", "glob": "*.py"}),
                         ("Glob", {"pattern": "**/*.py"}), ("Bash", {"command": "cp /tmp/a.txt /tmp/b.txt"})):
            self.assertEqual(self.guardia(tool, ti), "passa", ti)
        self.assertEqual(self.guardia("Bash", {"command": "cp Clin_anonimizzati/a.csv ."}, self.c), "passa")


if __name__ == "__main__":
    unittest.main()
