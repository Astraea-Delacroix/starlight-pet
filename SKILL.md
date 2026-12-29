---
name: starlight-pet
description: >-
  管理和操控「Starlight Pet · 星月桌宠 v2.6」（Antigravity 对话框右上角常驻的星月猫娘异色瞳桌面宠物）。
  支持启动/停止/复位锚点、查看本地 90 天 Token 账本、管理羁绊好感度/投喂点心、紫晶待办倒计时与外观配置。
---

# Starlight Pet · 星月桌宠 v2.6

「Starlight Pet · 星月桌宠」是专为 Google Antigravity 打造的零侵入桌面宠物与伴生插件，默认趴在对话框（Composer）右上角上沿，提供 6 页星月紫晶 HUD 气泡、全身 6 态立绘、自动坐姿（长待机才站立）、羁绊养成投喂、紫晶待办倒计时、星光逗猫棒与反重力星轨光环。

## 关键路径

- **项目根目录（代码、立绘、Skill 与插件桥接脚本）**：当前仓库目录（例如 `<repo>\starlight-pet\`）
  - `plugin_bridge/` — `sidecar_main.mjs`（点开 Antigravity 自动唤醒 + 侧边栏 API）、`index.html`、`track_session.mjs`
  - `pet_app/` — PySide6 桌宠主程序
  - `assets/` — 6 态全身透明立绘与图标
- **官方插件轻清单目录**：`%USERPROFILE%\.gemini\config\plugins\starlight-pet\`（仅保留 `plugin.json`、`hooks.json`、`sidecar.json`、`assets/logo.png` 四个声明文件，通过 `install.ps1` 自动指向当前目录）
- **运行时数据目录**：`%USERPROFILE%\.starlight-pet\`
  - `config.json` — 偏移、缩放、预算、透明度 (`bubble_alpha`)、自动坐姿 (`prefer_seated` / `idle_stand_after_sec`)、启动/退出联动 (`auto_launch_with_antigravity` / `auto_exit_with_antigravity`)、星轨光环 (`star_aura`)、展开方向 (`bubble_side`)、台词频道 (`quote_topic`)、久坐提醒 (`break_reminder`) 等热重载配置
  - `pet_state.json` — 羁绊等级、好感度 `exp`、摸头/投喂/陪伴统计（支持 `pending_feed` 远程投喂触发）
  - `todos.json` — 紫晶待办与自然语言倒计时列表
  - `ledger.json` — 本地去重 90 天 Token 用量账本
  - `live_hook_state.json` — Hook 实时事件状态
  - `pet.pid` — 当前桌宠进程 PID

## 常用操作（Windows PowerShell）

### 1. 启动 / 唤醒桌宠（优先经由宿主侧边栏常驻进程拉起）
```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:17860/api/launch"
```
或双击项目根目录下的 `启动星月桌宠.cmd`。

### 2. 停止 / 休眠桌宠
```powershell
& ".\停止星月桌宠.cmd"
```

### 3. 运行自检与单元测试
```powershell
python ".\tests\test_starlight_pet.py"
```
