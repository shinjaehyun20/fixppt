[CmdletBinding()]
param()

& (Join-Path $PSScriptRoot 'setup_desktop.ps1') -Remove
