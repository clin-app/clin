"""
Clin - lettura di email (.msg di Outlook, .eml), vecchi documenti Word (.doc), .rtf e TIFF.

Solo libreria standard: lo stesso file gira sul computer e nel browser (Pyodide). Di questi formati si legge il
testo: la copia pseudonimizzata e' un .txt. Le scansioni TIFF nel browser diventano un PDF (`tiff_pdf`), che segue
la strada dei PDF scansionati; sul computer le apre direttamente PyMuPDF.
"""

from __future__ import annotations

import html
import re
import struct
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

MAIL_SUFFIXES = {".msg", ".eml"}
TEXT_ONLY_SUFFIXES = MAIL_SUFFIXES | {".doc", ".rtf"}   # in uscita un file di testo

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_FREE = 0xFFFFFFFA          # da qui in su i numeri di settore sono segni speciali (fine catena, libero)


def read_text(path: Path) -> str:
    """Testo di un'email, di un .doc o di un .rtf. Conta il contenuto: molti gestionali salvano RTF o HTML come .doc."""
    path = Path(path)
    data = path.read_bytes()
    if path.suffix.lower() == ".eml":
        return _eml(data)
    if data.startswith(_OLE_MAGIC):
        streams = _ole(data)
        if path.suffix.lower() == ".msg":
            return _msg(streams)
        if "WordDocument" in streams:
            return _word97(streams)
    elif data.lstrip()[:5] == b"{\\rtf":
        return _rtf(data)
    elif data.startswith(b"PK\x03\x04"):
        from clin_text import _docx_text
        return _docx_text(path)
    elif re.match(rb"(?is)(?:\xef\xbb\xbf)?\s*(?:<!doctype html|<html|<\?xml|mime-version:)", data):
        return _eml(data) if data.lstrip()[:5].lower() == b"mime-" else _html(_decode(data))
    raise ValueError(f"File {path.suffix} non riconosciuto: aprirlo con il suo programma e salvarlo in PDF o Word.")


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _html(src: str) -> str:
    src = re.sub(r"(?is)<(script|style|head)\b.*?</\1\s*>|<!--.*?-->", " ", src)
    src = re.sub(r"\s+", " ", src)
    src = re.sub(r"(?i)<br\b[^>]*>|</(?:p|div|tr|li|h\d|table)\s*>", "\n", src)
    src = re.sub(r"(?i)</t[dh]\s*>", "\t", src)
    return _tidy(html.unescape(re.sub(r"<[^>]+>", "", src)))


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("\x00", "")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip(" ") for line in text.split("\n"))).strip()


# --------------------------------------------------------------------------
# Email
# --------------------------------------------------------------------------
def _mail(fields: Iterable[Tuple[str, str]], body: str, attachments: List[str]) -> str:
    head = "\n".join(f"{k}: {' '.join(v.split())}" for k, v in fields if v and v.strip())
    tail = ""
    if attachments:      # solo numero e tipo: il nome del file puo' contenere quello del paziente
        kinds = ", ".join(sorted({Path(a).suffix.lower().lstrip(".") or "altro" for a in attachments}))
        tail = f"\n\n[Allegati non letti: {len(attachments)} ({kinds}). Salvarli e passarli a Clin a parte.]"
    return f"{head}\n\n{_tidy(body)}{tail}"


def _eml(data: bytes) -> str:
    import email
    import email.policy
    msg = email.message_from_bytes(data, policy=email.policy.default)
    part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if part is not None:
        try:
            body = part.get_content()
        except (LookupError, UnicodeError):          # codifica dichiarata sbagliata
            body = _decode(part.get_payload(decode=True) or b"")
        if part.get_content_subtype() == "html":
            body = _html(body)
    fields = [("Oggetto", str(msg.get("Subject", "")))]
    for label, name in (("Mittente", "From"), ("Destinatario", "To"), ("In copia", "Cc")):
        # una persona per riga: il motore riconosce il nome dopo l'etichetta
        fields += [(label, str(a)) for h in msg.get_all(name, []) for a in getattr(h, "addresses", ())]
    fields.append(("Inviata", str(msg.get("Date", ""))))
    return _mail(fields, body, [a.get_filename() or "" for a in msg.iter_attachments()])


def _msg(streams: Dict[str, bytes]) -> str:
    def prop(tag: str, where: str = "") -> str:
        raw = streams.get(f"{where}__substg1.0_{tag}001F")
        if raw is not None:
            return raw.decode("utf-16-le", "replace").rstrip("\x00")
        return _decode(streams.get(f"{where}__substg1.0_{tag}001E", b"")).rstrip("\x00")

    def people(label: str, kind: int) -> List[Tuple[str, str]]:
        out = []
        for where in sorted({k.split("/")[0] + "/" for k in streams if k.startswith("__recip_version1.0_")}):
            if _fixed(streams.get(where + "__properties_version1.0", b""), 8, 0x0C150003) == kind:
                name, mail = prop("3001", where), prop("39FE", where) or prop("3003", where)
                out.append((label, f"{name} <{mail}>" if "@" in mail and mail != name else name or mail))
        return out

    sender = prop("5D01") or prop("0C1F")
    sender = f"{prop('0C1A')} <{sender}>" if "@" in sender else prop("0C1A")
    sent = _fixed(streams.get("__properties_version1.0", b""), 32, 0x00390040)
    when = (datetime(1601, 1, 1) + timedelta(microseconds=sent // 10)).strftime("%d/%m/%Y %H:%M") if sent else ""
    body = prop("1000")
    if not body.strip():
        markup = streams.get("__substg1.0_10130102")
        if markup:
            body = _html(_decode(markup))
        elif prop("1013"):
            body = _html(prop("1013"))
        elif "__substg1.0_10090102" in streams:
            body = _rtf(_lzfu(streams["__substg1.0_10090102"]))
    files = [prop("3707", w) or prop("3704", w) or prop("3001", w)
             for w in sorted({k.split("/")[0] + "/" for k in streams if k.startswith("__attach_version1.0_")})]
    # senza l'elenco dei destinatari restano i nomi mostrati da Outlook, separati da punto e virgola
    to = people("Destinatario", 1) or [("Destinatario", n) for n in prop("0E04").split(";")]
    cc = people("In copia", 2) or [("In copia", n) for n in prop("0E03").split(";")]
    return _mail([("Oggetto", prop("0037")), ("Mittente", sender), *to, *cc, ("Inviata", when)], body, files)


def _fixed(table: bytes, skip: int, tag: int) -> int:
    """Valore numerico nella tabella delle proprieta' di un .msg (voci da 16 byte dopo l'intestazione)."""
    for i in range(skip, len(table) - 15, 16):
        if struct.unpack_from("<I", table, i)[0] == tag:
            return struct.unpack_from("<Q" if tag & 0xFFFF == 0x40 else "<I", table, i + 8)[0]
    return 0


_LZFU_START = (b"{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman \\fswiss \\fmodern \\fscript "
               b"\\fdecor MS Sans SerifSymbolArialTimes New RomanCourier{\\colortbl\\red0\\green0\\blue0\r\n\\par "
               b"\\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx")


def _lzfu(raw: bytes) -> bytes:
    """RTF compresso di Outlook (MS-OXRTFCP)."""
    if len(raw) < 16:
        return b""
    size, kind = struct.unpack_from("<I4s", raw, 4)
    if kind != b"LZFu":
        return raw[16:16 + size]
    ring = bytearray(_LZFU_START.ljust(4096, b"\x00"))
    out, at, i = bytearray(), len(_LZFU_START), 16
    while i < len(raw):
        flags = raw[i]
        i += 1
        for bit in range(8):
            if flags >> bit & 1:
                if i + 1 >= len(raw):
                    return bytes(out)
                ref = raw[i] << 8 | raw[i + 1]
                i += 2
                pos = ref >> 4
                if pos == at % 4096:
                    return bytes(out)
                piece = range((ref & 15) + 2)
            else:
                if i >= len(raw):
                    return bytes(out)
                pos, piece = None, range(1)
            for k in piece:
                c = raw[i] if pos is None else ring[(pos + k) % 4096]
                out.append(c)
                ring[at % 4096] = c
                at += 1
            if pos is None:
                i += 1
    return bytes(out)


# --------------------------------------------------------------------------
# RTF
# --------------------------------------------------------------------------
_RTF_TOKEN = re.compile(rb"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}\r\n]+)|[\r\n]+")
_RTF_SKIP = {b"fonttbl", b"colortbl", b"stylesheet", b"pict", b"info", b"object", b"themedata", b"datastore",
             b"listtable", b"listoverridetable", b"generator", b"rsidtbl", b"latentstyles", b"fldinst"}
_RTF_CHARS = {b"par": "\n", b"line": "\n", b"row": "\n", b"sect": "\n", b"page": "\n", b"cell": "\t", b"tab": "\t",
              b"emdash": "—", b"endash": "–", b"lquote": "‘", b"rquote": "’", b"ldblquote": "“",
              b"rdblquote": "”", b"bullet": "•"}


def _rtf(data: bytes) -> str:
    out: List[str] = []
    stack: List[Tuple[bool, int]] = []
    hidden, uc, skip, codepage = False, 1, 0, "cp1252"
    for m in _RTF_TOKEN.finditer(data):
        word, num, hexa, symbol, brace, plain = m.groups()
        if brace == b"{":
            stack.append((hidden, uc))
        elif brace == b"}":
            hidden, uc = stack.pop() if stack else (False, 1)
            skip = 0
        elif word:
            if word in _RTF_SKIP:
                hidden = True
            elif word == b"ansicpg" and num:
                try:
                    codepage = f"cp{int(num)}"
                    b"".decode(codepage)
                except LookupError:
                    codepage = "cp1252"
            elif word == b"uc" and num:
                uc = int(num)
            elif word == b"u" and num:
                if not hidden:
                    out.append(chr(int(num) % 0x10000))
                skip = uc              # seguono `uc` caratteri di ripiego per i programmi vecchi
            elif word in _RTF_CHARS and not hidden:
                out.append(_RTF_CHARS[word])
        elif symbol:
            if symbol == b"*":
                hidden = True
            elif not hidden:
                out.append({b"~": " ", b"_": "-"}.get(symbol, _decode(symbol) if symbol in b"\\{}" else ""))
        else:
            chunk = bytes([int(hexa, 16)]) if hexa else plain or b""
            if skip:
                cut = min(skip, len(chunk))
                chunk, skip = chunk[cut:], skip - cut
            if chunk and not hidden:
                out.append(chunk.decode(codepage, "replace"))
    # coppie surrogate (\u-10179\u-8704): un solo carattere
    return _tidy("".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace"))


# --------------------------------------------------------------------------
# Word 97-2003
# --------------------------------------------------------------------------
def _word97(streams: Dict[str, bytes]) -> str:
    doc = streams["WordDocument"]
    if len(doc) < 0x1AA or struct.unpack_from("<H", doc, 2)[0] < 0xC1:
        raise ValueError("Documento Word troppo vecchio (95 o precedente): aprirlo con Word e salvarlo in .docx.")
    flags = struct.unpack_from("<H", doc, 0x0A)[0]
    if flags & 0x0100:
        raise ValueError("Documento Word protetto da password.")
    table = streams.get("1Table" if flags & 0x0200 else "0Table", b"")
    start, size = struct.unpack_from("<II", doc, 0x1A2)
    clx, i = table[start:start + size], 0
    while i < len(clx) and clx[i] == 1:              # formattazioni: si saltano
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i + 5 > len(clx) or clx[i] != 2:
        raise ValueError("Documento Word danneggiato: aprirlo con Word e salvarlo in .docx.")
    plc = clx[i + 5:i + 5 + struct.unpack_from("<I", clx, i + 1)[0]]
    n = (len(plc) - 4) // 12
    cps = struct.unpack_from(f"<{n + 1}I", plc)
    text = []
    for k in range(n):                               # i pezzi coprono anche note, intestazioni, commenti e caselle
        fc = struct.unpack_from("<I", plc, 4 * (n + 1) + 8 * k + 2)[0]
        count = cps[k + 1] - cps[k]
        if fc & 0x40000000:
            at = (fc & 0x3FFFFFFF) // 2
            text.append(doc[at:at + count].decode("cp1252", "replace"))
        else:
            text.append(doc[fc:fc + 2 * count].decode("utf-16-le", "replace"))
    s = "".join(text)
    while True:                                      # campi: resta il risultato, non il codice
        new = re.sub(r"\x13[^\x13\x14\x15]*(?:\x14([^\x13\x15]*))?\x15", lambda m: m.group(1) or "", s)
        if new == s:
            break
        s = new
    s = s.replace("\x07\x07", "\n").replace("\x07", "\t").replace("\x1e", "-")
    s = re.sub(r"[\r\x0b\x0c]", "\n", s)
    return _tidy(re.sub(r"[\x00-\x08\x0e-\x1f]", "", s))


# --------------------------------------------------------------------------
# Contenitore OLE2 (MS-CFB), comune a .msg e .doc
# --------------------------------------------------------------------------
def _ole(data: bytes) -> Dict[str, bytes]:
    """{percorso: contenuto} di tutti i flussi del file."""
    try:
        return _ole_streams(data)
    except (struct.error, IndexError) as exc:
        raise ValueError("File danneggiato o incompleto.") from exc


def _ole_streams(data: bytes) -> Dict[str, bytes]:
    sector, mini = 1 << struct.unpack_from("<H", data, 30)[0], 1 << struct.unpack_from("<H", data, 32)[0]
    if sector not in (512, 4096) or mini != 64:
        raise ValueError("File danneggiato o incompleto.")
    dir_at, = struct.unpack_from("<I", data, 48)
    cutoff, minifat_at, _, difat_at, _ = struct.unpack_from("<IIIII", data, 56)
    per = sector // 4

    def block(n: int) -> bytes:
        return data[(n + 1) * sector:(n + 2) * sector]

    difat = list(struct.unpack_from("<109I", data, 76))
    seen = set()
    while difat_at < _FREE and difat_at not in seen:
        seen.add(difat_at)
        row = struct.unpack(f"<{per}I", block(difat_at))
        difat += row[:-1]
        difat_at = row[-1]
    fat: List[int] = []
    for n in difat:
        if n < _FREE:
            fat += struct.unpack(f"<{per}I", block(n))

    def chain(n: int, table: List[int], get) -> bytes:
        out, done = [], set()
        while n < _FREE and n not in done:           # un anello nella catena non blocca la lettura
            done.add(n)
            out.append(get(n))
            n = table[n]
        return b"".join(out)

    raw = chain(minifat_at, fat, block)
    minifat = list(struct.unpack(f"<{len(raw) // 4}I", raw))
    directory = chain(dir_at, fat, block)
    entries = []
    for i in range(0, len(directory) - 127, 128):
        e = directory[i:i + 128]
        size_name = struct.unpack_from("<H", e, 64)[0]
        left, right, child = struct.unpack_from("<III", e, 68)
        at, size = struct.unpack_from("<II", e, 116)
        entries.append((e[:max(0, size_name - 2)].decode("utf-16-le", "replace"), e[66], left, right, child, at, size))
    ministream = chain(entries[0][5], fat, block)
    out: Dict[str, bytes] = {}
    todo, visited = [(entries[0][4], "")], set()
    while todo:
        n, where = todo.pop()
        if n >= len(entries) or n in visited:
            continue
        visited.add(n)
        name, kind, left, right, child, at, size = entries[n]
        todo += [(left, where), (right, where)]
        if kind == 1:
            todo.append((child, f"{where}{name}/"))
        elif kind == 2:
            small = size < cutoff
            out[where + name] = (chain(at, minifat, lambda k: ministream[k * mini:(k + 1) * mini]) if small
                                 else chain(at, fat, block))[:size]
    return out


# --------------------------------------------------------------------------
# TIFF -> PDF (solo nel browser, che non apre i TIFF)
# --------------------------------------------------------------------------
_TIFF_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 9: 4, 10: 8}
_REVERSED = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def tiff_pdf(data: bytes) -> bytes:
    """Ogni pagina del TIFF diventa una pagina di PDF: le strisce di pixel passano come sono, con il filtro PDF
    corrispondente (fax G3/G4, LZW, Deflate, PackBits, JPEG). Niente decodifica, niente perdita di qualita'."""
    try:
        return _tiff_pdf(data)
    except (struct.error, IndexError, KeyError) as exc:
        raise ValueError("TIFF danneggiato o di tipo non previsto: salvarlo in PDF o JPEG.") from exc


def _tiff_pdf(data: bytes) -> bytes:
    end = {b"II*\x00": "<", b"MM\x00*": ">"}.get(data[:4])
    if not end:
        raise ValueError("TIFF di tipo non previsto: salvarlo in PDF o JPEG.")

    def tags(at: int) -> Tuple[Dict[int, object], int]:
        out: Dict[int, object] = {}
        count, = struct.unpack_from(end + "H", data, at)
        for i in range(count):
            p = at + 2 + 12 * i
            tag, kind, n = struct.unpack_from(end + "HHI", data, p)
            size = _TIFF_SIZES.get(kind, 0) * n
            if not size:
                continue
            q = p + 8 if size <= 4 else struct.unpack_from(end + "I", data, p + 8)[0]
            if kind in (3, 4):
                out[tag] = struct.unpack_from(f"{end}{n}{'H' if kind == 3 else 'I'}", data, q)
            elif kind == 5:
                a, b = struct.unpack_from(end + "II", data, q)
                out[tag] = (a / b if b else 0,)
            else:
                out[tag] = data[q:q + size]
        return out, struct.unpack_from(end + "I", data, at + 2 + 12 * count)[0]

    objects: List[bytes] = [b"", b""]                # 1 catalogo, 2 elenco delle pagine: scritti alla fine
    pages: List[int] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    at, seen = struct.unpack_from(end + "I", data, 4)[0], set()
    while at and at not in seen:
        seen.add(at)
        t, at = tags(at)
        one = lambda tag, default: t.get(tag, (default,))[0]
        w, h, comp = one(256, 0), one(257, 0), one(259, 1)
        bits, photo, samples = one(258, 1), one(262, 1), one(277, 1)
        if 273 not in t or one(284, 1) != 1 or bits not in (1, 2, 4, 8) or photo > 6 or (photo == 6 and comp != 7):
            raise ValueError("TIFF di tipo non previsto: salvarlo in PDF o JPEG.")
        extra = ""
        if comp in (2, 3, 4):
            k = -1 if comp == 4 else 1 if comp == 3 and one(292, 0) & 1 else 0
            align = " /EncodedByteAlign true" if comp == 2 or (comp == 3 and one(292, 0) & 4) else ""
            filt = f"/CCITTFaxDecode /DecodeParms << /K {k} /Columns {w} /Rows %d{align} >>"
        elif comp in (5, 8, 32946):
            pred = f" /DecodeParms << /Predictor 2 /Columns {w} /Colors {samples} /BitsPerComponent {bits} >>" \
                if one(317, 1) == 2 else ""
            filt = ("/LZWDecode" if comp == 5 else "/FlateDecode") + pred
        elif comp in (1, 7, 32773):
            filt = {1: "", 7: "/DCTDecode", 32773: "/RunLengthDecode"}[comp]
        else:
            raise ValueError("TIFF con una compressione non prevista: salvarlo in PDF o JPEG.")
        if photo == 3:                               # tavolozza: 3 x 2^bit valori a 16 bit
            m = t[320]
            n = len(m) // 3
            lut = "".join(f"{m[i] >> 8:02x}{m[n + i] >> 8:02x}{m[2 * n + i] >> 8:02x}" for i in range(n))
            space = f"[/Indexed /DeviceRGB {n - 1} <{lut}>]"
        else:
            space = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}.get(samples)
            if not space:
                raise ValueError("TIFF con trasparenza o canali non previsti: salvarlo in PDF o JPEG.")
            # photometric 0: lo zero e' bianco. I fax CCITT danno gia' 0 = nero con BlackIs1 falso
            inverted = photo == 0 if comp not in (2, 3, 4) else photo == 1
            if inverted and samples == 1:
                extra = " /Decode [1 0]"
        scale = 72 / (one(282, 0) or 200) * (2.54 if one(296, 2) == 3 else 1)
        rows = min(one(278, h), h) or h
        names, content = [], []
        for i, (off, size) in enumerate(zip(t[273], t[279])):
            raw, sh = data[off:off + size], min(rows, h - i * rows)
            if sh <= 0:
                break
            if one(266, 1) == 2:
                raw = raw.translate(_REVERSED)
            if comp == 7 and 347 in t:               # tabelle JPEG comuni a tutte le strisce
                raw = t[347][:-2] + raw[2:]
            if comp == 32773:
                raw += b"\x80"
            f = f" /Filter {filt % sh if '%d' in filt else filt}" if filt else ""
            obj = add(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {sh} /ColorSpace {space} "
                      f"/BitsPerComponent {bits}{extra}{f} /Length {len(raw)} >>\nstream\n".encode()
                      + raw + b"\nendstream")
            names.append(f"/I{i} {obj} 0 R")
            y = h - i * rows - sh
            content.append(f"q {w * scale:.3f} 0 0 {sh * scale:.3f} 0 {y * scale:.3f} cm /I{i} Do Q")
        draw = "\n".join(content).encode()
        stream = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(draw), draw))
        pages.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w * scale:.3f} {h * scale:.3f}] "
                         f"/Resources << /XObject << {' '.join(names)} >> >> /Contents {stream} 0 R >>".encode()))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{p} 0 R' for p in pages)}] >>".encode()
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)
