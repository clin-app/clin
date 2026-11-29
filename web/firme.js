// Firme scritte a mano e timbri a colori su una tela (foto, scansione o pagina PDF ridisegnata), come in
// clin_firme.py: inchiostro che non e' testo stampato letto dall'OCR, con la forma di una firma. Per non
// cancellare grafici o tracciati (un ECG) conta solo se e' a inchiostro colorato (penna blu), se sta vicino a un
// indizio di firma («Firma», «Il medico», «Dott.», «Distinti saluti») o se copre un nome.
// `segs`: parole della pagina { str, box: [x0, y0, x1, y1] } in pixel della tela. Restituisce riquadri in pixel.

const CUE = /^(?:firm[ae]|firmato|timbro|medic[oa]|dott\.?(?:ssa)?|dr\.?(?:ssa)?|prof\.?(?:ssa)?|direttore|dirigente|primario|responsabile|referente|saluti|fede|infermier[ea]|coordinat(?:ore|rice)|operatore|tecnico|signature|signed|sincerely|regards|unterschrift|arzt|ärztin)\W*$/i;

// parole composte («amoxicillina/clavulanato», «245.000/mm3») e sigle («DRG») sono testo stampato: come clin_firme.py
function printedPart(w) {
  if (/^(?:\d+|[A-Za-zÀ-ÿ]{1,3}\d+|\d+[A-Za-zÀ-ÿ]{1,4})$/.test(w)) return true;
  if (!/^[A-Za-zÀ-ÿ]+$/.test(w)) return false;
  if (w.length < 3 || (w === w.toUpperCase() && w.length <= 5)) return true;
  const v = [...w].filter((c) => "aeiouàèéìòùAEIOUÀÈÉÌÒÙ".includes(c)).length / w.length;
  return v >= 0.2 && v <= 0.75;
}

function printed(str) {
  const w = str.replace(/^[.,;:()[\]«»"'’]+|[.,;:()[\]«»"'’]+$/g, "");
  const parts = w.split(/[/\-.,:+()]+/).filter(Boolean);
  return w.length >= 2 && parts.length > 0 && parts.every(printedPart);
}

export function detectSignatures(canvas, segs, names = []) {
  const scale = Math.min(1, 700 / Math.max(canvas.width, canvas.height));
  const W = Math.max(1, Math.round(canvas.width * scale)), H = Math.max(1, Math.round(canvas.height * scale));
  const small = new OffscreenCanvas(W, H);
  const sctx = small.getContext("2d", { willReadFrequently: true });
  sctx.drawImage(canvas, 0, 0, W, H);
  const px = sctx.getImageData(0, 0, W, H).data;
  // dimensione di riferimento: altezza media di una parola stampata (≈ 10–12 punti di testo)
  const hs = segs.filter((s) => printed(s.str)).map((s) => (s.box[3] - s.box[1]) * scale).sort((a, b) => a - b);
  const unit = (hs.length ? hs[hs.length >> 1] : H / 70) / 11;   // pixel ridotti per "punto" di pagina
  const mask = new Uint8Array(W * H);
  for (const s of segs) {
    if (!printed(s.str)) continue;
    const x0 = Math.max(0, Math.floor(s.box[0] * scale) - 1), y0 = Math.max(0, Math.floor(s.box[1] * scale) - 1);
    const x1 = Math.min(W - 1, Math.ceil(s.box[2] * scale) + 1), y1 = Math.min(H - 1, Math.ceil(s.box[3] * scale) + 1);
    for (let y = y0; y <= y1; y++) mask.fill(1, y * W + x0, y * W + x1 + 1);
  }
  const ink = new Uint8Array(W * H), blue = new Uint8Array(W * H);
  for (let i = 0; i < W * H; i++) {
    if (mask[i]) continue;
    const r = px[i * 4], g = px[i * 4 + 1], b = px[i * 4 + 2];
    const lum = (r * 299 + g * 587 + b * 114) / 1000;
    const coloured = b > r + 25 && b > g + 10 && Math.max(r, g, b) - Math.min(r, g, b) > 40;
    if (lum < 150 || coloured) { ink[i] = 1; blue[i] = coloured ? 1 : 0; }
  }
  const known = new Set(names.flatMap((n) => (n.match(/[^\W\d_]{4,}/gu) || []).map((t) => t.toLowerCase())));
  const cues = segs.filter((s) => CUE.test(s.str) || known.has(s.str.replace(/[.,;:]+$/, "").toLowerCase()))
    .map((s) => s.box.map((v) => v * scale));
  const near = (r) => cues.some((c) => Math.max(c[0] - r[2], r[0] - c[2], 0) <= 110 * unit && Math.max(c[1] - r[3], r[1] - c[3], 0) <= 88 * unit);
  const seen = new Uint8Array(W * H), out = [], queue = new Int32Array(W * H);
  for (let start = 0; start < W * H; start++) {
    if (!ink[start] || seen[start]) continue;
    let head = 0, tail = 0, cells = 0, col = 0;
    let minx = start % W, maxx = minx, miny = (start / W) | 0, maxy = miny;
    queue[tail++] = start; seen[start] = 1;
    while (head < tail) {
      const i = queue[head++]; cells++; col += blue[i];
      const x = i % W, y = (i / W) | 0;
      if (x < minx) minx = x; if (x > maxx) maxx = x; if (y < miny) miny = y; if (y > maxy) maxy = y;
      for (let dy = -2; dy <= 2; dy++) {
        const yy = y + dy; if (yy < 0 || yy >= H) continue;
        for (let dx = -2; dx <= 2; dx++) {
          const xx = x + dx; if (xx < 0 || xx >= W) continue;
          const j = yy * W + xx;
          if (ink[j] && !seen[j]) { seen[j] = 1; queue[tail++] = j; }
        }
      }
    }
    const w = (maxx - minx + 1) / unit, h = (maxy - miny + 1) / unit;
    const density = cells / ((maxx - minx + 1) * (maxy - miny + 1));
    if (!(w >= 28 && w <= 360 && h >= 10 && h <= 150 && cells >= 20 && density >= 0.03 && density <= 0.5)) continue;
    const r = [minx, miny, maxx + 1, maxy + 1];
    if (col >= 0.4 * cells || near(r)) out.push(r.map((v, k) => v / scale + (k < 2 ? -3 : 3)));
  }
  return out;
}
