$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($PythonLauncher) {
    & py -3.13 -c "import sys; assert sys.version_info[:2] == (3, 13), 'Python 3.13 is required'"
    if ($LASTEXITCODE -ne 0) { throw "Python 3.13 is required. Install Python 3.13, then run this script again." }
    if (-not (Test-Path ".venv\Scripts\python.exe")) { & py -3.13 -m venv .venv }
} else {
    $Python313 = Get-Command python3.13 -ErrorAction SilentlyContinue
    if (-not $Python313) { throw "Python 3.13 is required. Install Python 3.13, then run this script again." }
    & python3.13 -m venv .venv
}
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
& $VenvPython -m pip install --require-hashes -r requirements-dev.lock
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& $VenvPython -m pip install --no-deps --no-build-isolation -e .
if ($LASTEXITCODE -ne 0) { throw "Project installation failed." }
& $VenvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency consistency check failed." }
& $VenvPython -c "import fastapi, pydantic, pypdf, requests, uvicorn; print('Python helper dependencies are ready.')"
if ($LASTEXITCODE -ne 0) { throw "Python helper import check failed." }
Write-Host ""
Write-Host "Setup complete."
Write-Host "Next: start Ollama and select an installed model in the website Settings."
Write-Host "Then run: .venv\Scripts\python.exe scripts\start_web_helper.py --origin https://YOUR-WEBSITE-ORIGIN"
Write-Host "SearXNG can be installed from Settings after you review and approve the installation."
