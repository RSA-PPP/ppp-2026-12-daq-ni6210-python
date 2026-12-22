<#
.SYNOPSIS
  Crea el entorno virtual .venv del proyecto e instala sus dependencias.
.DESCRIPTION
  Uso:  powershell -ExecutionPolicy Bypass -File .\instalar_entorno.ps1
  Si .venv ya existe se reutiliza. El controlador NI-DAQmx de National
  Instruments se instala aparte; sin el, la interfaz trabaja en simulacion.
.PARAMETER Python
  Ruta o comando del Python base (3.10 o posterior) para crear .venv.
#>
param([string]$Python = "")

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonVenv = Join-Path $raiz ".venv\Scripts\python.exe"
$requisitos = Join-Path $raiz "python\requirements.txt"

function Invoke-Comprobado {
    param([string]$Exe, [string[]]$Argumentos, [string]$Mensaje)
    & $Exe @Argumentos
    if ($LASTEXITCODE -ne 0) { throw "$Mensaje (codigo $LASTEXITCODE)." }
}

if (-not (Test-Path $pythonVenv)) {
    $previos = @()
    if (-not $Python) {
        if (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py"; $previos = @("-3") }
        elseif (Get-Command python -ErrorAction SilentlyContinue) { $Python = "python" }
        else { throw "No se encontro Python 3.10 o posterior. Instalelo desde https://www.python.org/downloads/" }
    }
    $comprobar = $previos + @("-c", "import sys; sys.exit(sys.version_info < (3, 10))")
    Invoke-Comprobado $Python $comprobar "Se requiere Python 3.10 o posterior"
    Write-Host "Creando .venv..."
    Invoke-Comprobado $Python ($previos + @("-m", "venv", (Join-Path $raiz ".venv"))) "No se pudo crear .venv"
} else {
    Write-Host "Se reutiliza el entorno .venv existente."
}

Write-Host "Instalando dependencias..."
Invoke-Comprobado $pythonVenv @("-m", "pip", "install", "--upgrade", "pip") "Fallo la actualizacion de pip"
Invoke-Comprobado $pythonVenv @("-m", "pip", "install", "-r", $requisitos) "Fallo la instalacion de dependencias"
Invoke-Comprobado $pythonVenv @("-m", "pip", "check") "Hay dependencias en conflicto"

Write-Host "Verificando nidaqmx y PySide6..."
$verificacion = "import nidaqmx, PySide6, pyqtgraph; print('PySide6', PySide6.__version__, '| pyqtgraph', pyqtgraph.__version__, '| nidaqmx importado')"
Invoke-Comprobado $pythonVenv @("-c", $verificacion) "No se pudieron importar nidaqmx y PySide6"

# La tarjeta y el controlador son opcionales: su ausencia solo genera un aviso.
$dispositivos = "from nidaqmx.system import System; d = [(x.name, x.product_type) for x in System.local().devices]; print('Dispositivos NI:', d or 'ninguno conectado')"
$ErrorActionPreference = "Continue"
& $pythonVenv -c $dispositivos 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Controlador NI-DAQmx no disponible. Instalelo desde ni.com para usar la NI USB-6210; mientras tanto la interfaz funciona en simulacion."
}
Write-Host "Entorno listo. Ejecute iniciar_gui.bat para abrir la interfaz."
exit 0
