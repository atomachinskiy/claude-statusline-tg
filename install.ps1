# Installs Claude Code statusline + Telegram-alert wrapper (Windows).
# Run from PowerShell: .\install.ps1

$ErrorActionPreference = "Stop"

$RepoDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$ClaudeDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE ".claude" }
$HooksDir  = Join-Path $ClaudeDir "hooks"
$Settings  = Join-Path $ClaudeDir "settings.json"
$ConfigDir = Join-Path $env:USERPROFILE ".config"
$ConfigDst = Join-Path $ConfigDir "claude-statusline-tg.env"

Write-Host "▸ installing into: $HooksDir"
New-Item -ItemType Directory -Force -Path $HooksDir, $ConfigDir | Out-Null

# 1. Fetch upstream statusline.js (RaiconY/claude-code-statusline, MIT) from source.
Write-Host "▸ fetching upstream statusline.js from RaiconY/claude-code-statusline"
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/RaiconY/claude-code-statusline/main/statusline.js" `
    -OutFile (Join-Path $HooksDir "statusline.js")

# 2. Copy overlay wrapper.
Copy-Item (Join-Path $RepoDir "statusline-wrapper.py") (Join-Path $HooksDir "statusline-wrapper.py") -Force

# 3. Create config template if missing.
if (-not (Test-Path $ConfigDst)) {
    Copy-Item (Join-Path $RepoDir ".env.example") $ConfigDst
    Write-Host "▸ created config template at $ConfigDst"
    Write-Host "  EDIT IT and put your TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID."
} else {
    Write-Host "▸ config already exists at $ConfigDst — leaving as-is"
}

# 4. Patch settings.json.
if (-not (Test-Path $Settings)) {
    "{}" | Set-Content -Path $Settings -Encoding UTF8
}
Copy-Item $Settings "$Settings.bak-$(Get-Date -Format yyyyMMdd-HHmmss)" -Force

$WrapperPath = (Join-Path $HooksDir "statusline-wrapper.py").Replace('\','/')
$Command = "python `"$WrapperPath`""

$json = Get-Content $Settings -Raw | ConvertFrom-Json
if (-not $json) { $json = [PSCustomObject]@{} }
$json | Add-Member -NotePropertyName statusLine -NotePropertyValue ([PSCustomObject]@{
    type    = "command"
    command = $Command
    padding = 0
}) -Force
$json | ConvertTo-Json -Depth 10 | Set-Content -Path $Settings -Encoding UTF8

Write-Host "▸ patched $Settings -> statusLine.command = $Command"
Write-Host ""
Write-Host "✅ done. Restart Claude Code to see the new status line."
Write-Host "   First Telegram alert will fire when a threshold is crossed."
