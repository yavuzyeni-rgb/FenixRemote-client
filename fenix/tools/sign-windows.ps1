# SSL.com eSigner (bulut EV imza) ile bir dosyayı yerinde Authenticode imzalar.
# FenixAccess'teki packaging/windows/sign.ps1 ile aynı yöntem.
# Hesap bilgileri GitHub gizli bilgilerinden ortam değişkeniyle gelir:
#   ESIGNER_USERNAME, ESIGNER_PASSWORD, ESIGNER_CREDENTIAL_ID, ESIGNER_TOTP_SECRET
# Her çağrı eSigner kotasından 1 imza düşer; zaten bizim sertifikamızla imzalı dosya atlanır.
param([Parameter(Mandatory = $true)][string]$File)
$ErrorActionPreference = 'Stop'

foreach ($v in 'ESIGNER_USERNAME', 'ESIGNER_PASSWORD', 'ESIGNER_CREDENTIAL_ID', 'ESIGNER_TOTP_SECRET') {
  if (-not [Environment]::GetEnvironmentVariable($v)) { throw "imza bilgisi eksik: $v" }
}

$ver = 'v1.3.2'
# CodeSignTool eSigner hesap bilgilerini alır; değiştirilmiş bir araç bunları çalabilir.
# Bu yüzden indirilen arşivin SHA-256'sı sabittir ve uyuşmazsa hiçbir şey çalıştırılmaz.
# Değer, SSL.com'un iki ayrı kaynağından (GitHub sürümü ve ssl.com) indirilip karşılaştırılarak girilmelidir.
$expectedSha256 = ''
$tools = if ($env:FENIX_TOOLS) { $env:FENIX_TOOLS } else { Join-Path $env:USERPROFILE 'fenix-tools' }
$home_ = Join-Path $tools "CodeSignTool-$ver"
$bat = Get-ChildItem -Recurse -Filter CodeSignTool.bat $home_ -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $bat) {
  New-Item -ItemType Directory -Force $tools | Out-Null
  $zip = Join-Path $tools "CodeSignTool-$ver-windows.zip"
  if (-not $expectedSha256) { throw "CodeSignTool için doğrulanmış SHA-256 girilmemiş (sign-windows.ps1)" }
  Invoke-WebRequest "https://github.com/SSLcom/CodeSignTool/releases/download/$ver/CodeSignTool-$ver-windows.zip" -OutFile $zip
  $actual = (Get-FileHash $zip -Algorithm SHA256).Hash
  if ($actual -ne $expectedSha256.ToUpper()) {
    Remove-Item $zip -Force
    throw "CodeSignTool SHA-256 uyuşmuyor (beklenen $expectedSha256, gelen $actual); imza yapılmadı"
  }
  Expand-Archive $zip -DestinationPath $home_ -Force
  Remove-Item $zip
  $bat = Get-ChildItem -Recurse -Filter CodeSignTool.bat $home_ | Select-Object -First 1
  if (-not $bat) { throw "CodeSignTool.bat bulunamadı" }
}

$full = (Resolve-Path $File).Path
$pre = Get-AuthenticodeSignature $full
if ($pre.Status -eq 'Valid' -and $pre.SignerCertificate.Subject -match 'FEN.XEL') {
  Write-Host "zaten imzalı: $full"; exit 0
}

Push-Location $bat.DirectoryName
try {
  $out = & cmd /c CodeSignTool.bat sign `
    "-username=$env:ESIGNER_USERNAME" "-password=$env:ESIGNER_PASSWORD" `
    "-credential_id=$env:ESIGNER_CREDENTIAL_ID" "-totp_secret=$env:ESIGNER_TOTP_SECRET" `
    "-input_file_path=$full" -override 2>&1 | Out-String
} finally { Pop-Location }
Write-Host $out
# CodeSignTool hata durumunda da 0 dönebiliyor; sonuç imzanın kendisinden denetlenir.
$sig = Get-AuthenticodeSignature $full
if ($sig.Status -ne 'Valid') { throw "imza geçersiz ($($sig.Status)): $full" }
Write-Host "imzalandı: $full — $($sig.SignerCertificate.Subject)"
