# kronos-pc v1 — instalador para el PC de Orlando (tarjeta NVIDIA). Solo lee datos y proyecta: nunca envía órdenes.
# Uso (PowerShell, en la carpeta donde descomprimiste el paquete):
#   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
$ErrorActionPreference = "Stop"
$Dest = Join-Path $HOME "KronosPC"
$Aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
function Ok($m) { Write-Host "  [OK] $m" -ForegroundColor Green }
function Info($m) { Write-Host "  ...  $m" -ForegroundColor Cyan }
function Fallo($m) { Write-Host "  [X]  $m" -ForegroundColor Red; exit 1 }

Write-Host ""; Write-Host "== Kronos en tu tarjeta gráfica (kronos-pc v1) ==" -ForegroundColor Yellow
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) { Fallo "No encuentro nvidia-smi: instala o actualiza el driver de NVIDIA" }
foreach ($f in "kronos_pc.py", "sim.py", "iniciar.bat") { if (-not (Test-Path (Join-Path $Aqui $f))) { Fallo "Falta $f junto al instalador (descomprime todo el paquete)" } }
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
Ok "Carpeta $Dest"

# 1. uv (instala Python 3.12 aparte; no toca tu Python 3.14)
$uv = Join-Path $HOME ".local\bin\uv.exe"
if (-not (Test-Path $uv)) {
  Info "Instalando uv (gestor de Python)"
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}
if (-not (Test-Path $uv)) { Fallo "No pude instalar uv" }
Ok "uv"

# 2. Código de Kronos (GitHub oficial)
if (-not (Test-Path (Join-Path $Dest "Kronos\model\kronos.py"))) {
  Info "Descargando Kronos de GitHub"
  $zip = Join-Path $env:TEMP "kronos.zip"; $tmp = Join-Path $env:TEMP "kronos_x"
  Invoke-WebRequest "https://github.com/shiyu-coder/Kronos/archive/refs/heads/master.zip" -OutFile $zip
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
  Expand-Archive $zip -DestinationPath $tmp -Force
  Move-Item (Join-Path $tmp "Kronos-master") (Join-Path $Dest "Kronos")
  Remove-Item $zip, $tmp -Recurse -Force
}
Ok "Kronos"

# 3. Python 3.12 + PyTorch con CUDA + dependencias
$py = Join-Path $Dest ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Info "Creando entorno Python 3.12"; & $uv venv --python 3.12 (Join-Path $Dest ".venv"); if ($LASTEXITCODE) { Fallo "No pude crear el entorno" } }
Info "Instalando PyTorch con CUDA (descarga grande, unos minutos)"
& $uv pip install --python $py torch --index-url https://download.pytorch.org/whl/cu128
if ($LASTEXITCODE) { Fallo "No pude instalar PyTorch" }
& $uv pip install --python $py numpy pandas "einops==0.8.1" "huggingface_hub==0.33.1" "safetensors==0.6.2" tqdm yfinance tzdata
if ($LASTEXITCODE) { Fallo "No pude instalar las dependencias" }
& $py -c "import torch,sys; ok=torch.cuda.is_available(); print('  GPU:', torch.cuda.get_device_name(0) if ok else 'NO DISPONIBLE'); sys.exit(0 if ok else 1)"
if ($LASTEXITCODE) { Fallo "PyTorch no ve la tarjeta gráfica (revisa el driver de NVIDIA)" }
Ok "PyTorch ve la GPU"

# 4. Programa
Copy-Item (Join-Path $Aqui "kronos_pc.py") $Dest -Force
Copy-Item (Join-Path $Aqui "sim.py") $Dest -Force
Copy-Item (Join-Path $Aqui "iniciar.bat") $Dest -Force
Ok "kronos_pc.py e iniciar.bat"

# 5. Configuración con el token (se queda solo en este PC; no se muestra en pantalla)
$cfg = Join-Path $Dest "config.json"
if (-not (Test-Path $cfg)) {
  $sec = Read-Host "Pega el token KRONOS_PC_TOKEN que te mostró el VPS (no se verá al pegarlo)" -AsSecureString
  $tok = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)).Trim()
  if ($tok.Length -lt 32) { Fallo "El token parece incompleto (debe tener 64 caracteres)" }
  $json = @{ url = "https://opciones.aidesing.com"; token = $tok; tickers = @("SPY", "QQQ", "IWM"); trayectorias = 60; modelo = "NeoQuasar/Kronos-small" } | ConvertTo-Json
  [IO.File]::WriteAllText($cfg, $json, (New-Object Text.UTF8Encoding $false))
}
Ok "config.json"

# 6. Prueba: proyecta el último día desde las 11:00 en la GPU (no envía nada)
Info "Prueba en la GPU (la primera vez descarga el modelo, ~100 MB)"
Push-Location $Dest; & $py kronos_pc.py --prueba; Pop-Location

# 7. Arranque automático al iniciar sesión (opcional)
$r = Read-Host "¿Quieres que Kronos arranque solo al iniciar sesión en Windows? (s/n)"
if ($r -match '^[sS]') {
  $lnk = Join-Path ([Environment]::GetFolderPath("Startup")) "Kronos PC.lnk"
  $w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut($lnk); $s.TargetPath = (Join-Path $Dest "iniciar.bat"); $s.WorkingDirectory = $Dest; $s.Save()
  Ok "Arranca al iniciar sesión ($lnk)"
}
Write-Host ""; Write-Host "Listo. Para arrancar ahora: doble clic en $Dest\iniciar.bat (deja la ventana abierta en horario de mercado)." -ForegroundColor Yellow
