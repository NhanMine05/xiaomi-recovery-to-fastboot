param([string]$Title = 'Select KSU module zip')

Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Multiselect = $true
$d.Title = $Title
$d.Filter = 'Module zip (*.zip)|*.zip|All files (*.*)|*.*'
$d.CheckFileExists = $true
if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    foreach ($f in $d.FileNames) { Write-Output $f }
}
