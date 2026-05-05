import zmq
import sys

def chat_with_antigravity(prompt, new_session=False):
    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.connect("tcp://127.0.0.1:5555")
    
    print(f"Sending prompt: {prompt[:30]}...")
    
    # Pack the JSON payload
    payload = {
        "prompt": prompt,
        "new_session": new_session
    }
    socket.send_json(payload)
    
    print("Waiting for Antigravity to finish thinking... (This will block until done)")
    reply = socket.recv_json()
    
    if reply.get("status") == "ok":
        print("\n=== REPLY RECEIVED ===")
        print(reply.get("reply"))
    else:
        print("\n=== ERROR ===")
        print(reply.get("message"))

if __name__ == "__main__":
    if len(sys.argv) > 1:
        user_prompt = sys.argv[1]
    else:
        user_prompt = "请深度分析一下：如果你是一个金融量化分析师，你认为如何判断一只股票是否真的在进行AI转型？不要简写，详细论述。"
        
    chat_with_antigravity(user_prompt, new_session=False)
