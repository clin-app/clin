# Clin - installazione dell'app desktop per Windows, in un comando da incollare in PowerShell:
#
#   irm https://clin-app.github.io/clin/install.ps1 | iex
#
# Niente file da scaricare dal browser: Windows non mostra l'avviso «Windows ha protetto il PC».
# Tutto nella cartella dell'utente (nessun permesso di amministratore):
#   1. scarica Clin in %USERPROFILE%\.clin\app (o aggiorna l'installazione esistente);
#   2. crea un ambiente Python isolato con PyMuPDF, openpyxl e PySide6 (se Python manca, lo scarica li' dentro);
#   3. scarica il modello OCR italiano (2,6 MB, impronta SHA-256 verificata);
#   4. installa CLINER, il modello di Clin per i dati senza etichetta (circa 800 MB, impronta SHA-256 verificata);
#   5. crea l'icona Clin sul Desktop e apre l'app.
# Senza il modello:  $env:CLIN_CLINER = "0"  prima del comando.
# I documenti non passano mai da qui: la rete serve solo per scaricare il programma.
$ErrorActionPreference = "Stop"
Write-Host "`nClin - installazione app desktop per Windows`n" -ForegroundColor White

$base = Join-Path $env:USERPROFILE ".clin"
$dest = Join-Path $base "app"
$zip = Join-Path $env:TEMP "clin-main.zip"
$tmp = Join-Path $env:TEMP "clin-extract"
New-Item -ItemType Directory -Force -Path $base | Out-Null

# Python 3.10 o successivo: quello del computer, oppure uno solo per Clin in .clin\python (con uv)
$py = $null
try {
  # il "python" di Windows senza Python e' un segnaposto che apre il Microsoft Store: in quel caso non stampa nulla
  $found = & python -c "import sys, venv, ensurepip; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
  if ($found -and (Test-Path $found)) { $py = $found }
} catch { }
if (-not $py) {
  Write-Host "Python per Clin (circa 30 MB, in $base\python)"
  $uv = Join-Path $base "uv\uv.exe"
  if (-not (Test-Path $uv)) {
    $env:UV_UNMANAGED_INSTALL = Join-Path $base "uv"
    # in un processo a parte: lo script di uv puo' chiudere la finestra
    & powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/0.9.18/install.ps1 | iex" | Out-Null
  }
  $env:UV_PYTHON_INSTALL_DIR = Join-Path $base "python"
  if (Test-Path $uv) {
    & $uv python install --quiet --no-bin 3.12
    $py = & $uv python find --managed-python 3.12
  }
  if (-not $py) { Write-Host "Download di Python non riuscito: controllare la rete e ripetere il comando." -ForegroundColor Red; return }
}

Write-Host "[1/5] Scaricamento di Clin in $dest"
Invoke-WebRequest -Uri "https://github.com/clin-app/clin/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive -Path $zip -DestinationPath $tmp -Force
foreach ($keep in ".venv", "models") {   # aggiornamento: ambiente Python e modello OCR restano
  if (Test-Path (Join-Path $dest $keep)) { Move-Item (Join-Path $dest $keep) (Join-Path $tmp "clin-main\$keep") }
}
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
Move-Item (Join-Path $tmp "clin-main") $dest
Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "[2/5] Ambiente Python e interfaccia grafica"
$vpy = Join-Path $dest ".venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { & $py -m venv (Join-Path $dest ".venv") }
& $vpy -m pip install -q --disable-pip-version-check --upgrade pip
& $vpy -m pip install -q --disable-pip-version-check "PyMuPDF>=1.24" "openpyxl>=3.1" "PySide6>=6.6"
if ($LASTEXITCODE -ne 0) { Write-Host "Installazione dei pacchetti Python non riuscita." -ForegroundColor Red; return }

Write-Host "[3/5] Modello OCR italiano (2,6 MB)"
& $vpy (Join-Path $dest "scripts\fetch_ocr_model.py") *> $null

if ($env:CLIN_CLINER -ne "0") {
  Write-Host "[4/5] Modello CLINER per nomi, strutture e codici senza etichetta (circa 800 MB, una volta sola)"
  & $vpy (Join-Path $dest "clin.py") ner installa
  if ($LASTEXITCODE -ne 0) { Write-Host "CLINER non installato: Clin funziona con le sole regole. Ripetere questo comando per riprovare." -ForegroundColor Yellow }
}

Write-Host "[5/5] Icona Clin sul Desktop"
$pyw = Join-Path $dest ".venv\Scripts\pythonw.exe"
$gui = Join-Path $dest "clin_gui.py"
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Clin.lnk"))
$lnk.TargetPath = $pyw
$lnk.Arguments = "`"$gui`""
$lnk.WorkingDirectory = $dest
$lnk.Description = "Clin - pseudonimizzazione locale"
$lnk.Save()

Write-Host "`nPronto: icona Clin sul Desktop. Apro l'app." -ForegroundColor Green
Start-Process $pyw -ArgumentList "`"$gui`"" -WorkingDirectory $dest
