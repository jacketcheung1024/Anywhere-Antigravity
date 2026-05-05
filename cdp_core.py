import asyncio
import json
import urllib.request
import websockets
import sys
import time

class AntigravityCDP:
    def __init__(self, port=9229):
        self.port = port
        self.msg_id = 0

    def get_ws_url(self):
        """Fetch the WebSocket debugger URL from the running Antigravity instance."""
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/list")
            with urllib.request.urlopen(req, timeout=3) as response:
                data = json.loads(response.read().decode())
            
            for target in data:
                if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                    url = target.get("url", "")
                    if "workbench.html" in url:
                        return target["webSocketDebuggerUrl"]
            
            for target in data:
                if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                    return target["webSocketDebuggerUrl"]
            
            return None
        except Exception as e:
            return None

    async def call(self, ws, method: str, params: dict = None, timeout: int = 15) -> dict:
        self.msg_id += 1
        msg_id = self.msg_id
        
        payload = {
            "id": msg_id,
            "method": method,
            "params": params or {}
        }
        await ws.send(json.dumps(payload))
        
        while True:
            try:
                resp_str = await asyncio.wait_for(ws.recv(), timeout=timeout)
                resp = json.loads(resp_str)
                if resp.get("id") == msg_id:
                    return resp
            except asyncio.TimeoutError:
                return {"error": {"message": f"CDP call {method} timed out"}}

    async def eval_js(self, ws, expr: str, timeout: int = 15):
        return await self.call(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True}, timeout)

    def log(self, msg):
        """Print to stderr so it doesn't pollute stdout (which is for the final answer)"""
        print(f"[CDP] {msg}", file=sys.stderr, flush=True)

    def _get_val(self, res):
        """Extract the value from a Runtime.evaluate response."""
        return res.get("result", {}).get("result", {}).get("value", None)

    async def get_current_model(self, ws) -> str:
        """Detect the currently selected model from the model selector button's aria-label.
        
        Returns the model name string (e.g. 'Claude Opus 4.6 (Thinking)') or 'unknown'.
        """
        # Strategy 1: aria-label on model selector button (most reliable)
        js = r"""(() => {
            const btns = document.querySelectorAll('button[aria-label]');
            for (const btn of btns) {
                const aria = btn.getAttribute('aria-label') || '';
                const match = aria.match(/current:\s*(.+)$/i);
                if (match) return match[1].trim();
            }
            // Strategy 2: Fallback to span with opacity class (skills cdp_engine style)
            const allSpans = document.querySelectorAll('span[class*="opacity-70"][class*="text-xs"]');
            for (const s of allSpans) {
                const t = s.textContent.trim();
                if (t.includes('Claude') || t.includes('Gemini') || t.includes('GPT')) return t;
            }
            return 'unknown';
        })()"""
        res = await self.eval_js(ws, js)
        return self._get_val(res) or 'unknown'

    async def switch_model(self, ws, target_model: str) -> bool:
        """Switch to a target model. Returns True on success.
        
        Steps:
          1. Read current model — skip if already on target
          2. Click the model selector button to open dropdown
          3. Click the matching option from the dropdown
          4. Verify the switch
        """
        current = await self.get_current_model(ws)
        self.log(f"Model: current='{current}', target='{target_model}'")
        
        if target_model in current:
            self.log("Model: ✅ Already on target model, skipping switch")
            return True

        # Step 2: Click the model selector button to open dropdown
        open_js = r"""(() => {
            const btns = document.querySelectorAll('button[aria-label]');
            for (const btn of btns) {
                const aria = btn.getAttribute('aria-label') || '';
                if (aria.includes('Select model') || aria.includes('current:')) {
                    btn.click();
                    return 'clicked';
                }
            }
            // Fallback: skills-style trigger via span
            const allSpans = document.querySelectorAll('span[class*="opacity-70"][class*="text-xs"]');
            for (const s of allSpans) {
                const t = s.textContent.trim();
                if (t.includes('Claude') || t.includes('Gemini') || t.includes('GPT')) {
                    const trigger = s.closest('div[class*="cursor-pointer"]') || s.closest('button');
                    if (trigger) { trigger.click(); return 'clicked_span'; }
                }
            }
            return 'not_found';
        })()"""
        
        res = await self.eval_js(ws, open_js)
        open_status = self._get_val(res)
        self.log(f"Model: open dropdown = {open_status}")
        
        if 'clicked' not in str(open_status):
            self.log("Model: ❌ Cannot open model selector")
            return False
        
        await asyncio.sleep(0.5)

        # Step 3: Click the target model option
        # The dropdown shows buttons with model names as text content
        escaped_target = target_model.replace("'", "\\'")
        select_js = f"""(() => {{
            const buttons = document.querySelectorAll('button');
            for (const btn of buttons) {{
                const text = (btn.innerText || btn.textContent || '').trim();
                if (text.includes('{escaped_target}')) {{
                    btn.click();
                    return JSON.stringify({{clicked: text}});
                }}
            }}
            // Also check div-based options (skills-style dropdown)
            const items = document.querySelectorAll('div[class*="cursor-pointer"][class*="hover"]');
            for (const item of items) {{
                const spans = item.querySelectorAll('span');
                for (const span of spans) {{
                    if (span.textContent.trim().includes('{escaped_target}')) {{
                        item.click();
                        return JSON.stringify({{clicked: span.textContent.trim()}});
                    }}
                }}
            }}
            return JSON.stringify({{error: 'not_found'}});
        }})()"""
        
        res = await self.eval_js(ws, select_js)
        raw = self._get_val(res) or '{}'
        try:
            select_result = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            select_result = {"error": raw}
        
        self.log(f"Model: select = {json.dumps(select_result, ensure_ascii=False)}")
        
        if select_result.get("error"):
            self.log(f"Model: ❌ Target '{target_model}' not found in dropdown")
            return False
        
        await asyncio.sleep(1.0)

        # Step 4: Verify
        new_model = await self.get_current_model(ws)
        self.log(f"Model: after switch = '{new_model}'")
        
        if target_model in new_model:
            self.log("Model: ✅ Switch successful")
            return True
        else:
            # Partial match is acceptable (e.g. provider changed)
            self.log(f"Model: ⚠️ Switch result uncertain (got '{new_model}')")
            return True

    async def get_quota(self, ws) -> list[dict]:
        """Read quota info from the cached Antigravity Quota widget.
        
        Returns a list of dicts like:
            [{"model": "Claude Opus 4.6 (Thinking)", "percent": 60.0, "resets_in": "1h 49m", "resets_at": "2026/05/04 16:21"}, ...]
        
        This reads the DOM cache only — no API calls, no quota consumed.
        """
        import re as _re
        
        js = r"""(() => {
            const widget = document.querySelector('.quick-input-widget');
            if (!widget) return JSON.stringify([]);
            const rows = widget.querySelectorAll('[role="option"]');
            const items = [];
            const seen = new Set();
            for (const row of rows) {
                const aria = row.getAttribute('aria-label') || '';
                if (!aria || seen.has(aria)) continue;
                seen.add(aria);
                items.push(aria);
            }
            return JSON.stringify(items);
        })()"""
        
        res = await self.eval_js(ws, js)
        raw = self._get_val(res) or '[]'
        try:
            aria_labels = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return []
        
        quotas = []
        for label in aria_labels:
            # Parse: "circle-outline  Gemini 3 Flash, ▓▓▓▓▓▓▓▓▓▓ 100.0%, Resets in: 4h 51m (2026/05/04 19:23), Model Quotas"
            # or: "check  Claude Opus 4.6 (Thinking), ▓▓▓▓▓▓░░░░ 60.0%, Resets in: 1h 49m (2026/05/04 16:21)"
            m = _re.search(r'(?:check|circle-outline)\s+(.+?),\s*[▓░]+\s*([\d.]+)%.*?Resets in:\s*(\S+(?:\s+\S+)?)\s*\(([^)]+)\)', label)
            if m:
                quotas.append({
                    "model": m.group(1).strip(),
                    "percent": float(m.group(2)),
                    "resets_in": m.group(3).strip(),
                    "resets_at": m.group(4).strip(),
                })
        
        return quotas

    async def send_and_wait(self, prompt: str, timeout: int = 600, model: str = None) -> str:
        """Send a prompt and wait for the response.
        
        Args:
            prompt: The prompt text to send
            timeout: Max wait time in seconds
            model: Optional target model name (e.g. 'Claude Opus 4.6 (Thinking)').
                   If provided, detects current model and switches if needed.
                   If None, uses whatever model is currently selected.
        """
        ws_url = self.get_ws_url()
        if not ws_url:
            raise Exception("Could not find Antigravity CDP WebSocket.")

        self.log(f"Connecting to: {ws_url}")
        
        async with websockets.connect(ws_url, max_size=None) as ws:
            await self.call(ws, "Runtime.enable")
            
            # 1. Wait for idle (patiently wait for any ongoing task to finish to save quota)
            self.log("Waiting for any ongoing Antigravity task to finish...")
            wait_idle_js = """
            (() => {
                const cancel = document.querySelector('[data-tooltip-id="input-send-button-cancel-tooltip"]');
                if (cancel && cancel.offsetParent !== null) return "generating";
                const stopBtn = document.querySelector('button svg.lucide-square')?.closest('button');
                if (stopBtn && stopBtn.offsetParent !== null) return "generating";
                
                return "idle";
            })()
            """
            
            idle_wait_start = time.time()
            while True:
                res = await self.eval_js(ws, wait_idle_js)
                status = res.get("result", {}).get("result", {}).get("value", "loading")
                if status == "idle":
                    break
                
                elapsed = int(time.time() - idle_wait_start)
                if elapsed > timeout:
                    raise Exception(f"Timed out waiting for previous task to finish after {timeout} seconds.")
                
                if elapsed % 15 == 0 and elapsed > 0:
                    self.log(f"Previous task is still running... patiently waiting ({elapsed}s elapsed)")
                    
                await asyncio.sleep(1)

            # 2. Model switch (if requested)
            if model:
                self.log(f"Model switch requested: '{model}'")
                switch_ok = await self.switch_model(ws, model)
                if not switch_ok:
                    self.log("⚠️ Model switch failed, continuing with current model")
                await asyncio.sleep(0.5)

            # 3. Clear context (New Chat)
            self.log("Clearing chat context (New Chat)...")
            await self.call(ws, "Input.dispatchKeyEvent", {
                "type": "keyDown", "modifiers": 10, "key": "L", "code": "KeyL", "windowsVirtualKeyCode": 76,
            })
            await self.call(ws, "Input.dispatchKeyEvent", {
                "type": "keyUp", "modifiers": 10, "key": "L", "code": "KeyL", "windowsVirtualKeyCode": 76,
            })
            await asyncio.sleep(0.8)
            
            # 3. Focus Editor
            focus_js = """
            (() => {
                const editors = [...document.querySelectorAll('#conversation [contenteditable="true"], #chat [contenteditable="true"], #cascade [contenteditable="true"]')]
                  .filter(el => el.offsetParent !== null);
                const editor = editors.at(-1) || document.querySelector('.monaco-editor textarea, [contenteditable="true"]');
                
                if (!editor) return "editor_not_found";
                
                editor.focus();
                document.execCommand?.("selectAll", false, null);
                document.execCommand?.("delete", false, null);
                
                return "focused";
            })()
            """
            await self.eval_js(ws, focus_js)
            
            # 4. Insert prompt
            self.log("Typing prompt...")
            await self.call(ws, "Input.insertText", {"text": prompt})
            await asyncio.sleep(0.5)
            
            # 5. Send
            send_js = """
            (() => {
                const sendBtn = document.querySelector('[aria-label="Send"], svg.lucide-arrow-right, svg.lucide-arrow-up');
                if (sendBtn) {
                     const btn = sendBtn.closest('button') || sendBtn.closest('.cursor-pointer') || sendBtn;
                     if (btn && !btn.disabled) {
                         btn.click();
                         return "clicked";
                     }
                }
                return "not_clicked";
            })()
            """
            res = await self.eval_js(ws, send_js)
            send_status = res.get("result", {}).get("result", {}).get("value", "error")
            
            if send_status != "clicked":
                self.log("Send button not clickable, using CDP Enter key...")
                # Re-focus just in case
                await self.eval_js(ws, focus_js)
                await asyncio.sleep(0.2)
                await self.call(ws, "Input.dispatchKeyEvent", {
                    "type": "rawKeyDown", "key": "Enter", "code": "Enter",
                    "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13
                })
                await asyncio.sleep(0.05)
                await self.call(ws, "Input.dispatchKeyEvent", {
                    "type": "keyUp", "key": "Enter", "code": "Enter",
                    "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13
                })
            
            # 6. Wait for generation
            self.log("Waiting for Antigravity to think...")
            poll_js = """
            (() => {
                const cancel = document.querySelector('[data-tooltip-id="input-send-button-cancel-tooltip"]');
                if (cancel && cancel.offsetParent !== null) return true;
                const stopBtn = document.querySelector('button svg.lucide-square')?.closest('button');
                if (stopBtn && stopBtn.offsetParent !== null) return true;
                return false;
            })()
            """
            
            await asyncio.sleep(2)
            start_time = time.time()
            while True:
                res = await self.eval_js(ws, poll_js)
                is_generating = res.get("result", {}).get("result", {}).get("value", False)
                if not is_generating:
                    break
                
                elapsed = int(time.time() - start_time)
                if elapsed > timeout:
                    raise Exception(f"Generation timed out after {timeout} seconds.")
                    
                if elapsed % 10 == 0:
                    self.log(f"Still working... ({elapsed}s elapsed)")
                    
                await asyncio.sleep(1)
            
            await asyncio.sleep(1.5) # Wait for DOM to settle
            
            # 7. Extract
            self.log("Extracting response...")
            extract_js = """
            (() => {
                const aiBlocks = Array.from(document.querySelectorAll('div.leading-relaxed.select-text'));
                
                if (aiBlocks.length > 0) {
                    const last = aiBlocks[aiBlocks.length - 1];
                    let text = last.innerText || last.textContent || '';
                    
                    const noise = "Ask anything, @ to mention, / for workflows";
                    if (text.includes(noise)) {
                        text = text.split(noise)[0];
                    }
                    
                    return text.trim();
                }
                
                return "Extraction failed or empty.";
            })()
            """
            res = await self.eval_js(ws, extract_js)
            extracted = res.get("result", {}).get("result", {}).get("value", "Extraction failed or empty.")
                
            return extracted
