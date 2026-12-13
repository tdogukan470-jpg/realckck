# Masaustune "Asistan" kisayolu olusturur (hedef: <kurulum>\baslat.bat).
# kur.bat cagirir. Windows PC'de TEST EDILMEDI. Bilerek sadece ASCII (PowerShell 5.1 BOM'suz dosyayi ANSI okur).
param([Parameter(Mandatory = $true)][string]$Hedef)
$ErrorActionPreference = 'Stop'
$bat = Join-Path $Hedef 'baslat.bat'
if (-not (Test-Path -LiteralPath $bat)) { Write-Error "baslat.bat bulunamadi: $bat"; exit 1 }
$masaustu = [Environment]::GetFolderPath('Desktop')   # OneDrive'a yonlendirilmis masaustunu de bulur
$lnk = Join-Path $masaustu 'Asistan.lnk'
$kabuk = New-Object -ComObject WScript.Shell
$k = $kabuk.CreateShortcut($lnk)    # varsa ayni kisayolu gunceller (dosya silinmez)
$k.TargetPath = $bat
$k.WorkingDirectory = $Hedef
$k.Description = 'Asistan (yerel, offline)'

$k.Save()
Write-Output "[TAMAM] Kisayol: $lnk"
