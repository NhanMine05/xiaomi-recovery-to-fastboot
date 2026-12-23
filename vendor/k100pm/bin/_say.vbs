Option Explicit
' Tien trinh giong noi thuong tru: doc hang doi _sayq.txt dinh ky, doc bang SAPI
' Duoc k100pm_tool.bat khoi chay ngam bang cscript //B, tham so 1 = thu muc hang doi (_tmp)
Dim fso, v, vs, i, p, d, best, pref, q, last, f, s, lines, idle, af, qdir
Set fso = CreateObject("Scripting.FileSystemObject")
If WScript.Arguments.Count > 0 Then
    qdir = WScript.Arguments(0)
Else
    qdir = fso.GetParentFolderName(WScript.ScriptFullName)
End If
af = fso.BuildPath(qdir, "_sayalive.txt")
q = fso.BuildPath(qdir, "_sayq.txt")
On Error Resume Next
Set f = fso.CreateTextFile(af, True)
f.Close
On Error GoTo 0
Set v = CreateObject("SAPI.SpVoice")
Set vs = v.GetVoices
best = -1
pref = Array("Huihui","Yaoyao","Kangkang","Chinese")
For p = 0 To UBound(pref)
    For i = 0 To vs.Count - 1
        d = vs.Item(i).GetDescription()
        If InStr(1, d, pref(p), vbTextCompare) > 0 Then best = i
        If best >= 0 Then Exit For
    Next
    If best >= 0 Then Exit For
Next
If best >= 0 Then Set v.Voice = vs.Item(best)
Dim sh, sv, rv
Set sh = CreateObject("WScript.Shell")
sv = sh.Environment("PROCESS")("SAYVOICE")
If Len(sv) > 0 Then
    For i = 0 To vs.Count - 1
        If InStr(1, vs.Item(i).GetDescription(), sv, vbTextCompare) > 0 Then Set v.Voice = vs.Item(i)
    Next
End If
v.Rate = 0
rv = sh.Environment("PROCESS")("SAYRATE")
If Len(rv) > 0 Then
    On Error Resume Next
    v.Rate = CInt(rv)
    On Error GoTo 0
End If
v.Volume = 100
last = ""
idle = 0
Do
    If fso.FileExists(q) Then
        s = ""
        On Error Resume Next
        Set f = fso.OpenTextFile(q, 1, False)
        s = f.ReadAll
        f.Close
        On Error GoTo 0
        If Len(s) > 0 Then
            lines = Split(s, vbCrLf)
            If UBound(lines) >= 1 Then
                If lines(0) <> last Then
                    last = lines(0)
                    If lines(1) = "__QUIT__" Then Exit Do
                    If Len(Trim(lines(1))) > 0 Then
                        v.Speak lines(1), 3
                        idle = 0
                    End If
                End If
            End If
        End If
    End If
    WScript.Sleep 60
    idle = idle + 1
    If idle > 240000 Then Exit Do
Loop
On Error Resume Next
fso.DeleteFile af, True
On Error GoTo 0
