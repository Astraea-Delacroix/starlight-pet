# Starlight Pet · 星月桌宠 — Antigravity 插件轻清单一键安装脚本
# 用法（Windows PowerShell）：
#   powershell -ExecutionPolicy Bypass -File .\install.ps1

$ErrorActionPreference = 'Stop'

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PluginDir = Join-Path $env:USERPROFILE '.gemini\config\plugins\starlight-pet'
$SidecarDir = Join-Path $PluginDir 'sidecars\pet_bridge'
$AssetsDir = Join-Path $PluginDir 'assets'

$TrackScript = Join-Path $RootDir 'plugin_bridge\track_session.mjs'
$SidecarScript = Join-Path $RootDir 'plugin_bridge\sidecar_main.mjs'
$LogoSrc = Join-Path $RootDir 'assets\logo.png'

Write-Host "[1/4] 准备插件轻清单目录: $PluginDir" -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $SidecarDir, $AssetsDir | Out-Null

# 1. plugin.json
$pluginJson = [ordered]@{
  name = 'starlight-pet'
  displayName = 'Starlight Pet · 星月桌宠'
  version = '2.6.0'
  description = '星月猫娘异色瞳桌面宠物与侧边栏控制台：默认趴在 Antigravity 对话框右上角，实时显示上下文占用、今日用量账本、本轮消耗与大姐姐分时段问候，零侵入不抢焦点。'
  logo = 'assets/logo.png'
  suggestedPrompts = @(
    '帮我启动或复位星月桌宠到对话框右上角',
    '看看我今天的 Token 用量和当前会话上下文占用',
    '帮我调整星月桌宠的大小、预算或开启免打扰模式'
  )
} | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $PluginDir 'plugin.json'), $pluginJson, [System.Text.UTF8Encoding]::new($false))

# 2. hooks.json (指向当前目录的 track_session.mjs)
$hookEntry = [ordered]@{
  type = 'command'
  command = "node `"$TrackScript`""
  timeout = 4
}
$hooksJson = [ordered]@{
  'starlight-pet' = [ordered]@{
    SessionStart = @($hookEntry)
    PreInvocation = @($hookEntry)
    PreToolUse = @(
      [ordered]@{
        matcher = '*'
        hooks = @($hookEntry)
      }
    )
    PostToolUse = @(
      [ordered]@{
        matcher = '*'
        hooks = @($hookEntry)
      }
    )
    Stop = @($hookEntry)
  }
} | ConvertTo-Json -Depth 6
[System.IO.File]::WriteAllText((Join-Path $PluginDir 'hooks.json'), $hooksJson, [System.Text.UTF8Encoding]::new($false))

# 3. sidecars/pet_bridge/sidecar.json (指向当前目录的 sidecar_main.mjs)
$sidecarJson = [ordered]@{
  command = 'node'
  args = @($SidecarScript)
  restart_policy = 'always'
  display_name = '星月桌宠控制台'
  description = '随 Antigravity 启动自动唤醒星月猫娘桌宠，并在侧边栏实时查看上下文、7日 Token 账本与互动控制。'
  has_web_ui = $true
  ui_config = [ordered]@{
    display_name = '星月桌宠'
    views = @(
      [ordered]@{
        path = '/'
        entrypoint = 'SIDECAR_UI_ENTRYPOINT_AUX_PANE'
        title = '星月桌宠'
      }
    )
  }
} | ConvertTo-Json -Depth 6
[System.IO.File]::WriteAllText((Join-Path $SidecarDir 'sidecar.json'), $sidecarJson, [System.Text.UTF8Encoding]::new($false))

# 4. 图标同步
if (Test-Path $LogoSrc) {
  Copy-Item -Force $LogoSrc (Join-Path $AssetsDir 'logo.png')
}

Write-Host "[2/4] 检查运行环境..." -ForegroundColor Cyan
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($nodeCmd) {
  Write-Host "  ✓ Node.js: $(node --version)" -ForegroundColor Green
} else {
  Write-Warning "  ! 未检测到 Node.js，请先安装 Node.js 18+ 以启用 Antigravity 侧边栏与 Hook 同步。"
}

$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pyCmd) {
  Write-Host "  ✓ Python: $(python --version)" -ForegroundColor Green
  python -c "import PySide6, PIL, numpy; print('  ✓ Python 依赖已就绪 (PySide6 / Pillow / numpy)')" 2>$null
  if ($LASTEXITCODE -ne 0) {
    Write-Warning "  ! 缺少部分 Python 依赖，请运行: pip install -r `"$RootDir\requirements.txt`""
  }
} else {
  Write-Warning "  ! 未检测到 Python，请先安装 Python 3.10+ 并运行: pip install -r `"$RootDir\requirements.txt`""
}

Write-Host "[3/4] 插件轻清单安装完成！" -ForegroundColor Green
Write-Host "  清单位置: $PluginDir"
Write-Host "  代码位置: $RootDir"
Write-Host "[4/4] 下一步：重启 Google Antigravity 即可自动唤醒星月桌宠，或双击 `"$RootDir\启动星月桌宠.cmd`" 立即启动。" -ForegroundColor Cyan
