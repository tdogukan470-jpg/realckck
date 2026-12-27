# Masaustune "Asistan" kisayolu olusturur (hedef: <kurulum>\baslat.bat).
# kur.bat cagirir. Windows PC'de TEST EDILMEDI. Bilerek sadece ASCII (PowerShell 5.1 BOM'suz dosyayi ANSI okur).
param([Parameter(Mandatory = $true)][string]$Hedef)
$ErrorActionPreference = 'Stop'
$bat = Join-Path $Hedef 'baslat.bat'
if (-not (Test-Path -LiteralPath $bat)) { Write-Error "baslat.bat bulunamadi: $bat"; exit 1 }
$masaustu = [Environment]::GetFolderPath('Desktop')   # OneDrive'a yonlendirilmis masaustunu de bulur
$lnk = Join-Path $masaustu 'Asistan.lnk'
$kabuk = New-Object -ComObject WScript.Shell
function Kisayol-Yaz([string]$yol) {
    $k = $kabuk.CreateShortcut($yol)    # varsa ayni kisayolu gunceller (dosya silinmez)
    $k.TargetPath = $bat
    $k.WorkingDirectory = $Hedef
    $k.Description = 'Asistan (yerel, offline)'
    $k.Save()
}
try {
    Kisayol-Yaz $lnk
} catch {
    # WScript.Shell, Windows kod sayfasinda olmayan harfli yola (ornek: kullanici adinda g/s/i
    # harflerinin Turkce hali, Ingilizce Windows) kaydedemeyebilir. Once ASCII olan kurulum
    # klasorune yazilir, sonra Unicode destekli Move-Item ile masaustune tasinir.
    $gecici = Join-Path $Hedef 'Asistan_kisayol_gecici.lnk'
    Kisayol-Yaz $gecici
    Move-Item -LiteralPath $gecici -Destination $lnk -Force
}
Write-Output "[TAMAM] Kisayol: $lnk"
