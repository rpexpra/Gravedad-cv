<#
.SYNOPSIS
    Genera un respaldo completo (código Git + configuración local + datos Oracle 19c) de Newton ATS.
.DESCRIPTION
    Crea la carpeta backups/<Nombre>/ (ignorada en Git) con:
      - codigo_newton.zip (git archive de HEAD o etiqueta)
      - local_config/ (copia de data/config.json, .env, data/newton.db si existen; sin imprimir contenidos)
      - oracle_newton_ats_dump.json (exportación completa de MASTER_PROFILE y CV_VERSIONS)
      - opcionalmente newton_ats_dump.dmp/log si se indica -IncluirExpdp
      - manifest.json con metadatos, conteos, tamaños y hashes SHA-256
.EXAMPLE
    .\scripts\respaldo.ps1
    .\scripts\respaldo.ps1 -Nombre "v2.1-antes-de-refactor" -CrearTag
    .\scripts\respaldo.ps1 -Nombre "v2.0-pre-ats-template" -IncluirExpdp
#>
[CmdletBinding()]
param(
    [string]$Nombre = "",
    [switch]$CrearTag,
    [switch]$IncluirExpdp
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$ToolScript = Join-Path $RepoRoot "scripts\oracle_backup_tool.py"

if (-not (Test-Path $PythonExe)) {
    throw "No se encontró el entorno virtual en $PythonExe"
}
if (-not (Test-Path $ToolScript)) {
    throw "No se encontró la herramienta auxiliar en $ToolScript"
}

if ([string]::IsNullOrWhiteSpace($Nombre)) {
    $Nombre = "snapshot-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
}
if ($Nombre -match '[\\/:*?"<>|]') {
    throw "El nombre de respaldo contiene caracteres inválidos: $Nombre"
}

$BakDir = Join-Path $RepoRoot "backups\$Nombre"
$CfgDir = Join-Path $BakDir "local_config"
New-Item -ItemType Directory -Force -Path $CfgDir | Out-Null

$CommitHash = (git rev-parse HEAD).Trim()
$CommitShort = (git rev-parse --short HEAD).Trim()
$BranchName = (git rev-parse --abbrev-ref HEAD).Trim()
$DirtyLines = @(git status --porcelain)
$HasUncommitted = $DirtyLines.Count -gt 0

$TagUsed = ""
if ($CrearTag) {
    $existingTag = git tag -l $Nombre
    if ([string]::IsNullOrWhiteSpace($existingTag)) {
        git tag -a $Nombre -m "Respaldo Newton ATS ($Nombre) en commit $CommitShort" HEAD
        if ($LASTEXITCODE -ne 0) { throw "No se pudo crear la etiqueta Git $Nombre" }
    }
    $TagUsed = $Nombre
} else {
    $exactTag = (git tag --points-at HEAD | Select-Object -First 1)
    if (-not [string]::IsNullOrWhiteSpace($exactTag)) {
        $TagUsed = $exactTag.Trim()
    }
}

Write-Host "=== Respaldo Newton ATS: $Nombre ===" -ForegroundColor Cyan
Write-Host "Commit: $CommitShort ($BranchName)"
if ($TagUsed) {
    Write-Host "Tag Git: $TagUsed"
}
if ($HasUncommitted) {
    Write-Warning "Hay cambios sin commitear; codigo_newton.zip contendrá únicamente el estado commiteado en HEAD."
}

# 1. Archivo ZIP del código fuente
$ArchiveRef = if ($TagUsed) { $TagUsed } else { "HEAD" }
$ZipPath = Join-Path $BakDir "codigo_newton.zip"
git archive --format=zip --output="$ZipPath" $ArchiveRef
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $ZipPath)) {
    throw "Falló la creación de $ZipPath"
}
Write-Host "[OK] Código fuente archivado: codigo_newton.zip" -ForegroundColor Green

# 2. Copia de configuración local (sin mostrar contenidos)
$ConfigSources = @("data/config.json", ".env", "data/newton.db")
$CopiedConfigs = @()
foreach ($rel in $ConfigSources) {
    $srcPath = Join-Path $RepoRoot $rel
    if (Test-Path $srcPath) {
        Copy-Item -Path $srcPath -Destination $CfgDir -Force
        $CopiedConfigs += $rel
        Write-Host "[OK] Config local copiada: $rel" -ForegroundColor Green
    }
}

# 3. Exportación completa de Oracle 19c a JSON
$DumpJsonPath = Join-Path $BakDir "oracle_newton_ats_dump.json"
$BackupRaw = & $PythonExe $ToolScript backup --output $DumpJsonPath --tag $TagUsed --commit $CommitHash
if ($LASTEXITCODE -ne 0) {
    throw "Falló la exportación JSON de Oracle 19c."
}
$BackupResult = ($BackupRaw -join "`n") | ConvertFrom-Json
Write-Host "[OK] Oracle 19c exportado: MASTER_PROFILE=$($BackupResult.counts.master_profile), CV_VERSIONS=$($BackupResult.counts.cv_versions)" -ForegroundColor Green

# 4. Data Pump nativo opcional (solo con -IncluirExpdp)
$ExpdpInfo = @{
    ejecutado = $false
    exito     = $false
    nota      = "No solicitado (respaldo JSON cubre 100% de las tablas de NEWTON_ATS)."
}
if ($IncluirExpdp) {
    $containerCheck = docker ps --filter "name=^/oracle19c$" --format "{{.Names}}" 2>$null
    if ($containerCheck -eq "oracle19c") {
        $dmpName = "newton_ats_$($Nombre -replace '[^a-zA-Z0-9_]', '_').dmp"
        $logName = "newton_ats_$($Nombre -replace '[^a-zA-Z0-9_]', '_').log"
        $ExpdpInfo.ejecutado = $true
        try {
            $dirOut = @"
sqlplus -S / as sysdba <<'EOF'
ALTER SESSION SET CONTAINER=ORCLPDB1;
SET HEADING OFF FEEDBACK OFF PAGESIZE 0
SELECT directory_path FROM dba_directories WHERE directory_name = 'DATA_PUMP_DIR';
EXIT;
EOF
"@ | docker exec -i -e ORACLE_SID=ORCLCDB oracle19c bash -c "tr -d '\r' | bash -s"
            $dpDir = ($dirOut | Where-Object { $_ -match '^/' } | Select-Object -First 1).Trim()
            if (-not $dpDir) {
                throw "No se encontró DATA_PUMP_DIR en ORCLPDB1."
            }
            $expCmd = "expdp \`"/ as sysdba\`" DIRECTORY=DATA_PUMP_DIR DUMPFILE=$dmpName LOGFILE=$logName SCHEMAS=NEWTON_ATS REUSE_DUMPFILES=YES"
            $expCmd | docker exec -i -e ORACLE_SID=ORCLCDB -e ORACLE_PDB_SID=ORCLPDB1 oracle19c bash -c "tr -d '\r' | bash -s" | Out-Null
            if ($LASTEXITCODE -eq 0) {
                docker cp "oracle19c:$dpDir/$dmpName" (Join-Path $BakDir $dmpName) | Out-Null
                docker cp "oracle19c:$dpDir/$logName" (Join-Path $BakDir $logName) | Out-Null
                $ExpdpInfo.exito = $true
                $ExpdpInfo.archivo_dmp = $dmpName
                $ExpdpInfo.archivo_log = $logName
                $ExpdpInfo.nota = "Exportación nativa Oracle Data Pump (expdp) completada."
                Write-Host "[OK] Dump nativo Oracle copiado: $dmpName" -ForegroundColor Green
            } else {
                $ExpdpInfo.nota = "expdp terminó con código $LASTEXITCODE; respaldo JSON completo disponible."
                Write-Warning $ExpdpInfo.nota
            }
        } catch {
            $ExpdpInfo.nota = "expdp omitido: $($_.Exception.Message). Respaldo JSON completo disponible."
            Write-Warning $ExpdpInfo.nota
        }
    } else {
        $ExpdpInfo.nota = "Contenedor oracle19c no disponible; respaldo JSON completo disponible."
        Write-Warning $ExpdpInfo.nota
    }
}

# 5. Verificación de integridad (ZIP + JSON vs Oracle)
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
$zipEntries = $zip.Entries.Count
$zip.Dispose()
if ($zipEntries -le 0) {
    throw "codigo_newton.zip está vacío."
}

$VerifyRaw = & $PythonExe $ToolScript verify --input $DumpJsonPath
if ($LASTEXITCODE -ne 0) {
    throw "Falló la verificación de integridad contra Oracle 19c."
}
$VerifyResult = ($VerifyRaw -join "`n") | ConvertFrom-Json
if (-not $VerifyResult.ok) {
    throw "Los conteos/IDs del respaldo JSON no coinciden con Oracle 19c."
}
Write-Host "[OK] Integridad verificada (ZIP: $zipEntries archivos, JSON coincide con Oracle)" -ForegroundColor Green

# 6. Generación de manifest.json (sin incluir secretos)
$FilesList = @()
Get-ChildItem -Path $BakDir -File -Recurse | Sort-Object FullName | ForEach-Object {
    $relPath = $_.FullName.Substring($BakDir.Length).TrimStart('\', '/').Replace('\', '/')
    $hash = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $FilesList += [ordered]@{
        path       = $relPath
        size_bytes = $_.Length
        sha256     = $hash
    }
}

$Manifest = [ordered]@{
    nombre               = $Nombre
    fecha_hora           = (Get-Date).ToString("o")
    git                  = [ordered]@{
        commit                = $CommitHash
        commit_corto          = $CommitShort
        rama                  = $BranchName
        tag                   = $TagUsed
        cambios_sin_commitear = $HasUncommitted
    }
    oracle               = [ordered]@{
        motor             = "Oracle Database 19c"
        instancia         = $BackupResult.instancia
        esquema           = $BackupResult.schema_user
        tablas            = $BackupResult.tables
        master_profile    = $BackupResult.counts.master_profile
        cv_versions       = $BackupResult.counts.cv_versions
        dump_json_sha256  = $BackupResult.sha256
        expdp             = $ExpdpInfo
    }
    codigo_zip_entradas  = $zipEntries
    config_local_copiada = $CopiedConfigs
    verificado           = $true
    archivos             = $FilesList
}

$ManifestPath = Join-Path $BakDir "manifest.json"
$Manifest | ConvertTo-Json -Depth 8 | Set-Content -Path $ManifestPath -Encoding UTF8

Write-Host "[OK] Respaldo completado en: $BakDir" -ForegroundColor Cyan
Write-Host "     Manifest: $ManifestPath"
