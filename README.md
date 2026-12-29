<p align="center">
  <img src="assets/logo.png" width="112" height="112" alt="Starlight Pet Logo" />
</p>

<h1 align="center">Starlight Pet · 星月桌宠 v2.6</h1>

<p align="center">
  专为 <strong>Google Antigravity</strong> 打造的零侵入异色瞳星月猫娘桌面宠物与伴生控制台
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/version-v2.6.0-c69bf8?style=flat-square" />
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows-1d172e?style=flat-square" />
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-7dd9b8?style=flat-square" />
  <img alt="Node.js" src="https://img.shields.io/badge/Node.js-18%2B-f5c97b?style=flat-square" />
  <img alt="License" src="https://img.shields.io/badge/license-MIT-f4a9ce?style=flat-square" />
</p>

---

对标 DeepSeek `dsh-whale-widget` 的趴边挂件体验，并贴合 `violet-starlight`（星月紫樱）深色主题配色。不修改客户端 `app.asar`，完全基于 Antigravity 官方插件机制（`hooks.json` / `sidecar.json`）、本地 `transcript.jsonl` 与 Windows 透明无焦点悬浮窗实现。

## 核心亮点

- **6 态全身高清透明 Q 版立绘**：`idle`、`happy`、`thinking`、`coding`、`sleepy`、`alert`（完整头到脚比例，紫粉蓝渐变双色长发 + 紫金异色瞳，搭配双轨紫金星光底座光环）。
- **自动坐姿 · 长待机站立（v2.6）**：日常使用和短时待机默认保持在云朵坐垫上（或夜间/免打扰侧坐抱枕），连续无互动达到设定时长（默认 5 分钟，可在菜单/侧边栏选 2 / 5 / 10 / 15 分钟）后才起身活动。
- **随 Antigravity 自动唤醒与休眠**：打开 Antigravity 时通过 Sidecar 自动拉起桌宠，关闭客户端后约 8 秒自动安静退出（可随时切换，也支持 Windows 开机自启）。
- **智能窗口跟随 & 防闪烁**：默认锚定在 Antigravity 对话框（Composer）右上角上沿；拖动自动记住相对偏移；靠近屏幕左侧自动水平镜像展开气泡；前台激活、输入法弹窗不会误隐藏闪烁。
- **6 页星月紫晶 HUD 气泡卡**（点击 / 滚轮 / 顶部圆点直达，带 `−` 折叠按钮与 3 档透明度预设）：
  1. **上下文 `Context`**：模型分色徽章、已用/上限、缓存命中率、`/compact` 提醒。
  2. **今日用量 `Usage`**：今日总 Token、分模型堆叠条、轮数、等效 API 估值、缓存节省与预算进度条。
  3. **本轮 & 会话**：最近一轮 `In / Out / Cache` 明细与当前会话累计总 Token。
  4. **7 日趋势 `Trend`**：发光渐变迷你柱状图（Sparkbars），高亮峰值日与今日用量。
  5. **羁绊 & 待办**：Lv.1–Lv.5 羁绊等级称号、好感度条（`距Lv.X 差Y♡`）、互动统计与下一项待办预览。
  6. **星月锦囊 `Chat`**：分时段问候 + 可点击切换频道（全部混合 / 温柔陪伴 / 全栈技巧 / 网安锦囊）。
- **悬停 5 键毛玻璃工具栏 & 双击喂食**：
  - 🍰 **零食投喂抽屉**（星莓马卡龙 / 冰美式特调 / 桂花猫爪团子 / 浓缩 Token 星糖）
  - 📝 **紫晶待办 & 倒计时小窗**（支持 `25m 写报告` / `1.5h 复习` / `15分钟 喝水` 自然语言前缀）
  - 🪶 **星光逗猫棒模式**（鼠标靠近即欢快跳扑并飘星花）
  - 🎭 **姿态固定预览 / 复位**
  - ☰ **完整设置菜单**（锚定、镜像、频道、缩放、透明度、坐姿/站立阈值、番茄钟、星轨光环、60 分钟久坐提醒、免打扰、完成通知与音效）
- **官方侧边栏 Web 控制台**：监听 `127.0.0.1:17860`，同步支持远程投喂点心、待办增删勾选、7 日柱状图与全参数热同步。

## 目录结构

```text
starlight-pet/
├── assets/
│   ├── logo.png              # 插件图标
│   └── sprites/              # 6 态全身透明 PNG 立绘
├── pet_app/                  # PySide6 桌面宠物主程序
│   ├── config.py             # 热重载配置、路径与 Windows 自启管理
│   ├── dialogue.py           # 分时段问候 & 分类 ShuffleBag 语录
│   ├── main.py               # 单实例 PID 锁 & --self-test 预览导出
│   ├── pet_state.py          # 羁绊等级、经验值与零食投喂状态
│   ├── sound.py              # 纯标准库合成轻音效 (pop / purr / chime)
│   ├── telemetry.py          # transcript.jsonl 解析与 90 天去重账本
│   ├── todos.py              # 紫晶待办 CRUD 与自然语言倒计时解析
│   ├── widget.py             # 悬浮窗、HUD 气泡、星轨光环与交互逻辑
│   └── win32_tracker.py      # 纯 ctypes Win32 窗口跟随与防闪烁
├── plugin_bridge/            # Antigravity 插件桥接（Node.js）
│   ├── index.html            # 侧边栏控制台 UI
│   ├── sidecar_main.mjs      # 127.0.0.1:17860 API + 启动自动唤醒
│   └── track_session.mjs     # 轻量 Hook 事件转发
├── scripts/                  # 立绘切片去绿幕 & 异色瞳精修脚本
├── tests/
│   └── test_starlight_pet.py # 单元与契约测试
├── install.ps1               # 一键生成 Antigravity 插件轻清单
├── requirements.txt          # Python 依赖清单
├── launch_silent.vbs         # 无黑框静默启动脚本
├── 启动星月桌宠.cmd          # 快捷启动
├── 停止星月桌宠.cmd          # 快捷停止
├── SKILL.md                  # Antigravity Skill 定义
└── LICENSE                   # MIT License
```

## 快速安装（Windows）

### 1. 环境要求
- **Windows 10 / 11**
- **Python 3.10+**
- **Node.js 18+**（用于 Antigravity Hook 与 Sidecar 控制台）

### 2. 下载并安装 Python 依赖

```powershell
git clone https://github.com/Astraea-Delacroix/starlight-pet.git
cd starlight-pet
pip install -r requirements.txt
```

### 3. 注册 Antigravity 插件轻清单

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

该脚本会在 `%USERPROFILE%\.gemini\config\plugins\starlight-pet\` 生成 4 个轻声明文件（`plugin.json`、`hooks.json`、`sidecars/pet_bridge/sidecar.json`、`assets/logo.png`），所有脚本路径都会自动指向你的仓库目录，不往 C 盘堆代码。

> 如果你也想将其作为全局 Skill 使用，可直接将本仓库克隆至你配置的 Skills 目录（如 `skills.json` 指定的目录）。

### 4. 启动与自检

- **推荐**：重启 Google Antigravity，Sidecar 会在数秒内自动唤醒星月桌宠。
- **手动启动**：双击 `启动星月桌宠.cmd`，或调用 `POST http://127.0.0.1:17860/api/launch`。
- **手动停止**：双击 `停止星月桌宠.cmd`。
- **运行测试**：

```powershell
python .\tests\test_starlight_pet.py
```

## 运行时数据与隐私说明

所有用户状态仅保存在本地 `%USERPROFILE%\.starlight-pet\`，**不会上传任何数据到外部服务器**：
- `config.json`：偏好设置与窗口锚点偏移
- `pet_state.json`：羁绊经验与互动统计
- `todos.json`：待办与倒计时列表
- `ledger.json`：本地去重 90 天 Token 用量账本
- `live_hook_state.json`：Hook 实时事件快照
- `sounds/`：本地自动生成的轻音效 WAV 文件

侧边栏 Web 服务仅绑定 `127.0.0.1:17860`（本机回环地址）。

## License

[MIT](LICENSE)
