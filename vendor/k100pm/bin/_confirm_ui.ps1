param(
    [string]$Msg = '',
    [string]$Title = 'K100 Pro Max',
    [string]$OkText = 'OK',
    [string]$NoText = 'Cancel',
    [string]$HintFmt = 'Enter = OK    Esc = Cancel    {0}s',
    [int]$Secs = 300
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class K100Dpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }'
[void][K100Dpi]::SetProcessDPIAware()
[System.Windows.Forms.Application]::EnableVisualStyles()

$gfx = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero)
$k = $gfx.DpiX / 96.0
$gfx.Dispose()
function S([double]$v) { return [int]([math]::Round($v * $k)) }

$W = S 520
$H = S 268
$bg      = [System.Drawing.Color]::FromArgb(26, 30, 38)
$bg2     = [System.Drawing.Color]::FromArgb(42, 49, 62)
$bg3     = [System.Drawing.Color]::FromArgb(54, 63, 79)
$accent  = [System.Drawing.Color]::FromArgb(232, 163, 61)
$accent2 = [System.Drawing.Color]::FromArgb(246, 182, 88)
$fg      = [System.Drawing.Color]::FromArgb(238, 242, 248)
$fg2     = [System.Drawing.Color]::FromArgb(201, 209, 220)
$fg3     = [System.Drawing.Color]::FromArgb(122, 133, 152)
$line    = [System.Drawing.Color]::FromArgb(58, 67, 82)
$ink     = [System.Drawing.Color]::FromArgb(26, 30, 38)

$script:code = 7
$script:left = $Secs

$f = New-Object System.Windows.Forms.Form
$f.Text = $Title
$f.FormBorderStyle = 'None'
$f.StartPosition = 'Manual'
$f.TopMost = $true
$f.ShowInTaskbar = $false
$f.MaximizeBox = $false
$f.MinimizeBox = $false
$f.BackColor = $bg
$f.ClientSize = New-Object System.Drawing.Size($W, $H)
$f.KeyPreview = $true

$bar = New-Object System.Windows.Forms.Panel
$bar.BackColor = $accent
$bar.SetBounds(0, 0, $W, (S 5))
$f.Controls.Add($bar)

$lblT = New-Object System.Windows.Forms.Label
$lblT.Text = $Title
$lblT.ForeColor = $fg
$lblT.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 13, [System.Drawing.FontStyle]::Bold)
$lblT.AutoSize = $false
$lblT.TextAlign = 'MiddleLeft'
$lblT.SetBounds((S 28), (S 24), ($W - (S 56)), (S 32))
$f.Controls.Add($lblT)

$sep = New-Object System.Windows.Forms.Panel
$sep.BackColor = $line
$sep.SetBounds((S 28), (S 64), ($W - (S 56)), 1)
$f.Controls.Add($sep)

$lblM = New-Object System.Windows.Forms.Label
$lblM.Text = $Msg
$lblM.ForeColor = $fg2
$lblM.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 11)
$lblM.AutoSize = $false
$lblM.SetBounds((S 28), (S 78), ($W - (S 56)), (S 82))
$f.Controls.Add($lblM)

$lblH = New-Object System.Windows.Forms.Label
$lblH.ForeColor = $fg3
$lblH.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9)
$lblH.AutoSize = $false
$lblH.TextAlign = 'MiddleLeft'
$lblH.SetBounds((S 28), (S 170), ($W - (S 56)), (S 22))
$f.Controls.Add($lblH)

$btnNo = New-Object System.Windows.Forms.Button
$btnNo.Text = $NoText
$btnNo.FlatStyle = 'Flat'
$btnNo.FlatAppearance.BorderColor = $line
$btnNo.FlatAppearance.BorderSize = 1
$btnNo.FlatAppearance.MouseOverBackColor = $bg3
$btnNo.BackColor = $bg2
$btnNo.ForeColor = $fg2
$btnNo.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
$btnNo.Cursor = [System.Windows.Forms.Cursors]::Hand
$btnNo.SetBounds((S 196), (S 202), (S 130), (S 44))
$f.Controls.Add($btnNo)

$btnOk = New-Object System.Windows.Forms.Button
$btnOk.Text = $OkText
$btnOk.FlatStyle = 'Flat'
$btnOk.FlatAppearance.BorderSize = 0
$btnOk.FlatAppearance.MouseOverBackColor = $accent2
$btnOk.BackColor = $accent
$btnOk.ForeColor = $ink
$btnOk.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10, [System.Drawing.FontStyle]::Bold)
$btnOk.Cursor = [System.Windows.Forms.Cursors]::Hand
$btnOk.SetBounds((S 338), (S 202), (S 154), (S 44))
$f.Controls.Add($btnOk)

$btnOk.Add_Click({ $script:code = 6; $f.Close() })
$btnNo.Add_Click({ $script:code = 7; $f.Close() })

$f.Add_KeyDown({
    param($sender, $e)
    if ($e.KeyCode -eq [System.Windows.Forms.Keys]::Escape) { $script:code = 7; $f.Close() }
    if ($e.KeyCode -eq [System.Windows.Forms.Keys]::Enter) { $script:code = 6; $f.Close() }
})

$f.Add_Load({
    $b = [System.Windows.Forms.Screen]::FromControl($f).WorkingArea
    $f.Left = $b.Left + [int](($b.Width - $f.Width) / 2)
    $f.Top = $b.Top + [int](($b.Height - $f.Height) / 2)
    $cw = $f.ClientSize.Width
    $ch = $f.ClientSize.Height
    $rr = S 14
    $gp = New-Object System.Drawing.Drawing2D.GraphicsPath
    $gp.AddArc(0, 0, $rr * 2, $rr * 2, 180, 90)
    $gp.AddArc($cw - $rr * 2 - 1, 0, $rr * 2, $rr * 2, 270, 90)
    $gp.AddArc($cw - $rr * 2 - 1, $ch - $rr * 2 - 1, $rr * 2, $rr * 2, 0, 90)
    $gp.AddArc(0, $ch - $rr * 2 - 1, $rr * 2, $rr * 2, 90, 90)
    $gp.CloseFigure()
    $f.Region = New-Object System.Drawing.Region($gp)
})

$lblH.Text = $HintFmt -f $Secs

$tm = New-Object System.Windows.Forms.Timer
$tm.Interval = 1000
$tm.Add_Tick({
    $script:left = $script:left - 1
    if ($script:left -le 0) { $script:code = 7; $f.Close(); return }
    $lblH.Text = $HintFmt -f $script:left
})
$tm.Start()

$f.Add_Shown({ $f.Activate() })
[void]$f.ShowDialog()
$tm.Stop()

if ($script:code -eq 6) { exit 6 } else { exit 7 }
