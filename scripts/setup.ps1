$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$python = '.venv\Scripts\python.exe'
if (!(Test-Path $python)) {
    uv venv --python 3.12 .venv
    if ($LASTEXITCODE) { throw 'uv venv failed' }
}
uv pip install --python $python -r requirements.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed' }

$name = 'sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25'
$archive = "models/$name.tar.bz2"
$sha = '393f8a14e2f5fb96746aaab342997a40641001fbd5bf9592a080a8329178ee96'
$manifest = Get-Content "$PSScriptRoot/model.sha256"
if ($manifest.Count -ne 6) { throw 'Incomplete model manifest' }
function Test-Model {
    foreach ($line in $manifest) {
        $digest, $file = $line -split '\s+', 2
        $path = "models/$name/$file"
        if (!(Test-Path $path) -or (Get-FileHash $path).Hash -ne $digest) { return $false }
    }
    return $true
}
if (!(Test-Model)) {
    New-Item -Force -ItemType Directory models | Out-Null
    if (!(Test-Path $archive) -or (Get-Item $archive).Length -lt 878702423) {
        curl.exe -fL --retry 3 -C - -o $archive "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name.tar.bz2"
        if ($LASTEXITCODE) { throw 'Download failed. Run setup again to resume.' }
    }
    if ((Get-FileHash $archive).Hash -ne $sha) { throw "Checksum mismatch. Move $archive aside and try again." }
    tar.exe -xjf $archive -C models
    if ($LASTEXITCODE -or !(Test-Model)) { throw 'Model extraction or integrity check failed' }
}
& $python -X utf8 -c 'import numpy, sherpa_onnx, sounddevice; print(sherpa_onnx.__version__)'
if ($LASTEXITCODE) { throw 'Python dependency check failed' }
Write-Host 'pi-voice ready. Run pi install . in the package directory, then /reload in Pi.'
