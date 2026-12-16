# Fait confiance, pour l'utilisateur Windows courant, à l'autorité locale de Caddy.
# Sans cela, le navigateur bloque https://localhost (« Votre connexion n'est pas privée »),
# et comme le site envoie HSTS, il peut même ne plus proposer de « Continuer ».
# Usage (plateforme démarrée) :  powershell -ExecutionPolicy Bypass -File scripts\trust-caddy-ca.ps1
# Windows demande une confirmation : répondre « Oui ».
# À relancer seulement si le volume caddy_data est recréé (nouvelle autorité).
$ErrorActionPreference = "Stop"
$crt = Join-Path $env:TEMP "caddy-local-root.crt"
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt $crt
$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 $crt
$store = "Cert:\CurrentUser\Root"
if (Get-ChildItem $store | Where-Object Thumbprint -eq $cert.Thumbprint) {
    Write-Output "Autorité déjà approuvée : $($cert.Subject)"
} else {
    Import-Certificate -FilePath $crt -CertStoreLocation $store | Out-Null
    Write-Output "Autorité approuvée : $($cert.Subject). Fermez puis rouvrez le navigateur."
}
Remove-Item $crt
