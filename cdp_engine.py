import asyncio
import json
import urllib.request
import websockets
import os
import datetime
import re
import zmq
import zmq.asyncio
import sys

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

_msg_id = 0

CONV_DIR = r"C:\Users\Administrator\Desktop\aconversation"
os.makedirs(CONV_DIR, exist_ok=True)

def get_cdp_ws_url(port=9229):
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/json/list")
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode())
        for t in data:
            if t.get("type") == "page" and "workbench.html" in t.get("url", ""):
                return t["webSocketDebuggerUrl"]
    except Exception as e:
        print(f"Error finding CDP target: {e}")
    return None

async def call_cdp(ws, method, params=None, timeout=15):
    global _msg_id; _msg_id += 1; mid = _msg_id
    await ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        try:
            resp = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
            if resp.get("id") == mid: return resp
        except asyncio.TimeoutError:
            return {"error": {"message": f"{method} timeout"}}

async def eval_js(ws, expr):
    return await call_cdp(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True})

def _get_val(res):
    """Extract the value from a Runtime.evaluate response."""
    return res.get("result", {}).get("result", {}).get("value", None)

async def get_current_model(ws):
    """Detect the currently selected model from the UI."""
    js = r"""(() => {
        const btns = document.querySelectorAll('button[aria-label]');
        for (const btn of btns) {
            const aria = btn.getAttribute('aria-label') || '';
            const match = aria.match(/current:\s*(.+)$/i);
            if (match) return match[1].trim();
        }
        const allSpans = document.querySelectorAll('span[class*="opacity-70"][class*="text-xs"]');
        for (const s of allSpans) {
            const t = s.textContent.trim();
            if (t.includes('Claude') || t.includes('Gemini') || t.includes('GPT')) return t;
        }
        return 'unknown';
    })()"""
    res = await eval_js(ws, js)
    return _get_val(res) or 'unknown'

async def switch_model(ws, target_model):
    """Switch to a target model. Returns True on success."""
    import json as _json
    current = await get_current_model(ws)
    print(f"[Engine] Model: current='{current}', target='{target_model}'")
    
    if target_model in current:
        print(f"[Engine] Model: Already on target model")
        return True

    # Open dropdown
    open_js = r"""(() => {
        const btns = document.querySelectorAll('button[aria-label]');
        for (const btn of btns) {
            const aria = btn.getAttribute('aria-label') || '';
            if (aria.includes('Select model') || aria.includes('current:')) {
                btn.click(); return 'clicked';
            }
        }
        return 'not_found';
    })()"""
    res = await eval_js(ws, open_js)
    if 'clicked' not in str(_get_val(res)):
        print(f"[Engine] Model: Cannot open selector")
        return False
    
    await asyncio.sleep(0.5)

    # Select target
    escaped = target_model.replace("'", "\\'")
    select_js = f"""(() => {{
        const buttons = document.querySelectorAll('button');
        for (const btn of buttons) {{
            const text = (btn.innerText || btn.textContent || '').trim();
            if (text.includes('{escaped}')) {{
                btn.click();
                return JSON.stringify({{clicked: text}});
            }}
        }}
        return JSON.stringify({{error: 'not_found'}});
    }})()"""
    res = await eval_js(ws, select_js)
    raw = _get_val(res) or '{}'
    try:
        result = _json.loads(raw)
    except Exception:
        result = {"error": raw}
    
    if result.get("error"):
        print(f"[Engine] Model: Target '{target_model}' not found")
        return False
    
    await asyncio.sleep(1.0)
    
    # Verify
    new_model = await get_current_model(ws)
    print(f"[Engine] Model: after switch = '{new_model}'")
    return True

async def process_task(ws, prompt, is_new_session=False, model=None):
    print(f"\n[Engine] Starting task: {prompt[:50]}...")

    # Model switch (if requested)
    if model:
        print(f"[Engine] Model switch requested: '{model}'")
        switch_ok = await switch_model(ws, model)
        if not switch_ok:
            print(f"[Engine] Model switch failed, continuing with current model")
        await asyncio.sleep(0.5)
    
    focus_js = """(() => {
        const editors = [...document.querySelectorAll('[contenteditable="true"]')].filter(el => el.offsetParent !== null);
        const editor = editors.at(-1);
        if (!editor) return "not_found";
        editor.click(); editor.focus();
        return "focused";
    })()"""

    if is_new_session:
        print("[Engine] Creating new session...")
        new_js = """(() => {
            const btn = document.querySelector('[data-tooltip-id="new-conversation-tooltip"]');
            if (btn) { btn.click(); return 'clicked'; }
            return 'not_found';
        })()"""
        await eval_js(ws, new_js)
        await asyncio.sleep(2)

    await eval_js(ws, focus_js)
    await asyncio.sleep(0.3)

    # Clear and Inject
    clear_js = """(() => {
        const editors = [...document.querySelectorAll('[contenteditable="true"]')].filter(el => el.offsetParent !== null);
        const editor = editors.at(-1);
        if (editor) {
            editor.focus();
            document.execCommand('selectAll');
            document.execCommand('delete');
        }
    })()"""
    await eval_js(ws, clear_js)
    await asyncio.sleep(0.3)
    
    await call_cdp(ws, "Input.insertText", {"text": prompt})
    await asyncio.sleep(0.5)

    # Click Send
    send_js = """(() => {
        const svg = document.querySelector('svg.lucide-arrow-right, svg.lucide-arrow-up');
        if (svg) {
            const btn = svg.closest('button') || svg;
            if (btn && !btn.disabled) { btn.click(); return "sent"; }
        }
        return "not_found";
    })()"""
    res = await eval_js(ws, send_js)
    if res.get('result',{}).get('result',{}).get('value') != "sent":
        # Fallback to Enter key
        await call_cdp(ws, "Input.dispatchKeyEvent", {"type": "rawKeyDown", "windowsVirtualKeyCode": 13})
        await call_cdp(ws, "Input.dispatchKeyEvent", {"type": "keyUp", "windowsVirtualKeyCode": 13})

    print("[Engine] Waiting for generation to complete (Infinite Wait)...")
    await asyncio.sleep(3) # Give it time to start generating

    gen_js = """(() => {
        const cancel = document.querySelector('[data-tooltip-id="input-send-button-cancel-tooltip"]');
        if (cancel && cancel.offsetParent !== null) return true;
        const stopBtn = document.querySelector('button svg.lucide-square')?.closest('button');
        if (stopBtn && stopBtn.offsetParent !== null) return true;
        return false;
    })()"""

    extract_js = """(() => {
        const aiBlocks = Array.from(document.querySelectorAll('div.leading-relaxed.select-text'));
        if (aiBlocks.length > 0) {
            const last = aiBlocks[aiBlocks.length - 1];
            let text = last.innerText || last.textContent || '';
            const noise = 'Ask anything, @ to mention, / for workflows';
            if (text.includes(noise)) text = text.split(noise)[0];
            return text.trim();
        }
        return '';
    })()"""

    info_js = """(() => {
        const convIdMatch = window.location.href.match(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}/i);
        const convId = convIdMatch ? convIdMatch[0] : 'unknown_id';
        const title = document.title.replace(/[\\\\/:*?"<>|]/g, '_') || 'Untitled';
        return JSON.stringify({id: convId, title: title});
    })()"""

    # Infinite Loop
    while True:
        res = await eval_js(ws, gen_js)
        generating = res.get('result',{}).get('result',{}).get('value', False)
        if not generating:
            break
        await asyncio.sleep(2)

    print("[Engine] Generation finished. Extracting...")
    res_text = await eval_js(ws, extract_js)
    reply = res_text.get('result',{}).get('result',{}).get('value', '')

    res_info = await eval_js(ws, info_js)
    info_dict = json.loads(res_info.get('result',{}).get('result',{}).get('value', '{}'))
    conv_id = info_dict.get('id', 'unknown_id')
    conv_title = info_dict.get('title', 'Untitled')

    print(f"[Engine] Reply extracted ({len(reply)} chars). Saving to Ledger...")
    
    # Save to Auto-Logger Immutable Ledger
    file_name = f"{conv_id}_{conv_title}.md"
    file_path = os.path.join(CONV_DIR, file_name)
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    with open(file_path, "a", encoding="utf-8") as f:
        f.write(f"\n\n### 🙋‍♂️ [{timestamp}] USER\n{prompt}\n\n")
        f.write(f"### 🤖 [{timestamp}] ANTIGRAVITY\n{reply}\n")
        f.write("-" * 50)

    print(f"[Engine] Appended to {file_name}")
    return reply

async def run_server():
    url = get_cdp_ws_url()
    if not url: 
        print("No CDP target found. Is Antigravity running?")
        return

    print(f"Connecting to CDP: {url}")
    ctx = zmq.asyncio.Context()
    socket = ctx.socket(zmq.REP)
    socket.bind("tcp://127.0.0.1:5555")
    print("ZMQ Server Listening on tcp://127.0.0.1:5555")

    async with websockets.connect(url, max_size=None, ping_interval=None) as ws:
        await call_cdp(ws, "Runtime.enable")
        
        while True:
            # 1. Wait for request
            msg = await socket.recv_json()
            prompt = msg.get("prompt", "")
            is_new = msg.get("new_session", False)
            model = msg.get("model", None)
            
            if not prompt:
                await socket.send_json({"status": "error", "message": "empty prompt"})
                continue

            # 2. Process Task (Synchronous Lock because we await it before calling send_json)
            try:
                reply = await process_task(ws, prompt, is_new, model=model)
                await socket.send_json({"status": "ok", "reply": reply})
            except Exception as e:
                print(f"[Engine] Task error: {e}")
                await socket.send_json({"status": "error", "message": str(e)})

if __name__ == "__main__":
    asyncio.run(run_server())
