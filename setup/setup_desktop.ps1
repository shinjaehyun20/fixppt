[CmdletBinding()]
param(
    [switch]$VerifyOnly,
    [switch]$Remove
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($VerifyOnly -and $Remove) {
    throw '검증과 제거는 각각 실행하세요.'
}

$root = Split-Path -Parent $PSScriptRoot
$logDirectory = Join-Path $root 'logs'
[void][IO.Directory]::CreateDirectory($logDirectory)
$logPath = Join-Path $logDirectory ('setup_desktop_{0:yyyyMMdd}.log' -f (Get-Date))
$utf8 = New-Object Text.UTF8Encoding($true)

function Write-SetupLog([string]$Message) {
    $line = '{0:yyyy-MM-dd HH:mm:ss zzz} {1}' -f (Get-Date), $Message
    [IO.File]::AppendAllText($logPath, $line + [Environment]::NewLine, $utf8)
    Write-Output $line
}

function Get-ProjectPath([string]$RelativePath, [switch]$AllowEmpty) {
    if ($AllowEmpty -and [string]::IsNullOrWhiteSpace($RelativePath)) {
        return ''
    }
    if ([IO.Path]::IsPathRooted($RelativePath)) {
        throw "프로젝트 상대 경로가 필요합니다. $RelativePath"
    }
    $absolutePath = [IO.Path]::GetFullPath((Join-Path $root $RelativePath))
    $projectPrefix = $root.TrimEnd('\') + '\'
    if ($absolutePath -ne $root -and
        -not $absolutePath.StartsWith($projectPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "프로젝트 밖의 경로입니다. $RelativePath"
    }
    return $absolutePath
}

function Test-SameShortcut($Shortcut, $Definition) {
    return $Shortcut.TargetPath -eq $Definition.TargetPath -and
        $Shortcut.WorkingDirectory -eq $Definition.WorkingDirectory -and
        $Shortcut.Arguments -ceq $Definition.Arguments -and
        (-not $Definition.IconLocation -or $Shortcut.IconLocation -eq $Definition.IconLocation)
}

function Write-DesktopList([string]$Phase, [string]$Folder) {
    $names = @()
    if (Test-Path -LiteralPath $Folder -PathType Container) {
        $names = @(Get-ChildItem -LiteralPath $Folder -File | Sort-Object Name | Select-Object -ExpandProperty Name)
    }
    Write-SetupLog ('{0} {1} [{2}]' -f $Phase, $Folder, ($names -join ', '))
}

$definitions = @(
    Get-Content -LiteralPath (Join-Path $PSScriptRoot 'shortcuts.json') -Raw -Encoding UTF8 |
        ConvertFrom-Json
)
if ($definitions.Count -eq 0) {
    throw '바로가기 정의가 비어 있습니다.'
}

$links = foreach ($definition in $definitions) {
    $name = [string]$definition.name
    if ([string]::IsNullOrWhiteSpace($name) -or $name.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or
        $name -match '[. ]$' -or $name -notmatch '[가-힣]') {
        throw "바로가기 이름을 확인하세요. $name"
    }
    $target = Get-ProjectPath ([string]$definition.target)
    $directory = Get-ProjectPath ([string]$definition.workingDirectory)
    $icon = Get-ProjectPath ([string]$definition.icon) -AllowEmpty
    if ([IO.Path]::GetFileName($target) -notin @('run.bat', 'start.bat')) {
        throw "실행기 파일을 확인하세요. $target"
    }
    if (-not $Remove -and (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
        -not (Test-Path -LiteralPath $directory -PathType Container) -or
        ($icon -and -not (Test-Path -LiteralPath $icon -PathType Leaf)))) {
        throw "실행기에 필요한 경로를 찾을 수 없습니다. $target"
    }
    [PSCustomObject]@{
        Name = $name
        TargetPath = $target
        WorkingDirectory = $directory
        Arguments = [string]$definition.arguments
        IconLocation = if ($icon) { $icon + ',0' } else { '' }
    }
}
if (@($links | Group-Object Name | Where-Object Count -gt 1).Count) {
    throw '바로가기 이름이 중복됩니다.'
}

$folders = foreach ($kind in @('DesktopDirectory', 'Programs')) {
    $base = [Environment]::GetFolderPath($kind)
    if (-not $base) {
        throw "Windows 폴더를 찾을 수 없습니다. $kind"
    }
    Join-Path $base 'PickleTools'
}
$shell = New-Object -ComObject WScript.Shell
try {
    foreach ($folder in $folders) {
        Write-DesktopList 'before' $folder
        if (-not $Remove -and -not $VerifyOnly) {
            [void][IO.Directory]::CreateDirectory($folder)
        }
        foreach ($link in $links) {
            $path = Join-Path $folder ($link.Name + '.lnk')
            $exists = Test-Path -LiteralPath $path -PathType Leaf
            $matches = $exists -and (Test-SameShortcut ($shell.CreateShortcut($path)) $link)
            if ($Remove) {
                if ($matches) {
                    Remove-Item -LiteralPath $path
                    Write-SetupLog "removed $path"
                } else {
                    Write-SetupLog "kept $path"
                }
                continue
            }
            if ($matches) {
                Write-SetupLog "verified $path"
                continue
            }
            if ($VerifyOnly) {
                throw "바로가기의 저장값이 다릅니다. $path"
            }
            $temporaryPath = Join-Path $folder ([IO.Path]::GetRandomFileName() + '.lnk')
            try {
                $shortcut = $shell.CreateShortcut($temporaryPath)
                $shortcut.TargetPath = $link.TargetPath
                $shortcut.Arguments = $link.Arguments
                $shortcut.WorkingDirectory = $link.WorkingDirectory
                if ($link.IconLocation) {
                    $shortcut.IconLocation = $link.IconLocation
                }
                $shortcut.Save()
                if (-not (Test-SameShortcut ($shell.CreateShortcut($temporaryPath)) $link)) {
                    throw "임시 바로가기의 저장값이 다릅니다. $path"
                }
                if ($exists) {
                    $backup = $path + '.bak'
                    if (Test-Path -LiteralPath $backup) {
                        $backup = $path + '.' + [Guid]::NewGuid().ToString('N') + '.bak'
                    }
                    Copy-Item -LiteralPath $path -Destination $backup
                    Write-SetupLog "backup $backup"
                }
                Move-Item -LiteralPath $temporaryPath -Destination $path -Force
            } finally {
                if (Test-Path -LiteralPath $temporaryPath -PathType Leaf) {
                    Remove-Item -LiteralPath $temporaryPath
                }
            }
            if (-not (Test-SameShortcut ($shell.CreateShortcut($path)) $link)) {
                throw "바로가기를 다시 읽을 수 없습니다. $path"
            }
            Write-SetupLog "installed $path -> $($link.TargetPath)"
        }
        Write-DesktopList 'after' $folder
    }
} catch {
    Write-SetupLog ('error ' + $_.Exception.Message)
    throw
} finally {
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
}
