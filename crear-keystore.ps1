param(
    [string]$Destino = (Join-Path $env:USERPROFILE "Documents\TPV-BUS-keys"),
    [string]$Alias = "tpvbus"
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Destino | Out-Null
$keystore = Join-Path $Destino "tpvbus-release.jks"
$props = Join-Path $Destino "keystore.properties"
if ((Test-Path $keystore) -or (Test-Path $props)) {
    Write-Host "Ya existe un keystore o archivo de propiedades en $Destino. No se sobrescribio."
    exit 1
}
$keytool = "keytool"
if ($env:JAVA_HOME) {
    $candidate = Join-Path $env:JAVA_HOME "bin\keytool.exe"
    if (Test-Path $candidate) { $keytool = $candidate }
}
$bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$password = [Convert]::ToBase64String($bytes).Replace("+", "A").Replace("/", "B").Replace("=", "")
& $keytool -genkeypair -v -keystore $keystore -alias $Alias -keyalg RSA -keysize 4096 -validity 10000 `
    -storepass $password -keypass $password `
    -dname "CN=TPV BUS Cooperativa 22 de Julio, OU=Boleteria, O=Cooperativa 22 de Julio, L=Ambato, ST=Tungurahua, C=EC"
if ($LASTEXITCODE -ne 0) { throw "keytool fallo al generar el keystore" }
$storePath = $keystore.Replace('\', '/')
$propsContent = "storeFile=$storePath`nstorePassword=$password`nkeyAlias=$Alias`nkeyPassword=$password`n"
Set-Content -LiteralPath $props -Value $propsContent -Encoding ASCII
if ($env:USERNAME) {
    $account = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$env:USERNAME" } else { $env:USERNAME }
    icacls $keystore /inheritance:r /grant:r "${account}:(F)" "SYSTEM:(F)" | Out-Null
    icacls $props /inheritance:r /grant:r "${account}:(F)" "SYSTEM:(F)" | Out-Null
}
Write-Host "Keystore creado: $keystore"
Write-Host "Propiedades:     $props"
Write-Host "Guarde una copia de seguridad de ambos archivos y de la contrasena en un lugar seguro."
Write-Host "No copie estos archivos al repositorio ni los comparta."
