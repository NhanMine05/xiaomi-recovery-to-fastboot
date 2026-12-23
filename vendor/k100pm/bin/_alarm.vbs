Option Explicit
' Phat am thanh canh bao (WMPlayer.OCX), tham so 1 = duong dan file wav
Dim o, wav
If WScript.Arguments.Count = 0 Then WScript.Quit
wav = WScript.Arguments(0)
On Error Resume Next
Set o = CreateObject("WMPlayer.OCX")
If Err.Number <> 0 Then WScript.Quit
o.settings.volume = 100
o.URL = wav
o.controls.play
WScript.Sleep 4000
On Error GoTo 0
