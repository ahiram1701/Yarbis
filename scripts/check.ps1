$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$CheckBackupRoot = Join-Path ([IO.Path]::GetTempPath()) ("yarbis-check-" + [guid]::NewGuid().ToString("N"))
$ProtectedLocalPaths = @(
    "state.json",
    ".yarbis_runtime\activity.log",
    ".yarbis_runtime\events.jsonl",
    ".yarbis_runtime\memory_protection.json",
    ".yarbis_runtime\credentials",
    ".yarbis_runtime\coding_proposals",
    ".yarbis_runtime\calendar",
    ".yarbis_runtime\browser",
    ".yarbis_runtime\voice",
    ".yarbis_instances",
    ".yarbis_checkpoints"
)
$ProtectedPathExists = @{}
$ExitCode = 0

function Copy-ProtectedPath([string]$SourceRoot, [string]$DestinationRoot, [string]$RelativePath) {
    $source = Join-Path $SourceRoot $RelativePath
    $destination = Join-Path $DestinationRoot $RelativePath
    if (-not (Test-Path -LiteralPath $source)) {
        return
    }

    $destinationParent = Split-Path -Parent $destination
    if ($destinationParent) {
        New-Item -ItemType Directory -Force -Path $destinationParent | Out-Null
    }

    $item = Get-Item -LiteralPath $source -Force
    if ($item.PSIsContainer) {
        New-Item -ItemType Directory -Force -Path $destination | Out-Null
        & robocopy $source $destination /E /XD service_host /NFL /NDL /NJH /NJS /NP | Out-Null
        $robocopyExitCode = $LASTEXITCODE
        if ($robocopyExitCode -gt 7) {
            throw "No pude copiar ruta protegida $source a $destination (robocopy exit=$robocopyExitCode)."
        }
    }
    else {
        Copy-Item -LiteralPath $source -Destination $destination -Force
    }
}

function Backup-LocalStateForChecks {
    New-Item -ItemType Directory -Force -Path $CheckBackupRoot | Out-Null
    foreach ($relativePath in $ProtectedLocalPaths) {
        $source = Join-Path $RepoRoot $relativePath
        $exists = Test-Path -LiteralPath $source
        $script:ProtectedPathExists[$relativePath] = $exists
        if ($exists) {
            Copy-ProtectedPath $RepoRoot $CheckBackupRoot $relativePath
        }
    }
}

function Remove-ProtectedPathIfCreated([string]$RelativePath) {
    $target = Join-Path $RepoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $target)) {
        return
    }

    $resolvedTarget = (Resolve-Path -LiteralPath $target).Path
    $resolvedRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
    if (-not $resolvedTarget.StartsWith($resolvedRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Ruta protegida fuera del repo: $resolvedTarget"
    }

    Remove-Item -LiteralPath $resolvedTarget -Recurse -Force
}

function Restore-LocalStateAfterChecks {
    foreach ($relativePath in $ProtectedLocalPaths) {
        if ($ProtectedPathExists.ContainsKey($relativePath) -and -not $ProtectedPathExists[$relativePath]) {
            Remove-ProtectedPathIfCreated $relativePath
            continue
        }

        Copy-ProtectedPath $CheckBackupRoot $RepoRoot $relativePath
    }

    if (Test-Path -LiteralPath $CheckBackupRoot) {
        Remove-Item -LiteralPath $CheckBackupRoot -Recurse -Force
    }
}

function Invoke-ValidationChecks {
    # Toda salida no capturada de una funcion forma parte de su valor de retorno.
    # La de los ejecutables va a Out-Host para que la funcion devuelva solo el
    # codigo de salida: si no, la salida de unittest/dotnet se mezclaba con el
    # codigo y un fallo de tests podia acabar en exit 0.
    # Ruff viene en el extra [dev]; si no esta instalado (instalacion de usuario
    # que solo tiene requirements.txt) se omite para no bloquear actualizaciones.
    # Se pregunta con find_spec y sin redirigir stderr: en Windows PowerShell 5.1,
    # con ErrorActionPreference=Stop, redirigir el stderr de un ejecutable nativo
    # convierte "No module named ruff" en un error que aborta el script.
    & $Python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('ruff') else 1)"
    if ($LASTEXITCODE -eq 0) {
        & $Python -m ruff check . | Out-Host
        if ($LASTEXITCODE -ne 0) {
            return $LASTEXITCODE
        }
    }
    else {
        Write-Host "Ruff no instalado; se omite el lint (pip install -e .[dev])."
    }

    & $Python -m unittest discover -s tests | Out-Host
    if ($LASTEXITCODE -ne 0) {
        return $LASTEXITCODE
    }

    & dotnet build service_host\YarbisServiceHost.csproj | Out-Host
    if ($LASTEXITCODE -ne 0) {
        return $LASTEXITCODE
    }

    return 0
}

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Error "No encontre $Python. Crea el entorno con python -m venv .venv e instala requirements.txt."
}

Push-Location $RepoRoot
try {
    Backup-LocalStateForChecks
    $ExitCode = Invoke-ValidationChecks
}
finally {
    Restore-LocalStateAfterChecks
    Pop-Location
}

if ($ExitCode -ne 0) {
    exit $ExitCode
}
