"""Email (.msg, .eml), vecchi Word (.doc), .rtf e TIFF: lettura e pseudonimizzazione. Dati inventati."""
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CLIN_LLM"] = "0"
os.environ["CLIN_FINESTRA"] = "0"

import clin_formati
import clin_ocr
from anonymize_engine import process_batch_files
from clin_text import anonymize_file

LETTER = ("Si dimette il paziente Mario Rossi, nato il 10/12/1955, codice fiscale RSSMRA55T10A271K.\n"
          "Diagnosi: NSTEMI. Terapia: ASA 100 mg.")


def ole(streams):
    """Contenitore OLE2 minimo: {percorso: contenuto}. Tutti i flussi nei settori normali (cutoff 0)."""
    dirs = [["Root Entry", 5, None, b""]]
    for path, data in streams.items():
        parent = 0
        *folders, name = path.split("/")
        for f in folders:
            hit = next((i for i, d in enumerate(dirs) if d[0] == f and d[2] == parent), None)
            if hit is None:
                dirs.append([f, 1, parent, b""])
                hit = len(dirs) - 1
            parent = hit
        dirs.append([name, 2, parent, data])
    sectors, fat = [], []

    def store(data):
        if not data:
            return 0xFFFFFFFE
        first = len(sectors)
        parts = [data[i:i + 512].ljust(512, b"\0") for i in range(0, len(data), 512)]
        for k, part in enumerate(parts):
            sectors.append(part)
            fat.append(first + k + 1 if k + 1 < len(parts) else 0xFFFFFFFE)
        return first
    starts = [store(d[3]) for d in dirs]
    raw = b""
    for i, (name, kind, parent, data) in enumerate(dirs):
        kids = [k for k, d in enumerate(dirs) if d[2] == i]
        twins = [k for k, d in enumerate(dirs) if d[2] == parent and k > i] if parent is not None else []
        n = name.encode("utf-16-le")
        raw += (n.ljust(64, b"\0") + struct.pack("<HBB", len(n) + 2, kind, 1)
                + struct.pack("<III", 0xFFFFFFFF, twins[0] if twins else 0xFFFFFFFF, kids[0] if kids else 0xFFFFFFFF)
                + b"\0" * 36 + struct.pack("<III", starts[i], len(data), 0))
    dir_at = store(raw)
    fat_at = len(sectors)
    fat.append(0xFFFFFFFD)
    assert len(fat) <= 128
    sectors.append(struct.pack("<128I", *(fat + [0xFFFFFFFF] * (128 - len(fat)))))
    head = (clin_formati._OLE_MAGIC + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 6
            + struct.pack("<IIIIIIIIII", 0, 1, dir_at, 0, 0, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0, fat_at)
            + b"\xff" * 4 * 108)
    return head + b"".join(sectors)


def u16(s):
    return s.encode("utf-16-le")


class Formati(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        import anonymize_engine   # segnaposto dell'app, qualunque test sia girato prima
        anonymize_engine.DATE_SHIFT = None

    def write(self, name, data):
        p = self.dir / name
        p.write_bytes(data)
        return p

    def check(self, path):
        text = anonymize_file(path).text
        for secret in ("Rossi", "10/12/1955", "RSSMRA55T10A271K"):
            self.assertNotIn(secret, text)
        self.assertIn("NSTEMI", text)
        self.assertRegex(text, r"\[(PAZIENTE|PERSONA)_1\]")
        return text

    def msg(self, body):
        props = struct.pack("<IIQ", 0x00390040, 6, 134000000000000000)
        return ole({"__substg1.0_0037001F": u16("Dimissione Mario Rossi"), "__substg1.0_0C1A001F": u16("Anna Bianchi"),
                    "__substg1.0_0C1F001F": u16("anna.bianchi@example.org"), **body,
                    "__properties_version1.0": b"\0" * 32 + props,
                    "__recip_version1.0_#00000000/__substg1.0_3001001F": u16("Paolo Neri"),
                    "__recip_version1.0_#00000000/__substg1.0_39FE001F": u16("p.neri@example.org"),
                    "__recip_version1.0_#00000000/__properties_version1.0":
                        b"\0" * 8 + struct.pack("<IIQ", 0x0C150003, 6, 1),
                    "__attach_version1.0_#00000000/__substg1.0_3707001F": u16("ecg_rossi.pdf")})

    def test_msg(self):
        p = self.write("posta.msg", self.msg({"__substg1.0_1000001F": u16(LETTER)}))
        raw = clin_formati.read_text(p)
        self.assertIn("Mittente: Anna Bianchi <anna.bianchi@example.org>", raw)
        self.assertIn("Destinatario: Paolo Neri <p.neri@example.org>", raw)
        self.assertIn("Inviata: ", raw)
        self.assertIn("Allegati non letti: 1 (pdf)", raw)
        self.assertNotIn("ecg_rossi", raw)          # il nome dell'allegato non entra nel testo
        text = self.check(p)
        for secret in ("Bianchi", "example.org", "Neri"):
            self.assertNotIn(secret, text)

    def test_msg_html_e_rtf(self):
        html = "<html><head><style>p{}</style></head><body><p>" + LETTER.replace("\n", "<br>") + "</p></body></html>"
        self.check(self.write("a.msg", self.msg({"__substg1.0_10130102": html.encode()})))
        rtf = b"{\\rtf1\\ansi " + LETTER.replace("\n", "\\par ").encode() + b"}"
        # LZFu senza riferimenti all'indietro: ogni gruppo di 8 byte preceduto da 0
        packed = b"".join(b"\0" + rtf[i:i + 8] for i in range(0, len(rtf), 8))
        head = struct.pack("<II4sI", len(packed) + 12, len(rtf), b"LZFu", 0)
        self.check(self.write("b.msg", self.msg({"__substg1.0_10090102": head + packed})))

    def test_lzfu_riferimenti(self):
        # esempio della specifica MS-OXRTFCP
        raw = bytes.fromhex("2d0000002b0000004c5a4675f1c5c7a703000a00726370673132354232"
                            "0af32068656c090020627705b06c647d0a800fa0")
        self.assertEqual(clin_formati._lzfu(raw), b"{\\rtf1\\ansi\\ansicpg1252\\pard hello world}\r\n")

    def test_eml(self):
        from email.message import EmailMessage
        m = EmailMessage()
        m["Subject"], m["From"], m["To"] = "Dimissione", "Anna Bianchi <a.bianchi@example.org>", "p.neri@example.org"
        m.set_content(LETTER)
        m.add_attachment(b"x", maintype="application", subtype="pdf", filename="rossi.pdf")
        text = self.check(self.write("posta.eml", m.as_bytes()))
        self.assertIn("Allegati non letti: 1 (pdf)", text)

    def test_doc_word97(self):
        # un pezzo a 8 bit e uno UTF-16, con un campo e una tabella
        a, b = "Paziente: Mario Rossi\r", LETTER.replace("\n", "\r") + "\r\x13 PAGE \x141\x15\rPeso\x0770 kg\x07\x07"
        doc = bytearray(0x400)
        struct.pack_into("<HH", doc, 0, 0xA5EC, 0xC1)
        struct.pack_into("<H", doc, 0x0A, 0x0200)
        at8 = len(doc)
        doc += a.encode("cp1252")
        at16 = len(doc)
        doc += u16(b)
        plc = struct.pack("<III", 0, len(a), len(a) + len(b)) + struct.pack(
            "<HIHHIH", 0, 0x40000000 | at8 * 2, 0, 0, at16, 0)
        clx = b"\x01" + struct.pack("<H", 2) + b"xx" + b"\x02" + struct.pack("<I", len(plc)) + plc
        struct.pack_into("<II", doc, 0x1A2, 0, len(clx))
        p = self.write("vecchia.doc", ole({"WordDocument": bytes(doc), "1Table": clx}))
        raw = clin_formati.read_text(p)
        self.assertNotIn("PAGE", raw)
        self.assertIn("Peso\t70 kg", raw)
        self.check(p)

    @unittest.skipUnless(shutil.which("textutil"), "serve textutil (macOS)")
    def test_doc_e_rtf_di_textutil(self):
        src = self.write("l.txt", (LETTER + "\nPerché è così: 37,5 °C").encode())
        for ext in ("doc", "rtf"):
            out = self.dir / f"l.{ext}"
            subprocess.run(["textutil", "-convert", ext, "-encoding", "UTF-8", "-inputencoding", "UTF-8",
                            str(src), "-output", str(out)], check=True)
            self.assertIn("Perché è così: 37,5 °C", clin_formati.read_text(out))
            self.check(out)

    def test_rtf_o_html_con_estensione_doc(self):
        self.check(self.write("a.doc", b"{\\rtf1\\ansi{\\fonttbl{\\f0 Arial;}}" + LETTER.encode() + b"}"))
        self.check(self.write("b.doc", ("<html><body>" + LETTER + "</body></html>").encode()))

    def test_nomi_nelle_email(self):
        from clin_text import anonymize_text
        for s in ("From: Bianchi, Anna <x@example.org>", '"Bianchi Anna" <x@example.org>', "Mittente: Anna Bianchi",
                  "Destinatario: Bianchi, Anna", "Anna Bianchi <x@example.org> ha scritto:"):
            with self.subTest(s=s):
                self.assertNotIn("Bianchi", anonymize_text(s).text)
        self.assertIn("Stenosi Aortica", anonymize_text("A: Stenosi Aortica severa, PA < 100").text)

    def test_numeri_svizzeri(self):
        from clin_text import anonymize_text
        for s in ("AVS: 756.1234.5678.97", "AHV-Nr. 756.1234.5678.97", "assicurato 756.1234.5678.97, Lugano",
                  "n. 7561234567897", "IDI CHE-123.456.789"):
            with self.subTest(s=s):
                text = anonymize_text(s).text
                self.assertRegex(text, r"\[ID_1\]")
                self.assertNotRegex(text, r"\d{3}")
        self.assertIn("756 mg", anonymize_text("Ceftriaxone 756 mg").text)

    def test_file_rovinati(self):
        good = self.msg({"__substg1.0_1000001F": u16(LETTER)})
        for n in (9, 100, 600, 1500):
            with self.assertRaises(ValueError):
                clin_formati.read_text(self.write("x.msg", good[:n]))
        with self.assertRaises(ValueError):
            clin_formati.read_text(self.write("x.doc", b"\x00\x01\x02"))

    def test_lotto_scrive_testo(self):
        src = self.write("posta_mario_rossi.msg", self.msg({"__substg1.0_1000001F": u16(LETTER)}))
        out = self.dir / "out"
        process_batch_files([src], out)
        files = list(out.iterdir())
        self.assertEqual([f.suffix for f in files], [".txt"])
        self.assertNotIn("rossi", files[0].name.lower())
        self.assertNotIn("Rossi", files[0].read_text(encoding="utf-8"))


class Tiff(unittest.TestCase):
    def test_tiff_pdf_uguale_all_originale(self):
        from PIL import Image, ImageChops, ImageDraw
        fitz = clin_ocr.fitz
        page = Image.new("L", (400, 300), 255)
        d = ImageDraw.Draw(page)
        d.rectangle((40, 60, 200, 90), fill=0)
        d.ellipse((220, 100, 360, 240), fill=0)
        cases = [("1", c) for c in ("group3", "group4", "tiff_lzw", "packbits", "tiff_adobe_deflate", "raw")]
        cases += [(m, c) for m in ("L", "RGB", "P") for c in ("tiff_lzw", "packbits", "tiff_adobe_deflate", "raw")]
        cases += [("L", "jpeg"), ("RGB", "jpeg")]
        for mode, comp in cases:
            with self.subTest(mode=mode, compressione=comp):
                img, buf = page.convert(mode), io.BytesIO()
                img.save(buf, "TIFF", compression=comp, dpi=(72, 72), save_all=True, append_images=[img])
                pdf = fitz.open("pdf", clin_formati.tiff_pdf(buf.getvalue()))
                self.assertEqual(pdf.page_count, 2)
                pix = pdf[1].get_pixmap()
                got = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
                self.assertEqual(got.size, page.size)
                diff = ImageChops.difference(got, page).point(lambda v: 255 if v > 60 else 0)
                self.assertLess(sum(diff.histogram()[200:]), 60)     # tolleranza JPEG sui bordi

    def test_non_tiff(self):
        for bad in (b"", b"II*\x00\xff\xff\xff\x7f", b"non e' un tiff"):
            with self.assertRaises(ValueError):
                clin_formati.tiff_pdf(bad)


if __name__ == "__main__":
    unittest.main()
