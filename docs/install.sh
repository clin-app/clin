#!/usr/bin/env bash
# Clin - installazione in un comando (macOS e Linux).
#
#   curl -fsSL https://clin-app.github.io/clin/install.sh | bash                # per gli agenti (Claude Code, Codex...)
#   curl -fsSL https://clin-app.github.io/clin/install.sh | CLIN_GUI=1 bash     # anche l'app Clin con icona
#
# Si incolla nel Terminale: niente file da scaricare dal browser, quindi macOS non lo blocca come
# «sviluppatore non identificato» e non chiede permessi in Privacy e sicurezza.
#
# Cosa fa, tutto nella cartella dell'utente (nessun permesso di amministratore):
#   1. scarica Clin in ~/.clin/app (o aggiorna l'installazione esistente);
#   2. crea un ambiente Python isolato (~/.clin/app/.venv) con PyMuPDF e openpyxl; se sul computer non c'e'
#      Python 3.10 o successivo ne scarica uno in ~/.clin/python;
#   3. scarica il modello OCR italiano (2,6 MB, impronta SHA-256 verificata);
#   4. collega Clin agli agenti trovati: Claude Code, Codex, Google Antigravity
#      (comando /clin, server MCP, guardia dormiente);
#   5. installa CLINER, il modello di Clin per i dati senza etichetta (circa 800 MB, in ~/.clin/ner e
#      ~/.clin/modelli/cliner, impronta SHA-256 verificata); chiede conferma se il terminale lo permette.
# I documenti non passano mai da qui: la rete serve solo per scaricare il programma.
#
# Variabili facoltative: CLIN_SOURCE (archivio .tar.gz o cartella locale),
# CLIN_HOME (cartella di installazione), CLIN_AGENTI (auto | claude-code | codex |
# antigravity | tutti), CLIN_GUI=1 (installa anche l'interfaccia grafica, ~200 MB),
# CLIN_CLINER=0 (non installare il modello).
set -euo pipefail

REPO="${CLIN_REPO:-https://github.com/clin-app/clin}"
SOURCE="${CLIN_SOURCE:-$REPO/archive/refs/heads/main.tar.gz}"
DEST="${CLIN_HOME:-$HOME/.clin/app}"
AGENTI="${CLIN_AGENTI:-auto}"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
step() { printf '\n\033[1m%s\033[0m %s\n' "→" "$*"; }
fail() { printf '\n\033[31mErrore:\033[0m %s\n' "$*" >&2; exit 1; }

bold "Clin · pseudonimizzazione locale di documenti sanitari"

# --- 1. Python ---------------------------------------------------------------
# Se manca, o e' troppo vecchio, se ne scarica uno solo per Clin in ~/.clin/python (con uv): niente da installare a mano.
PY="$(command -v python3 || true)"
# su un Mac senza gli strumenti di Xcode /usr/bin/python3 e' un segnaposto che apre una finestra: non si tocca
if [ "$PY" = "/usr/bin/python3" ] && [ "$(uname -s)" = "Darwin" ] && ! xcode-select -p >/dev/null 2>&1; then PY=""; fi
if [ -n "$PY" ] && ! "$PY" -c 'import sys, venv, ensurepip; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then PY=""; fi
BASE="$(dirname "$DEST")"
if [ -z "$PY" ]; then
  step "Python per Clin (circa 30 MB, in $BASE/python)"
  mkdir -p -m 700 "$BASE"
  [ -x "$BASE/uv/uv" ] || curl -fsSL "https://astral.sh/uv/0.9.18/install.sh" | UV_UNMANAGED_INSTALL="$BASE/uv" sh >/dev/null 2>&1 \
    || fail "Download di Python non riuscito. In alternativa installarlo da https://www.python.org/downloads/ e ripetere."
  export UV_PYTHON_INSTALL_DIR="$BASE/python"
  "$BASE/uv/uv" python install --quiet --no-bin 3.12 && PY="$("$BASE/uv/uv" python find --managed-python 3.12)" \
    || fail "Download di Python non riuscito. In alternativa installarlo da https://www.python.org/downloads/ e ripetere."
  echo "  pronto"
fi

# --- 2. Download --------------------------------------------------------------
step "Scaricamento di Clin in $DEST"
mkdir -p -m 700 "$(dirname "$DEST")"
chmod 700 "$(dirname "$DEST")" 2>/dev/null || true
NEW="$(mktemp -d "${DEST}.new.XXXXXX")"
trap 'rm -rf "$NEW"' EXIT
if [ -d "$SOURCE" ]; then
  (cd "$SOURCE" && tar --exclude .git --exclude .venv --exclude models --exclude '__pycache__' \
    --exclude 'web/dist' --exclude 'web/.vendor-cache' \
    --exclude 'extension/dist' --exclude 'extension/*.zip' --exclude 'extension/.vendor-cache' -cf - .) | tar -xf - -C "$NEW"
else
  curl -fsSL "$SOURCE" | tar -xz --strip-components=1 -C "$NEW" \
    || fail "Download non riuscito da $SOURCE"
fi
[ -f "$NEW/clin.py" ] || fail "Archivio non valido: clin.py mancante."
# aggiornamento: si conservano ambiente Python e modello OCR gia' scaricati
for keep in .venv models; do
  if [ -e "$DEST/$keep" ]; then mv "$DEST/$keep" "$NEW/$keep"; fi
done
rm -rf "$DEST"
mv "$NEW" "$DEST"
trap - EXIT

# --- 3. Ambiente Python ---------------------------------------------------------
step "Ambiente Python isolato"
[ -x "$DEST/.venv/bin/python" ] || "$PY" -m venv "$DEST/.venv"
VPY="$DEST/.venv/bin/python"
"$VPY" -m pip install -q --disable-pip-version-check --upgrade pip >/dev/null
PKGS="PyMuPDF>=1.24 openpyxl>=3.1"
[ "${CLIN_GUI:-0}" = "1" ] && PKGS="$PKGS PySide6>=6.6"
# shellcheck disable=SC2086
"$VPY" -m pip install -q --disable-pip-version-check $PKGS || fail "Installazione dei pacchetti Python non riuscita."
echo "  pacchetti: $PKGS"
# dataset SPSS, Stata e SAS: facoltativi, un errore qui non ferma l'installazione
"$VPY" -m pip install -q --disable-pip-version-check pandas pyreadstat 2>/dev/null \
  && echo "  dataset statistici (SPSS, Stata, SAS): pronti" \
  || echo "  dataset statistici non installati (facoltativi): esportarli in CSV o Excel"

# --- 4. OCR ---------------------------------------------------------------------
step "Modello OCR italiano (2,6 MB)"
"$VPY" "$DEST/scripts/fetch_ocr_model.py" >/dev/null 2>&1 && echo "  pronto" \
  || echo "  non scaricato (facoltativo): le scansioni verranno solo segnalate"

# --- 4-bis. Icona app desktop (se CLIN_GUI=1) -----------------------------------
if [ "${CLIN_GUI:-0}" = "1" ] && [ "$(uname -s)" = "Darwin" ] && [ -f "$DEST/build_app.py" ]; then
  step "Creazione di Clin.app sulla Scrivania"
  "$VPY" "$DEST/build_app.py" "$HOME/Desktop" || echo "  icona non creata: puoi avviare con \"$VPY\" \"$DEST/clin_gui.py\""
fi

# --- 5. Agenti -------------------------------------------------------------------
step "Collegamento agli agenti IA"
"$VPY" "$DEST/clin.py" installa --agente "$AGENTI" || fail "Collegamento non riuscito (vedi messaggio sopra)."

# --- 6. Riconoscimento dei nomi senza etichetta ------------------------------------
step "Modello CLINER (nomi, strutture, codici senza etichetta)"
CLINER="${CLIN_DATI:-$HOME/.clin}/modelli/cliner/model.onnx"
ans="s"
if [ "${CLIN_CLINER:-1}" = "0" ]; then ans="n"
elif [ ! -f "$CLINER" ] && [ -r /dev/tty ]; then
  printf "  Installare CLINER (consigliato, circa 800 MB, una volta sola)? [S/n] "
  { read -r ans < /dev/tty; } 2>/dev/null || ans="s"
fi
case "$ans" in
  n|N|no|No) echo "  saltato: Clin funziona con le sole regole. Piu' tardi:  \"$VPY\" \"$DEST/clin.py\" ner installa" ;;
  *) "$VPY" "$DEST/clin.py" ner installa \
       || echo "  CLINER non installato: riprovare con  \"$VPY\" \"$DEST/clin.py\" ner installa" ;;
esac

# --- Fine ---------------------------------------------------------------------------
printf '\n'
bold "Clin e' installato."
cat <<EOF

  1. Aprire Claude Code, Codex o Antigravity nella cartella dei dati
     (in una nuova sessione).
  2. Scrivere  /clin
  3. L'agente lavora solo sulle copie pseudonimizzate in Clin_anonimizzati/.
  Sul Mac anche dal Finder: tasto destro su una cartella, «Abilita Clin su questa cartella».
  La prima volta il Mac chiede di accendere la voce: nelle impostazioni, in fondo, Estensioni, ⓘ accanto a «Clin nel Finder».

  Disinstallare:  "$VPY" "$DEST/clin.py" disinstalla
EOF
if [ "${CLIN_GUI:-0}" = "1" ] && [ -d "$HOME/Desktop/Clin.app" ]; then
  printf '\n  App Clin pronta: icona sulla Scrivania. La apro ora.\n'
  open "$HOME/Desktop/Clin.app" 2>/dev/null || true
fi
