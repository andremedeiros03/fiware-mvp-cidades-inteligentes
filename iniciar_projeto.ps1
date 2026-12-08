[CmdletBinding()]
param([switch]$NonInteractive)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$configuration = Join-Path $project '.env.backend'
$allowed = @('KEYROCK_URL','KEYROCK_REDIRECT_URI','KEYROCK_CLIENT_ID','KEYROCK_CLIENT_SECRET','LLM_PROVIDER','GEMINI_API_KEY','GEMINI_MODEL','GROQ_API_KEY','GROQ_MODEL','NST_NETWORK','ORION_URL','CRATE_URL')
if (Test-Path -LiteralPath $configuration) {
    foreach ($line in Get-Content -LiteralPath $configuration) {
        if (!$line.Trim() -or $line.TrimStart().StartsWith('#')) { continue }
        $key, $value = $line -split '=', 2
        $key = $key.Trim()
        if ($key -notin $allowed -or $null -eq $value) { throw 'Entrada invalida em .env.backend.' }
        $value = $value.Trim()
        if ($value.Length -gt 1 -and $value[0] -eq $value[-1] -and $value[0] -in @('"',"'")) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        if ($value -and ![Environment]::GetEnvironmentVariable($key, 'Process')) {
            [Environment]::SetEnvironmentVariable($key, $value, 'Process')
        }
    }
    Remove-Variable value -ErrorAction SilentlyContinue
}
if (!$env:LLM_PROVIDER) { $env:LLM_PROVIDER = 'gemini' }
if ($env:LLM_PROVIDER -notin @('gemini','groq')) { throw 'LLM_PROVIDER deve ser gemini ou groq.' }
if ($env:NST_NETWORK -and $env:NST_NETWORK -notin @('piloto-v1','zona-sul-v1')) { throw 'NST_NETWORK invalido.' }
if ($env:NST_NETWORK -eq 'zona-sul-v1') {
    foreach ($asset in @('natal.graphml','road_segments.json','boundaries.geojson')) {
        if (!(Test-Path -LiteralPath (Join-Path $project "geodata/output/zona-sul-v1/$asset"))) { throw "Inventario expandido sem $asset." }
    }
}
if ($env:KEYROCK_URL -and $env:KEYROCK_URL -notin @('http://localhost:3005','http://127.0.0.1:3005')) { throw 'KEYROCK_URL deve apontar para o Keyrock local.' }
if ($env:KEYROCK_REDIRECT_URI -and $env:KEYROCK_REDIRECT_URI -ne 'http://localhost:8000/auth/callback') { throw 'Callback Keyrock invalido.' }

function Find-Executable($name, $fallback) {
    $command = Get-Command $name -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    if ($fallback -and (Test-Path -LiteralPath $fallback)) { return $fallback }
    throw "Executavel ausente. Instale $name."
}

function Test-Port($port, $signature) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
    if (!$listeners) { return $false }
    foreach ($listener in $listeners) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
        if ($process.CommandLine -notlike "*$project*" -or $process.CommandLine -notlike "*$signature*") {
            throw "Porta $port ocupada por processo sem identificacao deste script. Confira o terminal do servico antes de reiniciar."
        }
    }
    Write-Host "Processo do projeto ja esta ouvindo na porta $port."
    return $true
}

$localPython = Join-Path $project '.venv-sprint1/Scripts/python.exe'
$python = if (Test-Path -LiteralPath $localPython) { $localPython } else { Find-Executable 'python.exe' $null }
$node = Find-Executable 'node.exe' (Join-Path $env:ProgramFiles 'nodejs/node.exe')
$npm = Find-Executable 'npm.cmd' (Join-Path (Split-Path $node) 'npm.cmd')
$docker = Find-Executable 'docker.exe' $null
& $docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Docker Desktop indisponivel.' }
foreach ($url in @('http://localhost:3005/auth/login','http://localhost:1026/version','http://localhost:4200/')) {
    try { Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 5 | Out-Null }
    catch { throw "Servico local indisponivel em $url. Inicie os Compose ja configurados." }
}
$backendRunning = Test-Port 8000 'uvicorn'
$frontendRunning = Test-Port 5173 'vite'
$expectedNetwork = if ($env:NST_NETWORK) { $env:NST_NETWORK } else { 'piloto-v1' }
if ($backendRunning) {
    try { $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 5 }
    catch { throw 'O FastAPI ativo nao respondeu. Confira o terminal do processo na porta 8000.' }
    if ($health.inventory_version -ne $expectedNetwork) {
        throw "O FastAPI ativo usa outra revisao ou inventario. Encerre-o no terminal de origem e execute novamente para $expectedNetwork."
    }
}
if (!$backendRunning) {
    $providerKey = if ($env:LLM_PROVIDER -eq 'gemini') { 'GEMINI_API_KEY' } else { 'GROQ_API_KEY' }
    foreach ($name in @('KEYROCK_CLIENT_ID','KEYROCK_CLIENT_SECRET',$providerKey)) {
        if (![Environment]::GetEnvironmentVariable($name,'Process')) {
            if ($NonInteractive) { throw "Configuracao ausente ($name). Preencha .env.backend." }
            $secret = Read-Host "Informe $name (somente para esta inicializacao)" -AsSecureString
            $value = [Net.NetworkCredential]::new('', $secret).Password
            if (!$value) { throw "Configuracao ausente ($name)." }
            [Environment]::SetEnvironmentVariable($name,$value,'Process')
            Remove-Variable value,secret
        }
    }
}
$vite = Join-Path $project 'frontend/node_modules/vite/bin/vite.js'
if (!$frontendRunning -and !(Test-Path -LiteralPath $vite)) {
    & $npm --prefix (Join-Path $project 'frontend') ci
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependencias do frontend.' }
}
if (!$backendRunning) {
    Start-Process -FilePath $python -WorkingDirectory $project -WindowStyle Hidden -ArgumentList "-m uvicorn backend.main:app --app-dir `"$project`" --host 127.0.0.1 --port 8000 --no-access-log" | Out-Null
}
if (!$frontendRunning) {
    Start-Process -FilePath $node -WorkingDirectory (Join-Path $project 'frontend') -WindowStyle Hidden -ArgumentList "`"$vite`"" | Out-Null
}
foreach ($url in @('http://127.0.0.1:8000/health','http://localhost:5173/api/health')) {
    $ready = $false
    for ($i=0; $i -lt 20 -and !$ready; $i++) {
        try { $ready = (Invoke-RestMethod -Uri $url -TimeoutSec 2).inventory_version -eq $expectedNetwork }
        catch { Start-Sleep -Milliseconds 500 }
    }
    if (!$ready) { throw "O processo nao confirmou a inicializacao em $url." }
}
Write-Host 'Natal Smart Traffic disponivel em http://localhost:5173.'
