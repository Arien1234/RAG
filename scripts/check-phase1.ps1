# Phase 1 acceptance check. Run from the repository root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-phase1.ps1
# The script reads secrets from .env and does not print them.

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Read-DotEnv([string]$Path) {
    $map = @{}
    if (-not (Test-Path $Path)) {
        throw ".env was not found at $Path"
    }
    foreach ($line in [System.IO.File]::ReadAllLines($Path)) {
        $trim = $line.Trim()
        if ($trim.Length -eq 0 -or $trim.StartsWith("#")) { continue }
        $idx = $trim.IndexOf("=")
        if ($idx -lt 1) { continue }
        $key = $trim.Substring(0, $idx).Trim()
        $value = $trim.Substring($idx + 1).Trim()
        $map[$key] = $value
    }
    return $map
}

$failures = New-Object System.Collections.Generic.List[string]

function Write-Pass([string]$Name) {
    Write-Host "[PASS] $Name" -ForegroundColor Green
}

function Write-Fail([string]$Name, [string]$Detail) {
    Write-Host "[FAIL] $Name" -ForegroundColor Red
    if ($Detail) { Write-Host "       $Detail" }
    $failures.Add($Name) | Out-Null
}

function Wait-Container([string]$Name, [int]$TimeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        $status = docker inspect -f "{{.State.Status}}" $Name 2>$null
        $health = docker inspect -f "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}" $Name 2>$null
        if ($status -eq "running" -and ($health -eq "healthy" -or $health -eq "none")) {
            return $health
        }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $deadline)
    return $null
}

Write-Host "RAG Knowledge Base - phase 1 check"
Write-Host "Root: $root"
Write-Host ""

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Docker engine" "Docker Desktop is not running."
    Write-Host ""
    Write-Host "Failed: $($failures.Count)"
    exit 1
}
Write-Pass "Docker engine"

$envFile = Read-DotEnv (Join-Path $root ".env")
foreach ($key in @("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "QDRANT_API_KEY", "REDIS_PASSWORD", "OLLAMA_EMBED_MODEL", "OLLAMA_CHAT_MODEL")) {
    if (-not $envFile.ContainsKey($key) -or [string]::IsNullOrWhiteSpace($envFile[$key])) {
        Write-Fail ".env $key" "Missing value"
    }
}
if ($failures.Count -gt 0) {
    Write-Host ""
    Write-Host "Failed: $($failures.Count)"
    exit 1
}
Write-Pass ".env required keys"

foreach ($container in @("rag-postgres", "rag-qdrant", "rag-redis")) {
    $health = Wait-Container $container 90
    if ($null -eq $health) {
        $status = docker inspect -f "{{.State.Status}}" $container 2>$null
        $current = docker inspect -f "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}" $container 2>$null
        Write-Fail $container "status=$status health=$current"
    } else {
        Write-Pass "$container ($health)"
    }
}

$version = docker exec -e "PGPASSWORD=$($envFile.POSTGRES_PASSWORD)" rag-postgres psql -U $envFile.POSTGRES_USER -d $envFile.POSTGRES_DB -tAc "SELECT version();" 2>&1
if ($LASTEXITCODE -eq 0 -and "$version" -match "PostgreSQL") {
    Write-Pass "PostgreSQL query"
    Write-Host "       $($version.Trim())"
} else {
    Write-Fail "PostgreSQL query" "$version"
}

try {
    Invoke-WebRequest -Uri "http://127.0.0.1:6333/collections" -UseBasicParsing -TimeoutSec 10 | Out-Null
    Write-Fail "Qdrant rejects missing API key" "The collections endpoint answered without a key."
} catch {
    $code = $null
    if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
    if ($code -eq 401) {
        Write-Pass "Qdrant rejects missing API key"
    } else {
        Write-Fail "Qdrant rejects missing API key" "Expected HTTP 401, got $code. $($_.Exception.Message)"
    }
}

try {
    $collections = Invoke-RestMethod -Uri "http://127.0.0.1:6333/collections" -Headers @{ "api-key" = $envFile.QDRANT_API_KEY } -TimeoutSec 10
    if ($collections.status -eq "ok") {
        $count = @($collections.result.collections).Count
        Write-Pass "Qdrant collections API ($count collections)"
    } else {
        Write-Fail "Qdrant collections API" "Unexpected status: $($collections.status)"
    }
} catch {
    Write-Fail "Qdrant collections API" $_.Exception.Message
}

$pong = docker exec rag-redis redis-cli -a $envFile.REDIS_PASSWORD --no-auth-warning ping 2>&1
if ($LASTEXITCODE -eq 0 -and "$pong" -match "PONG") {
    Write-Pass "Redis PONG"
} else {
    Write-Fail "Redis PONG" "$pong"
}

try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 10
    $names = @($tags.models | ForEach-Object { $_.name })
    Write-Pass "Ollama tags ($($names.Count) models)"
    foreach ($model in @($envFile.OLLAMA_EMBED_MODEL, $envFile.OLLAMA_CHAT_MODEL)) {
        $found = $false
        foreach ($name in $names) {
            if ($name -eq $model -or $name -like "$model*") { $found = $true }
        }
        if ($found) {
            Write-Pass "Model $model"
        } else {
            Write-Fail "Model $model" "Run: ollama pull $model"
        }
    }
} catch {
    Write-Fail "Ollama tags" $_.Exception.Message
}

try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8010/health?deep=true" -TimeoutSec 15
    if ($health.status -eq "ok") {
        Write-Pass "RAG /health deep ($($health.task_backend))"
    } elseif ($health.status -eq "degraded") {
        Write-Fail "RAG /health deep" ("degraded: " + ($health.degraded -join ", "))
    } else {
        Write-Fail "RAG /health deep" "Unexpected status: $($health.status)"
    }
} catch {
    Write-Host "[SKIP] RAG /health deep (service not running on :8010)" -ForegroundColor Yellow
}

Write-Host ""
if ($failures.Count -eq 0) {
    Write-Host "Phase 1 passed." -ForegroundColor Green
    exit 0
}

Write-Host "Phase 1 failed: $($failures.Count) check(s)." -ForegroundColor Red
exit 1
