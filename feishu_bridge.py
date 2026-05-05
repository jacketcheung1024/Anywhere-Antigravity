"""
飞书 → Antigravity 远程控制桥
通过飞书 WebSocket 长连接接收消息，通过 CDP 控制 Antigravity IDE。

用法：python feishu_bridge.py
命令：
    /claude    - 切换到 Claude Opus (最新版)
    /gemini    - 切换到 Gemini Pro (High)
    /flash     - 切换到 Gemini Flash
    /sonnet    - 切换到 Claude Sonnet
    /new       - 新建会话
    /new <msg> - 新建会话并发送
    /status    - 当前模型 + 配额
    /quota     - 全部模型配额一览
    其他文本    - 直接发送给 Antigravity
"""

import asyncio
import json
import re
import sys
import os
import threading
import time

# Windows GBK 编码修复
if sys.platform == "win32":
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 飞书 SDK
import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    P2ImMessageReceiveV1,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
    CreateMessageRequest,
    CreateMessageRequestBody,
)

# 我们的 CDP 引擎
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from cdp_core import AntigravityCDP

import os
from dotenv import load_dotenv

# 加载 .env 文件中的环境变量
load_dotenv()

# ================= 配置区 =================
APP_ID = os.getenv("FEISHU_APP_ID", "")
APP_SECRET = os.getenv("FEISHU_APP_SECRET", "")
CDP_PORT = 9229

# 模型快捷命令 — 版本无关的搜索词
MODEL_ALIASES = {
    "/claude": "Claude Opus",
    "/gemini": "Pro (High)",
    "/flash": "Flash",
    "/sonnet": "Sonnet",
}

# 飞书消息长度限制
MAX_MSG_LEN = 3800  # 留一些余量（限制约 4000）
# =========================================

# 全局 CDP 实例
cdp = AntigravityCDP(port=CDP_PORT)

# 飞书 API Client（用于主动发消息）
lark_client = (
    lark.Client.builder()
    .app_id(APP_ID)
    .app_secret(APP_SECRET)
    .build()
)

# 任务锁 — 防止并发 CDP 操作
_task_lock = asyncio.Lock()

# 运行中的 asyncio 事件循环引用（飞书 SDK 在自己的线程中运行）
_loop: asyncio.AbstractEventLoop = None


def log(msg):
    print(f"[Feishu] {msg}", flush=True)


# =================== 飞书消息发送 ===================

def send_reply(message_id: str, text: str):
    """回复某条消息（第一条回复用 reply）"""
    try:
        content = json.dumps({"text": text}, ensure_ascii=False)
        request = (
            ReplyMessageRequest.builder()
            .message_id(message_id)
            .request_body(
                ReplyMessageRequestBody.builder()
                .content(content)
                .msg_type("text")
                .build()
            )
            .build()
        )
        resp = lark_client.im.v1.message.reply(request)
        if not resp.success():
            log(f"Reply failed: code={resp.code}, msg={resp.msg}")
        else:
            log(f"Reply sent OK ({len(text)} chars)")
        return resp
    except Exception as e:
        log(f"Reply exception: {e}")
        import traceback; traceback.print_exc()
        return None


def send_message(chat_id: str, text: str):
    """主动向某个会话发消息（后续追发用 create）"""
    content = json.dumps({"text": text}, ensure_ascii=False)
    request = (
        CreateMessageRequest.builder()
        .receive_id_type("chat_id")
        .request_body(
            CreateMessageRequestBody.builder()
            .receive_id(chat_id)
            .msg_type("text")
            .content(content)
            .build()
        )
        .build()
    )
    resp = lark_client.im.v1.message.create(request)
    if not resp.success():
        log(f"Send failed: code={resp.code}, msg={resp.msg}")
    return resp


def send_long_text(message_id: str, chat_id: str, text: str):
    """发送长文本，自动拆分。第一条 reply，后续 create。"""
    chunks = []
    while text:
        if len(text) <= MAX_MSG_LEN:
            chunks.append(text)
            break
        # 尽量在换行处拆分
        cut = text.rfind("\n", 0, MAX_MSG_LEN)
        if cut <= 0:
            cut = MAX_MSG_LEN
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")

    for i, chunk in enumerate(chunks):
        if i == 0:
            send_reply(message_id, chunk)
        else:
            time.sleep(0.2)  # 避免限频
            send_message(chat_id, chunk)

    log(f"Sent {len(chunks)} chunk(s), total {sum(len(c) for c in chunks)} chars")


# =================== CDP 操作 ===================

async def handle_status(message_id: str, chat_id: str):
    """处理 /status 命令"""
    ws_url = cdp.get_ws_url()
    if not ws_url:
        send_reply(message_id, "❌ Antigravity 未连接（CDP 端口无响应）")
        return

    import websockets
    async with websockets.connect(ws_url, max_size=None) as ws:
        await cdp.call(ws, "Runtime.enable")
        model = await cdp.get_current_model(ws)
        
        # 尝试刷新配额：触发 Antigravity Quota 命令面板
        # Ctrl+Shift+P → 输入 "quota" → 等待刷新 → Escape
        await cdp.call(ws, "Input.dispatchKeyEvent", {
            "type": "rawKeyDown", "modifiers": 6, "key": "p", "code": "KeyP",
            "windowsVirtualKeyCode": 80, "nativeVirtualKeyCode": 80,
        })
        await cdp.call(ws, "Input.dispatchKeyEvent", {
            "type": "keyUp", "modifiers": 6, "key": "p", "code": "KeyP",
            "windowsVirtualKeyCode": 80, "nativeVirtualKeyCode": 80,
        })
        await asyncio.sleep(0.8)
        await cdp.call(ws, "Input.insertText", {"text": "Antigravity Quota"})
        await asyncio.sleep(1.0)
        # 按 Enter 选中命令
        await cdp.call(ws, "Input.dispatchKeyEvent", {
            "type": "rawKeyDown", "key": "Enter", "code": "Enter",
            "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
        })
        await cdp.call(ws, "Input.dispatchKeyEvent", {
            "type": "keyUp", "key": "Enter", "code": "Enter",
            "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
        })
        await asyncio.sleep(1.5)
        
        # 读取刷新后的配额
        quotas = await cdp.get_quota(ws)
        
        # 关闭配额面板
        await cdp.call(ws, "Input.dispatchKeyEvent", {
            "type": "rawKeyDown", "key": "Escape", "code": "Escape",
            "windowsVirtualKeyCode": 27, "nativeVirtualKeyCode": 27,
        })
        await cdp.call(ws, "Input.dispatchKeyEvent", {
            "type": "keyUp", "key": "Escape", "code": "Escape",
            "windowsVirtualKeyCode": 27, "nativeVirtualKeyCode": 27,
        })

    # 构建回复
    lines = [f"📡 当前模型: {model}", ""]
    for q in quotas:
        bar = "█" * int(q["percent"] / 10) + "░" * (10 - int(q["percent"] / 10))
        flag = "⚠️" if q["percent"] <= 20 else ""
        lines.append(f"{q['model']:30s} {bar} {q['percent']:5.1f}% ⏳{q['resets_in']} {flag}")

    send_reply(message_id, "\n".join(lines))


async def handle_quota(message_id: str, chat_id: str):
    """处理 /quota 命令"""
    await handle_status(message_id, chat_id)


async def handle_model_switch(message_id: str, chat_id: str, search_term: str, alias: str):
    """处理模型切换命令"""
    ws_url = cdp.get_ws_url()
    if not ws_url:
        send_reply(message_id, "❌ Antigravity 未连接")
        return

    import websockets
    async with websockets.connect(ws_url, max_size=None) as ws:
        await cdp.call(ws, "Runtime.enable")
        current = await cdp.get_current_model(ws)
        
        if search_term in current:
            send_reply(message_id, f"✅ 已经在 {current}，无需切换")
            return
        
        ok = await cdp.switch_model(ws, search_term)
        if ok:
            new_model = await cdp.get_current_model(ws)
            send_reply(message_id, f"✅ 模型已切换\n{current} → {new_model}")
        else:
            send_reply(message_id, f"❌ 切换失败: 未找到包含 '{search_term}' 的模型")


async def handle_new_session(message_id: str, chat_id: str, prompt: str = None):
    """处理 /new 命令"""
    ws_url = cdp.get_ws_url()
    if not ws_url:
        send_reply(message_id, "❌ Antigravity 未连接")
        return

    import websockets

    if not prompt:
        # 只新建会话不发消息
        async with websockets.connect(ws_url, max_size=None) as ws:
            await cdp.call(ws, "Runtime.enable")
            # Ctrl+Shift+L = 新建会话
            await cdp.call(ws, "Input.dispatchKeyEvent", {
                "type": "keyDown", "modifiers": 10, "key": "L", "code": "KeyL",
                "windowsVirtualKeyCode": 76,
            })
            await cdp.call(ws, "Input.dispatchKeyEvent", {
                "type": "keyUp", "modifiers": 10, "key": "L", "code": "KeyL",
                "windowsVirtualKeyCode": 76,
            })
        send_reply(message_id, "✅ 已新建会话")
    else:
        # 新建会话并发送 — 使用 send_and_wait
        send_reply(message_id, f"⏳ 新会话创建中，正在发送...")
        try:
            reply = await cdp.send_and_wait(prompt)
            send_long_text(message_id, chat_id, f"💬 Antigravity 回复:\n\n{reply}")
        except Exception as e:
            send_message(chat_id, f"❌ 出错了: {e}")


async def handle_prompt(message_id: str, chat_id: str, prompt: str):
    """处理普通消息 — 在当前会话等待空闲后发送，等待回复"""
    ws_url = cdp.get_ws_url()
    if not ws_url:
        send_reply(message_id, "❌ Antigravity 未连接（请确认 Antigravity 在运行且 CDP 端口 9229 开放）")
        return

    send_reply(message_id, "⏳ 正在思考...")

    try:
        import websockets
        async with websockets.connect(ws_url, max_size=None) as ws:
            await cdp.call(ws, "Runtime.enable")

            # 1. 等待空闲（耐心等当前任务跑完）
            wait_js = """(() => {
                const cancel = document.querySelector('[data-tooltip-id="input-send-button-cancel-tooltip"]');
                if (cancel && cancel.offsetParent !== null) return "generating";
                const stopBtn = document.querySelector('button svg.lucide-square')?.closest('button');
                if (stopBtn && stopBtn.offsetParent !== null) return "generating";
                return "idle";
            })()"""
            
            start = time.time()
            notified_waiting = False
            while True:
                res = await cdp.eval_js(ws, wait_js)
                status = cdp._get_val(res)
                if status == "idle":
                    break
                elapsed = int(time.time() - start)
                if elapsed > 600:
                    send_message(chat_id, "⏰ 等待超时（10分钟），Antigravity 仍在忙")
                    return
                if elapsed >= 5 and not notified_waiting:
                    send_message(chat_id, "⏳ Antigravity 正在处理上一个任务，排队等待中...")
                    notified_waiting = True
                await asyncio.sleep(1)

            # 2. 聚焦编辑器（当前会话，不新建）
            focus_js = """(() => {
                const editors = [...document.querySelectorAll('#conversation [contenteditable="true"], #chat [contenteditable="true"], #cascade [contenteditable="true"]')]
                  .filter(el => el.offsetParent !== null);
                const editor = editors.at(-1) || document.querySelector('.monaco-editor textarea, [contenteditable="true"]');
                if (!editor) return "editor_not_found";
                editor.focus();
                document.execCommand?.("selectAll", false, null);
                document.execCommand?.("delete", false, null);
                return "focused";
            })()"""
            await cdp.eval_js(ws, focus_js)

            # 3. 插入并发送
            await cdp.call(ws, "Input.insertText", {"text": prompt})
            await asyncio.sleep(0.5)

            send_js = """(() => {
                const sendBtn = document.querySelector('[aria-label="Send"], svg.lucide-arrow-right, svg.lucide-arrow-up');
                if (sendBtn) {
                    const btn = sendBtn.closest('button') || sendBtn.closest('.cursor-pointer') || sendBtn;
                    if (btn && !btn.disabled) { btn.click(); return "clicked"; }
                }
                return "not_clicked";
            })()"""
            res = await cdp.eval_js(ws, send_js)
            send_status = cdp._get_val(res)

            if send_status != "clicked":
                await cdp.eval_js(ws, focus_js)
                await asyncio.sleep(0.2)
                await cdp.call(ws, "Input.dispatchKeyEvent", {
                    "type": "rawKeyDown", "key": "Enter", "code": "Enter",
                    "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
                })
                await asyncio.sleep(0.05)
                await cdp.call(ws, "Input.dispatchKeyEvent", {
                    "type": "keyUp", "key": "Enter", "code": "Enter",
                    "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
                })

            # 4. 等待生成完成
            poll_js = """(() => {
                const cancel = document.querySelector('[data-tooltip-id="input-send-button-cancel-tooltip"]');
                if (cancel && cancel.offsetParent !== null) return true;
                const stopBtn = document.querySelector('button svg.lucide-square')?.closest('button');
                if (stopBtn && stopBtn.offsetParent !== null) return true;
                return false;
            })()"""

            await asyncio.sleep(2)
            gen_start = time.time()
            while True:
                res = await cdp.eval_js(ws, poll_js)
                is_generating = cdp._get_val(res)
                if not is_generating:
                    break
                elapsed = int(time.time() - gen_start)
                if elapsed > 600:
                    send_message(chat_id, "⏰ 生成超时（10分钟），请检查 Antigravity")
                    return
                await asyncio.sleep(1)

            await asyncio.sleep(1.5)

            # 5. 提取回复
            extract_js = """(() => {
                const aiBlocks = Array.from(document.querySelectorAll('div.leading-relaxed.select-text'));
                if (aiBlocks.length > 0) {
                    const last = aiBlocks[aiBlocks.length - 1];
                    let text = last.innerText || last.textContent || '';
                    const noise = "Ask anything, @ to mention, / for workflows";
                    if (text.includes(noise)) text = text.split(noise)[0];
                    return text.trim();
                }
                return "（提取失败或空回复）";
            })()"""
            res = await cdp.eval_js(ws, extract_js)
            reply_text = cdp._get_val(res) or "（提取失败）"

        send_long_text(message_id, chat_id, reply_text)

    except Exception as e:
        log(f"Error in handle_prompt: {e}")
        send_message(chat_id, f"❌ 出错了: {e}")


# =================== 消息路由 ===================

def dispatch_message(message_id: str, chat_id: str, text: str):
    """根据消息内容分发到对应处理器（在后台 asyncio 线程中执行）"""
    text = text.strip()
    lower = text.lower()

    async def _run():
        async with _task_lock:
            # 命令路由
            if lower in ("/status", "/状态"):
                await handle_status(message_id, chat_id)
            elif lower in ("/quota", "/配额"):
                await handle_quota(message_id, chat_id)
            elif lower == "/new" or lower == "/新会话":
                await handle_new_session(message_id, chat_id)
            elif lower.startswith("/new "):
                prompt = text[5:].strip()
                await handle_new_session(message_id, chat_id, prompt)
            elif lower in MODEL_ALIASES:
                search_term = MODEL_ALIASES[lower]
                await handle_model_switch(message_id, chat_id, search_term, lower)
            else:
                await handle_prompt(message_id, chat_id, text)

    # 调度到主事件循环
    def _on_done(fut):
        try:
            fut.result()
        except Exception as e:
            log(f"❌ 后台任务异常: {e}")
            import traceback; traceback.print_exc()

    if _loop and _loop.is_running():
        fut = asyncio.run_coroutine_threadsafe(_run(), _loop)
        fut.add_done_callback(_on_done)
    else:
        log("⚠️ Event loop not ready")


# =================== 飞书事件处理 ===================

def on_message_receive(data: P2ImMessageReceiveV1) -> None:
    """飞书消息接收事件处理器 — 必须在 3 秒内返回"""
    try:
        event = data.event
        msg = event.message
        sender = event.sender

        # 只处理文本消息
        if msg.message_type != "text":
            log(f"Ignored non-text message: type={msg.message_type}")
            return

        # 解析消息内容
        content = json.loads(msg.content)
        text = content.get("text", "").strip()

        if not text:
            return

        # 去掉 @ 标记（群聊中 @机器人 的内容会带 @_user_xx 前缀）
        text = re.sub(r'@_user_\d+\s*', '', text).strip()

        if not text:
            return

        message_id = msg.message_id
        chat_id = msg.chat_id

        sender_id = sender.sender_id.open_id if sender.sender_id else "unknown"
        chat_type = msg.chat_type  # "p2p" (私聊) 或 "group" (群聊)

        log(f"📨 [{chat_type}] from={sender_id}: {text[:80]}")

        # 分发到后台处理（不阻塞飞书事件循环）
        dispatch_message(message_id, chat_id, text)

    except Exception as e:
        log(f"Event handler error: {e}")


# =================== 主入口 ===================

def main():
    global _loop

    log("=" * 50)
    log("飞书 → Antigravity 远程控制桥 v1.0")
    log("=" * 50)

    # 检查 CDP 连接
    ws_url = cdp.get_ws_url()
    if ws_url:
        log(f"✅ Antigravity CDP 已连接: {ws_url[:60]}...")
    else:
        log("⚠️ Antigravity CDP 未检测到，将在收到消息时重试")

    # 创建后台 asyncio 事件循环（飞书 SDK 在主线程中阻塞运行）
    _loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=_loop.run_forever, daemon=True)
    loop_thread.start()
    log("✅ 后台事件循环已启动")

    # 初始化飞书事件处理器
    event_handler = (
        lark.EventDispatcherHandler.builder(
            verification_token="",
            encrypt_key="",
        )
        .register_p2_im_message_receive_v1(on_message_receive)
        .build()
    )

    # 创建 WebSocket 长连接客户端
    ws_client = lark.ws.Client(
        APP_ID,
        APP_SECRET,
        event_handler=event_handler,
        log_level=lark.LogLevel.INFO,
    )

    log("🚀 正在连接飞书 WebSocket...")
    log("   私聊：直接发消息给机器人")
    log("   群聊：@机器人 后发消息")
    log(f"   命令：/claude /gemini /flash /sonnet /new /status /quota")

    # 阻塞运行（内部自动重连）
    ws_client.start()


if __name__ == "__main__":
    main()
