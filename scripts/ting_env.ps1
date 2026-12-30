# Set Ting credentials for THIS PowerShell session only.
#
# They are stored as process-scoped environment variables, so they:
#   * are available to the probe scripts (which read TING_EMAIL / TING_PASSWORD),
#   * vanish automatically when you close this terminal,
#   * are NOT written to disk, a profile, or your command history
#     (you type the password at a hidden prompt, not as a command).
#
# Usage:
#   .\scripts\ting_env.ps1
# then run any probe without being prompted:
#   py scripts\ting_auth_probe.py
#   py scripts\ting_rest_probe.py
#   py scripts\ting_stream_probe.py
#
# Clear them now instead of waiting for the terminal to close:
#   Remove-Item Env:TING_EMAIL, Env:TING_PASSWORD

$env:TING_EMAIL = Read-Host "Ting email"

$secure = Read-Host "Ting password (hidden)" -AsSecureString
$env:TING_PASSWORD = [System.Net.NetworkCredential]::new('', $secure).Password
$secure = $null

Write-Host ""
Write-Host "Ting credentials set for this session only; they clear when you close this terminal." -ForegroundColor Green
