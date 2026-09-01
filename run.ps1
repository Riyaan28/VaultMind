param(
    [switch]$Stop,
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

if ($Stop) {
    docker compose down
    exit $LASTEXITCODE
}

try {
    $ollamaTags = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 5
    $ollamaModel = [string]$env:OLLAMA_MODEL
    if (-not $ollamaModel) {
        $ollamaModel = "llama3.1:latest"
    }
    $modelFound = @($ollamaTags.models | Where-Object { $_.name -eq $ollamaModel }).Count -gt 0
    if (-not $modelFound) {
        throw "model '$ollamaModel' is not installed"
    }
}
catch {
    throw "Ollama is not ready on http://localhost:11434. Start Ollama and run 'ollama pull llama3.1:latest', then run .\run.ps1 again. Details: $($_.Exception.Message)"
}

Write-Host "Starting VaultMind services..." -ForegroundColor Cyan
$composeArgs = @("compose", "up", "-d")
if ($Rebuild) {
    $composeArgs += @("--build", "--force-recreate")
    Write-Host "Rebuilding containers because -Rebuild was requested." -ForegroundColor Yellow
}
else {
    $composeArgs += "--no-recreate"
    Write-Host "Starting existing containers without rebuilding." -ForegroundColor Cyan
}

docker @composeArgs
if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose could not start the application."
}

Write-Host "Waiting for the backend to finish migrations and startup..." -ForegroundColor Yellow
$healthUrl = "http://localhost:8000/health"
$deadline = (Get-Date).AddMinutes(5)
$healthy = $false
$lastHealth = $null

while ((Get-Date) -lt $deadline) {
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 5
        $lastHealth = $health
        if ($health.database -eq "ok" -and $health.llm -eq "ok") {
            $healthy = $true
            break
        }
        Write-Host "Backend is responding, waiting for dependencies..." -ForegroundColor DarkYellow
    }
    catch {
        Write-Host "Backend is still starting (embedding model may be loading or downloading)..." -ForegroundColor DarkYellow
    }
    Start-Sleep -Seconds 5
}

if (-not $healthy) {
    Write-Host "`nBackend did not become healthy. Recent logs:" -ForegroundColor Red
    docker compose logs --tail 80 backend
    if ($lastHealth -and $lastHealth.llm -ne "ok") {
        throw "VaultMind backend is running, but Ollama is unavailable. Confirm Ollama is listening on 0.0.0.0:11434 and restart it, then run .\run.ps1 again."
    }
    throw "VaultMind startup timed out. Check the backend logs above."
}

Write-Host "Seeding fictional demo users and documents..." -ForegroundColor Yellow
docker compose run --rm --no-deps --entrypoint sh backend -c "python /app/seed_demo.py"
if ($LASTEXITCODE -ne 0) {
    throw "Demo data seeding failed."
}

Write-Host "`nVaultMind is ready." -ForegroundColor Green
Write-Host "Frontend: http://localhost:5173"
Write-Host "Backend:  http://localhost:8000"
Write-Host "Health:   http://localhost:8000/health"
Write-Host "`nTo stop the project later: .\run.ps1 -Stop"
Write-Host "To rebuild the containers after a code or Dockerfile change: .\run.ps1 -Rebuild"
