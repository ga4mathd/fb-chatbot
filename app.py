"""Facebook Messenger Webhook Server"""
import json
import socket
import requests
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import urlparse, parse_qs
from config import VERIFY_TOKEN, PORT, HOST
from bot import handle_message, handle_postback
from voice import transcribe_voice
from messenger import send_text


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    """Handle each request in a new thread — prevents Claude CLI blocking other customers."""
    daemon_threads = True
    allow_reuse_address = True

print(f"🤖 Teedoo Bot starting on {HOST}:{PORT}...")


class WebhookHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        """Webhook verification"""
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        mode = params.get("hub.mode", [None])[0]
        token = params.get("hub.verify_token", [None])[0]
        challenge = params.get("hub.challenge", [None])[0]

        if mode == "subscribe" and token == VERIFY_TOKEN:
            print(f"✅ Webhook verified!")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(challenge.encode())
        else:
            self.send_response(403)
            self.end_headers()

    def do_POST(self):
        """Nhận tin nhắn từ Facebook"""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)

        # Trả 200 ngay lập tức (Facebook yêu cầu trong 5 giây)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"EVENT_RECEIVED")

        # Xử lý tin nhắn
        try:
            data = json.loads(body)
            if data.get("object") != "page":
                return

            # Route theo Page ID — forward sang bot CAM unified nếu không phải Teedoo
            CAM_PAGES = {
                # Tuấn
                "895350280317983": "http://127.0.0.1:8590/webhook",   # TDRT
                "703514789514453": "http://127.0.0.1:8590/webhook",   # GT
                "845635481968439": "http://127.0.0.1:8590/webhook",   # CLBH
                "782512151615149": "http://127.0.0.1:8590/webhook",   # Ăn kiêng
                # Ánh
                "719775991220354": "http://127.0.0.1:8590/webhook",   # TDRT
                "724315467421964": "http://127.0.0.1:8590/webhook",   # GT
                "815804258285258": "http://127.0.0.1:8590/webhook",   # CLBH
                "774696695729586": "http://127.0.0.1:8590/webhook",   # Ăn kiêng
                # Lành
                "733698636483379": "http://127.0.0.1:8590/webhook",   # GT
                "682033978329676": "http://127.0.0.1:8590/webhook",   # CLBH
                "745052852017081": "http://127.0.0.1:8590/webhook",   # TDRT
                "877926842063428": "http://127.0.0.1:8590/webhook",   # TDRT
                "839545279232252": "http://127.0.0.1:8590/webhook",   # Ăn kiêng
                # Dũng
                "611270258747492": "http://127.0.0.1:8590/webhook",   # GT
                "747864205086549": "http://127.0.0.1:8590/webhook",   # TDRT
                "695350323657765": "http://127.0.0.1:8590/webhook",   # CLBH
                "767093166491879": "http://127.0.0.1:8590/webhook",   # Ăn kiêng
                # VN - AI Affiliate sharing page
                "697264853472988": "http://127.0.0.1:8591/webhook",   # Nguyễn Minh Trí
            }
            for entry in data.get("entry", []):
                page_id = str(entry.get("id", ""))
                if page_id in CAM_PAGES:
                    # Forward toàn bộ request sang bot CAM
                    try:
                        requests.post(CAM_PAGES[page_id], json=data, timeout=5)
                    except:
                        pass
                    return  # Không xử lý ở Teedoo

            for entry in data.get("entry", []):
                for event in entry.get("messaging", []):
                    psid = event.get("sender", {}).get("id")
                    if not psid or psid == entry.get("id"):
                        continue  # Skip echo messages

                    # Text message
                    if "message" in event and not event["message"].get("is_echo"):
                        msg = event["message"]
                        text = msg.get("text", "")
                        # Quick reply payload
                        qr_payload = msg.get("quick_reply", {}).get("payload")
                        if qr_payload:
                            handle_postback(psid, qr_payload)
                        elif text:
                            handle_message(psid, text)
                        elif msg.get("attachments") or msg.get("sticker_id"):
                            # Handle attachments
                            from conversation import get_state as _gs
                            _state = _gs(psid) or {}
                            _step = _state.get("step", "")

                            # Đang chờ xác nhận → bất kỳ attachment nào cũng = xác nhận
                            if _step == "confirming":
                                handle_message(psid, "CONFIRM_ORDER")
                            elif msg.get("attachments"):
                                handled = False
                                for att in msg["attachments"]:
                                    att_type = att.get("type", "")
                                    if att_type == "audio":
                                        audio_url = att.get("payload", {}).get("url")
                                        if audio_url:
                                            transcribed = transcribe_voice(audio_url)
                                            if transcribed:
                                                handle_message(psid, transcribed)
                                                handled = True
                                            else:
                                                send_text(psid, "Mình chưa nghe rõ tin nhắn thoại. Bạn nhắn lại bằng text giúp mình nhé!")
                                                handled = True
                                    elif att_type == "image":
                                        send_text(psid, "Mình nhận được ảnh rồi ạ! Bạn có cần mình tư vấn thêm không? 😊")
                                        handled = True
                                    elif att_type in ("sticker", "like"):
                                        handled = True  # Ignore silently
                                if not handled:
                                    pass  # Ignore unknown attachments silently

                    # Postback (button)
                    elif "postback" in event:
                        payload = event["postback"].get("payload", "")
                        handle_postback(psid, payload)

        except Exception as e:
            import traceback
            print(f"❌ Error processing webhook: {e}")
            traceback.print_exc()

    def log_message(self, format, *args):
        """Custom log format"""
        msg = args[0] if args else ""
        if "GET /webhook" not in str(msg) and "POST /webhook" not in str(msg):
            return
        print(f"[Webhook] {msg}")


def main():
    server = ThreadingHTTPServer((HOST, PORT), WebhookHandler)
    print(f"🚀 Teedoo Bot running at http://{HOST}:{PORT} (threaded)")
    print(f"📌 Webhook URL: https://your-domain:{PORT}/webhook")
    print(f"📌 Verify Token: {VERIFY_TOKEN}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n⏹ Bot stopped.")
        server.server_close()


if __name__ == "__main__":
    main()
