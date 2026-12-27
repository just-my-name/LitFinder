<#
Create a self-signed Authenticode certificate for THIS PC ONLY and trust it
for the current Windows user (no administrator required).

IMPORTANT
  A self-signed certificate only works on machines where its .cer has been
  explicitly trusted.  It does NOT remove "Unknown publisher" prompts on
  other people's computers.  For public distribution use a CA-issued code
  signing certificate (see docs/SIGNING.md).

Run:  powershell -NoProfile -ExecutionPolicy Bypass -File tools\create_local_code_signing_cert.ps1
#>
[CmdletBinding()]
param(
    [string]$Subject = "CN=LitFinder Local Code Signing",
    [int]$Years = 3
)

$ErrorActionPreference = "Stop"
$now = Get-Date
$cert = New-SelfSignedCertificate `
    -Type CodeSigningCert `
    -Subject $Subject `
    -CertStoreLocation "Cert:\CurrentUser\My" `
    -KeyAlgorithm RSA `
    -KeyLength 3072 `
    -HashAlgorithm SHA256 `
    -NotBefore $now.AddDays(-1) `
    -NotAfter $now.AddYears($Years)

$cerPath = Join-Path $PSScriptRoot "litfinder-local-signing.cer"
Export-Certificate -Cert $cert -FilePath $cerPath -Force | Out-Null

# Trust only for the current user.  This changes that user's trust stores.
Import-Certificate -FilePath $cerPath -CertStoreLocation "Cert:\CurrentUser\Root" | Out-Null
Import-Certificate -FilePath $cerPath -CertStoreLocation "Cert:\CurrentUser\TrustedPublisher" | Out-Null

$thumbFile = Join-Path $PSScriptRoot "local-signing-thumbprint.txt"
Set-Content -LiteralPath $thumbFile -Value $cert.Thumbprint -Encoding ASCII -NoNewline

Write-Host "[LitFinder] Local code-signing certificate created and trusted for this user only."
Write-Host "  Subject    : $($cert.Subject)"
Write-Host "  Thumbprint : $($cert.Thumbprint)"
Write-Host "  Certificate: $cerPath"
Write-Host ""
Write-Host "Next: run build_exe.bat (it picks up this thumbprint automatically),"
Write-Host "or sign an existing exe with:"
Write-Host "  powershell -NoProfile -ExecutionPolicy Bypass -File tools\sign_executable.ps1 -ExePath dist\LitFinder\LitFinder.exe"
Write-Host ""
Write-Host "WARNING: self-signed = trusted only on this PC/user. Other PCs still show warnings."
Write-Host "To remove it, delete the certificate from Cert:\CurrentUser\My and the two stores."
