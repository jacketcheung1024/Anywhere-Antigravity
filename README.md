# Anywhere-Antigravity 🌉

这是一个极客工具（PoC），通过打通 **飞书 (Lark) WebSocket 长连接** 和 **Chrome DevTools Protocol (CDP)**，让你能在手机上随时随地通过飞书控制本地桌面端的 [Antigravity](https://github.com/google/antigravity) (Google DeepMind 团队的高级 Agent 系统)。

这意味着你可以把最强力的桌面端 AI 开发和分析能力，无缝装进你的口袋里。

## ⚠️【极度重要】免责与安全声明（Defensive Open Source）

**在使用或 Fork 本项目之前，请务必阅读以下声明：**

1. **脆弱的自动化 (Brittle Automation)**：本项目依赖了 Antigravity 内部未公开的 CDP 调试端口（9229）以及对特定 DOM 元素的注入。这意味着：**只要官方更新了前端框架或重构了页面，这个工具随时都会失效。** 
2. **不对长期维护负责**：本工具仅供技术交流与概念验证。如果官方未来推出了标准的 API 或 CLI 工具，本项目将自动结束历史使命。我不保证对该项目进行长期的 bug 修复。
3. **安全警告（本地裸奔预警）**：CDP (9229) 拥有对你本地 VSCode 及 Agent 环境的**最高执行权限**。如果你没有配置好飞书企业应用的安全白名单，或者随意拉人进群触发机器人，**别人就可以通过飞书在你的电脑上执行任意代码**。**使用本项目产生的任何数据泄露或系统安全问题，作者概不负责。**

---

## 🛠️ 快速开始

### 1. 环境依赖
*   Python 3.10+
*   启动并正在运行的 Antigravity 桌面端
*   飞书开发者账号

安装依赖包：
```bash
pip install lark-oapi python-dotenv websockets
```

### 2. 配置密钥
1. 复制 `.env.example` 文件并重命名为 `.env`。
2. 填入你在飞书开发者后台获取的凭证：
```env
FEISHU_APP_ID=cli_xxxxxxxxxxxx
FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxxxxxx
```
*(注意：`.env` 文件已被加入 `.gitignore`，绝对不要将你的真实密钥 Push 到公开仓库中！)*

### 3. 运行桥接服务
```bash
python feishu_bridge.py
```
当控制台打印出 `✅ Antigravity CDP 已连接` 并在飞书端建立 WebSocket 长连接后，服务即启动成功。

## 💬 支持的快捷指令

在飞书中私聊机器人，或在群组中 `@机器人` 发送：

*   `/claude`    - 切换到 Claude Opus
*   `/gemini`    - 切换到 Gemini Pro (High)
*   `/sonnet`    - 切换到 Claude Sonnet
*   `/flash`     - 切换到 Gemini Flash
*   `/new`       - 清空上下文，新建会话
*   `/new <msg>` - 新建会话并立刻发送第一条消息
*   `/status`    - 查看当前模型及所有模型的配额使用情况
*   **[直接发送文本]** - 直接将问题发送给 Antigravity 并等待流式或完整回复。

## 🏗️ 架构原理解析
*   `feishu_bridge.py`：负责维持飞书的 WebSocket 持续在线，接收移动端消息并过滤调度。
*   `cdp_core.py`：负责连接到本地运行在 `localhost:9229` 的 Chrome/VSCode 调试端口，利用 JavaScript 模拟鼠标点击、键盘输入（如按下 Enter 发送、Ctrl+Shift+L 新建会话）以及提取渲染完成的 Markdown DOM 节点信息，实现跨越 UI 的逆向控制。

## 许可证 (License)
MIT License
