# Finish a staged mod update after the game releases the current jar.
param(
    [Parameter(Mandatory)][string]$Mods,
    [Parameter(Mandatory)][string]$OldHash,
    [Parameter(Mandatory)][string]$NewHash,
    [Parameter(Mandatory)][string]$OldName,
    [Parameter(Mandatory)][string]$NewName,
    [int]$GameProcessId = 0
)
$ErrorActionPreference = 'Stop'
$old = Join-Path $Mods $OldName
$new = Join-Path $Mods $NewName
$backup = "$old.disabled"
$stage = "$new.stage"
function Assert-InstallFiles {
    if ((Test-Path -LiteralPath $backup) -or (Test-Path -LiteralPath $new) -or
        (Get-FileHash -LiteralPath $old).Hash -ne $OldHash -or
        (Get-FileHash -LiteralPath $stage).Hash -ne $NewHash -or
        @(Get-ChildItem -LiteralPath $Mods -Filter 'mcpbuilder*.jar').Count -ne 1) {
        throw 'Mod files changed. Stopping without installing.'
    }
}
Assert-InstallFiles
if ($GameProcessId) {
    $game = Get-Process -Id $GameProcessId -ErrorAction SilentlyContinue
    if ($game) {
        if ($game.ProcessName -notin 'java','javaw') { throw 'Unexpected process' }
        Write-Output "Waiting for Minecraft process $GameProcessId"
        $game.WaitForExit()
    }
}
Assert-InstallFiles
Rename-Item -LiteralPath $old -NewName (Split-Path $backup -Leaf)
try {
    Rename-Item -LiteralPath $stage -NewName (Split-Path $new -Leaf)
} catch {
    Rename-Item -LiteralPath $backup -NewName (Split-Path $old -Leaf)
    throw
}
Write-Output "Installed $new. Previous version saved at $backup."
