# Clin - installazione dell'app desktop per Windows, in un comando da incollare in PowerShell:
#
#   irm https://clin-app.github.io/clin/install.ps1 | iex
#
# Niente file da scaricare dal browser: Windows non mostra l'avviso «Windows ha protetto il PC».
# Tutto nella cartella dell'utente (nessun permesso di amministratore):
#   1. scarica Clin in %USERPROFILE%\.clin\app (o aggiorna l'installazione esistente);
#   2. crea un ambiente Python isolato con PyMuPDF, openpyxl e PySide6;
#   3. scarica il modello OCR italiano (2,6 MB, impronta SHA-256 verificata);
#   4. crea l'icona Clin sul Desktop e apre l'app.
# I documenti non passano mai da qui: la rete serve solo per scaricare il programma.
$ErrorActionPreference = "Stop"
Write-Host "`nClin - installazione app desktop per Windows`n" -ForegroundColor White

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py -or -not (& python -c "import sys; print(sys.version_info >= (3, 10))" 2>$null | Select-String True)) {
  Write-Host "Serve Python 3.10 o successivo. Si apre la pagina ufficiale: installarlo spuntando «Add Python to PATH», poi ripetere il comando." -ForegroundColor Red
  Start-Process "https://www.python.org/downloads/windows/"
  return
}

$base = Join-Path $env:USERPROFILE ".clin"
$dest = Join-Path $base "app"
$zip = Join-Path $env:TEMP "clin-main.zip"
$tmp = Join-Path $env:TEMP "clin-extract"
New-Item -ItemType Directory -Force -Path $base | Out-Null

Write-Host "[1/4] Scaricamento di Clin in $dest"
Invoke-WebRequest -Uri "https://github.com/clin-app/clin/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive -Path $zip -DestinationPath $tmp -Force
foreach ($keep in ".venv", "models") {   # aggiornamento: ambiente Python e modello OCR restano
  if (Test-Path (Join-Path $dest $keep)) { Move-Item (Join-Path $dest $keep) (Join-Path $tmp "clin-main\$keep") }
}
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
Move-Item (Join-Path $tmp "clin-main") $dest
Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "[2/4] Ambiente Python e interfaccia grafica"
$vpy = Join-Path $dest ".venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { & python -m venv (Join-Path $dest ".venv") }
& $vpy -m pip install -q --disable-pip-version-check --upgrade pip
& $vpy -m pip install -q --disable-pip-version-check "PyMuPDF>=1.24" "openpyxl>=3.1" "PySide6>=6.6"
if ($LASTEXITCODE -ne 0) { Write-Host "Installazione dei pacchetti Python non riuscita." -ForegroundColor Red; return }

Write-Host "[3/4] Modello OCR italiano (2,6 MB)"
& $vpy (Join-Path $dest "scripts\fetch_ocr_model.py") *> $null

Write-Host "[4/4] Icona Clin sul Desktop"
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
