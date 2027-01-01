<#
.SYNOPSIS
    Restaura Newton ATS (código Git y/o base de datos Oracle 19c) desde una etiqueta o carpeta de respaldo.
.DESCRIPTION
    Permite restaurar:
      - Código con Git creando antes una rama de resguardo de los cambios actuales (y stash si el árbol está sucio).
      - Datos de Oracle 19c (MASTER_PROFILE y CV_VERSIONS) de forma idempotente desde oracle_newton_ats_dump.json.
      - Opcionalmente configuración local (-RestaurarConfig) y poda de versiones posteriores (-PodarBD).
.EXAMPLE
    .\scripts\restaurar_version.ps1 -Tag "v2.0-pre-ats-template" -CarpetaRespaldo "backups/v2.0-pre-ats-template"
    .\scripts\restaurar_version.ps1 -Tag "v2.0-pre-ats-template" -SoloCodigo
    .\scripts\restaurar_version.ps1 -CarpetaRespaldo "backups/v2.0-pre-ats-template" -SoloBD
    .\scripts\restaurar_version.ps1 -CarpetaRespaldo "backups/v2.0-pre-ats-template" -SoloBD -PodarBD
#>
[CmdletBinding()]
param(
    [string]$Tag = "",
    [string]$CarpetaRespaldo = "",
    [switch]$SoloBD,
    [switch]$SoloCodigo,
    [switch]$PodarBD,
    [switch]$RestaurarConfig,
    [switch]$SinConfirmar
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($SoloBD -and $SoloCodigo) {
    throw "No puedes combinar -SoloBD y -SoloCodigo al mismo tiempo."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$ToolScript = Join-Path $RepoRoot "scripts\oracle_backup_tool.py"

$DoCodigo = -not $SoloBD
$DoBD = -not $SoloCodigo

# Resolver carpeta de respaldo
$ResolvedBakDir = ""
if (-not [string]::IsNullOrWhiteSpace($CarpetaRespaldo)) {
    if ([System.IO.Path]::IsPathRooted($CarpetaRespaldo)) {
        $ResolvedBakDir = $CarpetaRespaldo
    } else {
        $ResolvedBakDir = Join-Path $RepoRoot $CarpetaRespaldo
    }
} elseif (-not [string]::IsNullOrWhiteSpace($Tag)) {
    $candidate = Join-Path $RepoRoot "backups\$Tag"
    if (Test-Path $candidate) {
        $ResolvedBakDir = $candidate
    }
}

$Manifest = $null
if ($ResolvedBakDir -and (Test-Path (Join-Path $ResolvedBakDir "manifest.json"))) {
    $Manifest = Get-Content (Join-Path $ResolvedBakDir "manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
}

# Resolver referencia Git destino
$TargetRef = $Tag
if ($DoCodigo -and [string]::IsNullOrWhiteSpace($TargetRef) -and $Manifest) {
    if ($Manifest.git.tag) {
        $TargetRef = $Manifest.git.tag
    } elseif ($Manifest.git.commit) {
        $TargetRef = $Manifest.git.commit
    }
}

if ($DoCodigo -and [string]::IsNullOrWhiteSpace($TargetRef)) {
    throw "Debes indicar -Tag (o una -CarpetaRespaldo con manifest.json) para restaurar el código."
}

$DumpFile = ""
if ($DoBD) {
    if (-not $ResolvedBakDir -or -not (Test-Path $ResolvedBakDir)) {
        throw "Debes indicar una -CarpetaRespaldo válida que contenga oracle_newton_ats_dump.json."
    }
    $DumpFile = Join-Path $ResolvedBakDir "oracle_newton_ats_dump.json"
    if (-not (Test-Path $DumpFile)) {
        throw "No se encontró oracle_newton_ats_dump.json en $ResolvedBakDir"
    }
    if (-not (Test-Path $PythonExe)) {
        throw "No se encontró el entorno virtual en $PythonExe"
    }
    if (-not (Test-Path $ToolScript)) {
        throw "No se encontró la herramienta auxiliar en $ToolScript"
    }
}

Write-Host "=== Plan de restauración Newton ATS ===" -ForegroundColor Cyan
if ($DoCodigo) { Write-Host " - Código Git: restaurar a '$TargetRef' (creando rama de resguardo previa)" }
if ($DoBD)     {
    $modoBD = if ($PodarBD) { "idempotente + poda de versiones posteriores" } else { "idempotente (sin borrar versiones extra)" }
    Write-Host " - Oracle 19c: restaurar desde '$DumpFile' [$modoBD]"
}
if ($RestaurarConfig) { Write-Host " - Config local: restaurar desde local_config/ (resguardando archivos actuales)" }

if (-not $SinConfirmar) {
    $resp = Read-Host "¿Deseas continuar? (s/N)"
    if ($resp -notmatch '^(s|S|si|SI|sí|SÍ|y|Y)$') {
        Write-Host "Restauración cancelada." -ForegroundColor Yellow
        exit 0
    }
}

# 1. Restaurar código Git de forma segura
if ($DoCodigo) {
    git rev-parse --verify "$TargetRef^{commit}" *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "La referencia Git '$TargetRef' no existe localmente."
    }

    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $safetyBranch = "resguardo-pre-restore-$stamp"
    git branch $safetyBranch HEAD
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo crear la rama de resguardo $safetyBranch"
    }
    Write-Host "[OK] Rama de resguardo creada: $safetyBranch" -ForegroundColor Green

    $dirty = @(git status --porcelain)
    if ($dirty.Count -gt 0) {
        $stashMsg = "resguardo-pre-restore-$stamp"
        git stash push -u -m $stashMsg | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudieron guardar los cambios sin commitear en stash."
        }
        Write-Host "[OK] Cambios locales guardados en git stash ('$stashMsg')" -ForegroundColor Yellow
    }

    git checkout $TargetRef
    if ($LASTEXITCODE -ne 0) {
        throw "Error al ejecutar git checkout $TargetRef"
    }
    Write-Host "[OK] Código restaurado a: $TargetRef" -ForegroundColor Green
}

# 2. Restaurar datos en Oracle 19c (idempotente)
if ($DoBD) {
    $argsList = @($ToolScript, "restore", "--input", $DumpFile)
    if ($PodarBD) { $argsList += "--prune" }
    $RestoreRaw = & $PythonExe @argsList
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la restauración en Oracle 19c."
    }
    $RestoreResult = ($RestoreRaw -join "`n") | ConvertFrom-Json
    Write-Host "[OK] Oracle 19c restaurado: MASTER_PROFILE=$($RestoreResult.final_counts_in_oracle.master_profile), CV_VERSIONS=$($RestoreResult.final_counts_in_oracle.cv_versions) (podadas=$($RestoreResult.restored.cv_versions_pruned))" -ForegroundColor Green
}

# 3. Restaurar configuración local solo si se pidió explícitamente
if ($RestaurarConfig) {
    if (-not $ResolvedBakDir) {
        throw "Necesitas indicar -CarpetaRespaldo para usar -RestaurarConfig."
    }
    $srcCfg = Join-Path $ResolvedBakDir "local_config"
    if (-not (Test-Path $srcCfg)) {
        throw "No existe $srcCfg"
    }
    $stampCfg = Get-Date -Format "yyyyMMdd-HHmmss"
    $prevCfgDir = Join-Path $RepoRoot "backups\pre-restore-config-$stampCfg"
    New-Item -ItemType Directory -Force -Path $prevCfgDir | Out-Null

    $map = @{
        "config.json" = "data/config.json"
        ".env"        = ".env"
        "newton.db"   = "data/newton.db"
    }
    foreach ($name in $map.Keys) {
        $src = Join-Path $srcCfg $name
        $dst = Join-Path $RepoRoot $map[$name]
        if (Test-Path $src) {
            if (Test-Path $dst) {
                Copy-Item -Path $dst -Destination (Join-Path $prevCfgDir $name) -Force
            }
            $dstParent = Split-Path -Parent $dst
            New-Item -ItemType Directory -Force -Path $dstParent | Out-Null
            Copy-Item -Path $src -Destination $dst -Force
            Write-Host "[OK] Config restaurada: $($map[$name]) (resguardo previo en $prevCfgDir)" -ForegroundColor Green
        }
    }
}

# 4. Aviso sobre reinicio del servidor Newton ATS
$serverProcs = Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'uvicorn|app\.main|Newton' }
if ($serverProcs) {
    Write-Warning "Se detectaron procesos Python/uvicorn de Newton activos. Reinícialos para aplicar cambios (detén el proceso y ejecuta .\iniciar.bat)."
} else {
    Write-Host "[INFO] No se detectó servidor activo. Inicia Newton ATS cuando gustes con: .\iniciar.bat" -ForegroundColor Cyan
}

Write-Host "=== Restauración finalizada ===" -ForegroundColor Cyan
