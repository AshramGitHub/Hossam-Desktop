' ============================================================================
' Start_Program.vbs — Zero-Downtime Silent Launcher for CorrespondenceSystem
' Point desktop shortcuts to THIS file ONCE.
' Admins can publish updates into versions\<release>\ while users are online!
' ============================================================================
Option Explicit

Dim fso, sh, rootDir, verFile, verName, exePath, env
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")

rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
verFile = fso.BuildPath(rootDir, "current_version.txt")
exePath = ""

If fso.FileExists(verFile) Then
    Dim ts
    Set ts = fso.OpenTextFile(verFile, 1, False)
    If Not ts.AtEndOfStream Then
        verName = Trim(ts.ReadLine)
    End If
    ts.Close
    If Len(verName) > 0 Then
        exePath = fso.BuildPath(fso.BuildPath(fso.BuildPath(rootDir, "versions"), verName), "CorrespondenceSystem.exe")
    End If
End If

' Fallback to root CorrespondenceSystem.exe if no versioned release is configured yet
If Len(exePath) = 0 Or Not fso.FileExists(exePath) Then
    exePath = fso.BuildPath(rootDir, "CorrespondenceSystem.exe")
End If

If Not fso.FileExists(exePath) Then
    MsgBox "Could not find CorrespondenceSystem.exe in:" & vbCrLf & rootDir, 16, "CorrespondenceSystem"
    WScript.Quit 1
End If

' Keep data/, logs/, storage.json, activation.lic, and relative ../attachments anchored to rootDir
Set env = sh.Environment("Process")
env("CORRESPONDENCE_APP_ROOT") = rootDir

sh.CurrentDirectory = fso.GetParentFolderName(exePath)
sh.Run """" & exePath & """", 1, False
