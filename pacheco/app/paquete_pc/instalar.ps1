# pacheco-pc v1 — instalador para el PC de Orlando. Solo lee el estado, toma capturas y abre programas de TU lista.
# Uso (PowerShell, en la carpeta donde descomprimiste el paquete):
#   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
$ErrorActionPreference = "Stop"
$Dest = Join-Path $HOME "PachecoPC"
$Aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
function Ok($m) { Write-Host "  [OK] $m" -ForegroundColor Green }
function Info($m) { Write-Host "  ...  $m" -ForegroundColor Cyan }
function Fallo($m) { Write-Host "  [X]  $m" -ForegroundColor Red; exit 1 }

Write-Host ""; Write-Host "== Pacheco en tu PC (pacheco-pc v1) ==" -ForegroundColor Yellow
foreach ($f in "pacheco_pc.py", "iniciar.bat") { if (-not (Test-Path (Join-Path $Aqui $f))) { Fallo "Falta $f junto al instalador (descomprime todo el paquete)" } }
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
Ok "Carpeta $Dest"

# 1. uv (ya lo tienes si instalaste Kronos; instala Python 3.12 aparte y no toca tu Python 3.14)
$uv = Join-Path $HOME ".local\bin\uv.exe"
if (-not (Test-Path $uv)) {
  Info "Instalando uv (gestor de Python)"
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}
if (-not (Test-Path $uv)) { Fallo "No pude instalar uv" }
Ok "uv"

# 2. Entorno Python 3.12 con lo mínimo: psutil (estado del PC) y pillow (capturas)
$py = Join-Path $Dest ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Info "Creando entorno Python 3.12"; & $uv venv --python 3.12 (Join-Path $Dest ".venv"); if ($LASTEXITCODE) { Fallo "No pude crear el entorno" } }
& $uv pip install --python $py psutil pillow
if ($LASTEXITCODE) { Fallo "No pude instalar psutil y pillow" }
Ok "Dependencias"

# 3. Programa
Copy-Item (Join-Path $Aqui "pacheco_pc.py") $Dest -Force
Copy-Item (Join-Path $Aqui "iniciar.bat") $Dest -Force
Ok "pacheco_pc.py e iniciar.bat"

# 4. Configuración: la LISTA de programas que Pacheco puede abrir. Edítala cuando quieras (config.json).
$cfg = Join-Path $Dest "config.json"
if (-not (Test-Path $cfg)) {
  $apps = [ordered]@{
    "calculadora"       = @{ ruta = "calc.exe";     descripcion = "Calculadora" }
    "bloc de notas"     = @{ ruta = "notepad.exe";  descripcion = "Bloc de notas" }
    "explorador"        = @{ ruta = "explorer.exe"; descripcion = "Explorador de archivos" }
    "oficina"           = @{ ruta = "https://opciones.aidesing.com/oficina/"; descripcion = "Oficina de trading en el navegador" }
    "kronos"            = @{ ruta = "%USERPROFILE%\KronosPC\iniciar.bat"; descripcion = "Kronos en la tarjeta gráfica" }
  }
  $json = [ordered]@{ url = "https://opciones.aidesing.com/agente-pc"; nombre = $env:COMPUTERNAME; token = ""; apps = $apps } | ConvertTo-Json -Depth 5
  [IO.File]::WriteAllText($cfg, $json, (New-Object Text.UTF8Encoding $false))
}
Ok "config.json (lista de programas permitidos)"

# 5. Prueba local: muestra el estado que enviaría (no usa la red)
Info "Prueba del estado del PC"
Push-Location $Dest; & $py pacheco_pc.py --estado; Pop-Location
if ($LASTEXITCODE) { Fallo "La prueba falló: copia el mensaje de arriba y pégaselo a Claude" }

# 6. Arranque automático al iniciar sesión (opcional; la captura necesita tu sesión abierta)
$r = Read-Host "¿Quieres que Pacheco arranque solo al iniciar sesión en Windows? (s/n)"
if ($r -match '^[sS]') {
  $lnk = Join-Path ([Environment]::GetFolderPath("Startup")) "Pacheco PC.lnk"
  $w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut($lnk); $s.TargetPath = (Join-Path $Dest "iniciar.bat"); $s.WorkingDirectory = $Dest; $s.WindowStyle = 7; $s.Save()
  Ok "Arranca al iniciar sesión ($lnk)"
}
Write-Host ""; Write-Host "Listo. Para arrancar ahora: doble clic en $Dest\iniciar.bat" -ForegroundColor Yellow
Write-Host "La primera vez mostrará un CÓDIGO de 6 cifras: apruébalo en Pacheco (tarjeta 'Tu PC pide emparejarse')." -ForegroundColor Yellow
