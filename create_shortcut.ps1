# ينشئ اختصارًا بأيقونة المركب: داخل مجلد البرنامج + على سطح المكتب + في قائمة ابدأ (يُشغَّل مرة واحدة فقط).
# يعمل مع النسخة الجاهزة (CorrespondenceSystem.exe) ومع النسخة المصدرية (launch_silent.vbs) دون نافذة cmd.
$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $dir 'CorrespondenceSystem.exe'
$vbs = Join-Path $dir 'launch_silent.vbs'
$ico = Join-Path $dir 'app\resources\app.ico'
if (Test-Path $exe) {
    $target = $exe; $arguments = ''; $icon = "$exe,0"
} elseif (Test-Path $vbs) {
    $target = Join-Path $env:WINDIR 'System32\wscript.exe'; $arguments = '"' + $vbs + '"'; $icon = $ico
} else {
    Write-Host 'لم أجد CorrespondenceSystem.exe ولا launch_silent.vbs بجانب هذا الملف. ضعه داخل مجلد البرنامج.'
    exit 1
}
$name = 'نظام إدارة ومتابعة المكاتبات والإشارات - سجم القدير.lnk'
$shell = New-Object -ComObject WScript.Shell
$folders = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'), $dir)
foreach ($folder in $folders) {
    try {
        $lnk = $shell.CreateShortcut((Join-Path $folder $name))
        $lnk.TargetPath = $target
        $lnk.Arguments = $arguments
        $lnk.WorkingDirectory = $dir
        $lnk.IconLocation = $icon
        $lnk.Description = 'نظام إدارة ومتابعة المكاتبات والإشارات - سجم القدير'
        $lnk.Save()
    } catch {
        # لو مجلد السيرفر Read-Only للمستخدم، نتخطى إنشاء الاختصار داخله ونكتفي بسطح المكتب وقائمة ابدأ
    }
}
Write-Host 'تم إنشاء الاختصار بأيقونة المركب على سطح المكتب وفي قائمة ابدأ. افتح البرنامج منه مباشرة.'
