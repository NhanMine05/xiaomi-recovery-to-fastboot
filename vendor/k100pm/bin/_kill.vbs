Option Explicit
' Ket thuc tien trinh giong noi ton dong tu vong truoc (cscript co _say.vbs trong dong lenh)
Dim w, c, p
On Error Resume Next
Set w = GetObject("winmgmts:\\.\root\cimv2")
Set c = w.ExecQuery("SELECT ProcessId,CommandLine FROM Win32_Process WHERE Name='cscript.exe'")
For Each p In c
    If InStr(1, p.CommandLine & "", "_say.vbs", 1) > 0 Then p.Terminate
Next
