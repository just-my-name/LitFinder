<#
Sign a LitFinder exe with an Authenticode code-signing certificate.

Certificate selection (first match wins):
  1. -Thumbprint / env LITFINDER_SIGN_THUMBPRINT (CurrentUser\My store)
  2. -PfxPath (+ -PfxPassword) / env LITFINDER_SIGN_PFX + LITFINDER_SIGN_PFX_PASSWORD
  3. newest "LitFinder Local Code Signing" cert in CurrentUser\My
  4. tools\local-signing-thumbprint.txt

For a publicly distributed build use a CA-issued OV/EV code-signing cert
(PFX or installed in CurrentUser\My).  A self-signed cert only helps on the
PC that trusts it - see docs/SIGNING.md.

Run: powershell -NoProfile -ExecutionPolicy Bypass -File tools\sign_executable.ps1 -ExePath dist\LitFinder\LitFinder.exe
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ExePath,
    [string]$Thumbprint = $env:LITFINDER_SIGN_THUMBPRINT,
    [string]$PfxPath = $env:LITFINDER_SIGN_PFX,
    [string]$PfxPassword = $env:LITFINDER_SIGN_PFX_PASSWORD,
    [string]$TimestampServer = "http://timestamp.digicert.com",
    [switch]$NoTimestamp
)

$ErrorActionPreference = "Stop"
if ($NoTimestamp) { $TimestampServer = "" }
if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    throw "exe not found: $ExePath"
}
$target = (Resolve-Path -LiteralPath $ExePath).Path

if (-not $Thumbprint -and -not $PfxPath) {
    $thumbFile = Join-Path $PSScriptRoot "local-signing-thumbprint.txt"
    if (Test-Path -LiteralPath $thumbFile) {
        $Thumbprint = (Get-Content -LiteralPath $thumbFile -Raw).Trim()
    }
}

$cert = $null
if ($PfxPath) {
    if (-not (Test-Path -LiteralPath $PfxPath -PathType Leaf)) { throw "PFX not found: $PfxPath" }
    $flags = [System.Security.Cryptography.X509Certificates.X509KeyStorageFlags]::EphemeralKeySet
    $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($PfxPath, $PfxPassword, $flags)
} elseif ($Thumbprint) {
    $wanted = ($Thumbprint -replace '[^0-9A-Fa-f]', '').ToUpperInvariant()
    $cert = Get-ChildItem Cert:\CurrentUser\My |
        Where-Object { $_.Thumbprint -eq $wanted } |
        Select-Object -First 1
}

if (-not $cert) {
    $cert = Get-ChildItem Cert:\CurrentUser\My |
        Where-Object { $_.Subject -like "*LitFinder Local Code Signing*" -and $_.HasPrivateKey } |
        Sort-Object NotAfter -Descending |
        Select-Object -First 1
}
if (-not $cert) {
    throw "No usable code-signing certificate. Run tools\create_local_code_signing_cert.ps1 (local only) or install/buy a CA-issued certificate. See docs\SIGNING.md."
}
if (-not $cert.HasPrivateKey) { throw "The selected certificate has no private key." }
$codeSigning = $cert.EnhancedKeyUsageList | Where-Object { $_.ObjectId -eq "1.3.6.1.5.5.7.3.3" }
if (-not $codeSigning) { throw "The selected certificate is not valid for code signing (EKU 1.3.6.1.5.5.7.3.3 missing)." }

$params = @{
    FilePath = $target
    Certificate = $cert
    HashAlgorithm = "SHA256"
}
$timestampWarning = $null
if ($TimestampServer) {
    $params.TimestampServer = $TimestampServer
    try {
        Set-AuthenticodeSignature @params | Out-Null
    } catch {
        $timestampWarning = $_.Exception.Message
        Write-Warning "Timestamping failed ($timestampWarning); retrying without a timestamp."
        $params.Remove("TimestampServer")
        Set-AuthenticodeSignature @params | Out-Null
    }
} else {
    Set-AuthenticodeSignature @params | Out-Null
}

$verify = Get-AuthenticodeSignature -FilePath $target
Write-Host "[LitFinder] Signature: $($verify.Status) - $target"
if ($verify.SignerCertificate) {
    Write-Host "  Signer: $($verify.SignerCertificate.Subject)"
    Write-Host "  Thumbprint: $($verify.SignerCertificate.Thumbprint)"
}
if ($verify.Status -ne "Valid") {
    Write-Warning "Signature status is $($verify.Status): $($verify.StatusMessage)"
    Write-Warning "A self-signed cert only becomes Valid on the PC/user that trusted it; a new CA cert may need SmartScreen reputation. See docs\SIGNING.md."
}
if ($timestampWarning) {
    Write-Warning "This signature has no trusted timestamp; re-sign with a CA-issued cert when timestamping is available."
}
