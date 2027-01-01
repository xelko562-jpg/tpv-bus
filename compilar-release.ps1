param(
    [string]$Propiedades = (Join-Path $env:USERPROFILE "Documents\TPV-BUS-keys\keystore.properties"),
    [string]$Salida = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path $Propiedades)) {
    Write-Error "No existe $Propiedades. Ejecute primero crear-keystore.ps1"
    exit 1
}
$env:TPV_KEYSTORE_PROPERTIES = (Resolve-Path $Propiedades).Path
if (-not $env:ANDROID_HOME) {
    $sdk = Join-Path $root ".tools\sdk"
    if (Test-Path $sdk) { $env:ANDROID_HOME = $sdk }
}
$gradle = Join-Path $root ".tools\gradle-8.9\bin\gradle.bat"
if (-not (Test-Path $gradle)) { $gradle = "gradle" }
Push-Location $root
try {
    & $gradle :app:assembleRelease --no-daemon
    if ($LASTEXITCODE -ne 0) { throw "La compilacion release fallo" }
} finally {
    Pop-Location
}
$apk = Join-Path $root "app\build\outputs\apk\release\app-release.apk"
if (-not (Test-Path $apk)) { throw "No se encontro el APK release" }
if (-not $Salida) { $Salida = Join-Path $root "TPV-BUS-release-firmado.apk" }
Copy-Item -LiteralPath $apk -Destination $Salida -Force
Write-Host "APK release firmado: $Salida"
