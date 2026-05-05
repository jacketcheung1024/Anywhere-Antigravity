# Anywhere-Antigravity 🌉

*Read this in [English](#english) | [中文](#chinese)*

---
<a name="english"></a>
## 🇬🇧 English

A geeky Proof of Concept (PoC) tool that connects a **Feishu (Lark) WebSocket** to the **Chrome DevTools Protocol (CDP)**, allowing you to remote-control the desktop-based [Antigravity](https://github.com/google/antigravity) (an advanced agentic AI assistant designed by Google DeepMind) directly from your mobile phone.

### ⚠️ Defensive Open Source Disclaimer
**Please read before using or forking:**
1. **Brittle Automation:** This project relies on the undocumented CDP debug port (9229) and specific DOM structures. **It will likely break if the official Antigravity UI is updated.**
2. **No Long-term Support:** This is purely for technical exploration and validating the need for mobile access. If an official API is released, this project will be deprecated.
3. **Security Warning:** Exposing the CDP port (9229) gives **full execution access** to your local machine. If you expose this bot publicly without proper Feishu whitelisting, malicious actors can execute code on your PC. **Use at your own risk.**

### 🛠️ Quick Start
1. Install requirements: `pip install lark-oapi python-dotenv websockets`
2. Copy `.env.example` to `.env` and fill in your Lark/Feishu App credentials.
3. Run: `python feishu_bridge.py`
4. Send `/claude`, `/gemini`, `/new`, or direct prompts to your bot on your phone!

### 🚀 Run in Background & Auto-start (Windows)
1. **Normal Run:** Double-click `start_feishu_bridge.bat` to see the console logs.
2. **Run Silently (No window):** Double-click `run_hidden.vbs` to run it invisibly in the background.
3. **Auto-start on Boot:** We've provided an automated script. Just double-click `install_autostart.bat` and it will automatically set up background launching for your next boot. No manual configuration needed.

---
<a name="chinese"></a>
## 🇨🇳 中文

这是一个极客工具（PoC），通过打通 **飞书 (Lark) WebSocket 长连接** 和 **Chrome DevTools Protocol (CDP)**，让你能在手机上随时随地通过飞书控制本地桌面端的 [Antigravity](https://github.com/google/antigravity) (Google DeepMind 团队的高级 Agent 系统)。

### ⚠️【极度重要】免责与安全声明
**在使用或 Fork 本项目之前，请务必阅读以下声明：**
1. **脆弱的自动化:** 本项目依赖了 Antigravity 未公开的 CDP 调试端口（9229）及 DOM 结构。**只要官方更新了前端页面，工具随时会失效。**
2. **不承诺长期维护:** 本工具仅供技术交流与概念验证（PoC）。如果官方推出 API，本项目将结束使命。
3. **本地裸奔预警:** CDP (9229) 拥有对你本地环境的**最高执行权限**。如果没有配置好飞书企业应用的安全白名单，别人可能通过飞书在你电脑上执行任意代码。**后果自负。**

### 🛠️ 快速开始
1. 安装依赖: `pip install lark-oapi python-dotenv websockets`
2. 复制 `.env.example` 为 `.env`，填入飞书开发者凭证。
3. 运行: `python feishu_bridge.py`
4. 在飞书中私聊机器人发送 `/claude`, `/gemini`, `/new` 或直接输入文字，你的桌面电脑就会自动开始跑代码了！

### 🚀 后台运行与开机自启 (Windows)
为了获得无缝的体验，建议配置静默运行：
1. **常规运行:** 双击 `start_feishu_bridge.bat` 即可运行并查看日志。
2. **隐藏黑框静默运行:** 双击 `run_hidden.vbs`，它会在后台默默工作，不打扰你的任务栏。
3. **一键开启开机自启:** 双击 `install_autostart.bat`，脚本会自动把后台启动任务帮你配置好。能让代码干的事，绝对不让你手动去配置。
