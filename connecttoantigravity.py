import argparse
import asyncio
import sys
import os

# Add current directory to path to ensure cdp_core can be imported
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from cdp_core import AntigravityCDP

async def main():
    parser = argparse.ArgumentParser(description="Antigravity CLI Interface")
    parser.add_argument("message", nargs="?", help="The message to send to Antigravity")
    parser.add_argument("--timeout", type=int, default=600, help="Max wait time in seconds (default 600)")
    parser.add_argument("--port", type=int, default=9229, help="CDP Port (default 9229)")
    parser.add_argument("--model", type=str, default=None,
                        help="Target model name (e.g. 'Claude Opus 4.6 (Thinking)'). "
                             "If provided, detects current model and switches if needed.")
    
    args = parser.parse_args()
    
    message = args.message
    
    # Allow reading from stdin if no message is provided via argument
    if not message:
        if not sys.stdin.isatty():
            message = sys.stdin.read().strip()
        
    if not message:
        print("Error: No message provided. Use 'python connecttoantigravity.py \"hello\"' or pipe from stdin.", file=sys.stderr)
        sys.exit(1)

    cdp = AntigravityCDP(port=args.port)
    
    try:
        reply = await cdp.send_and_wait(message, timeout=args.timeout, model=args.model)
        # 纯净输出到 stdout
        print(reply)
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
