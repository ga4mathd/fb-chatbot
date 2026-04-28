"""Facebook Messenger API — gửi/nhận tin nhắn"""
import requests
from config import PAGE_ACCESS_TOKEN, PAGE_ID

GRAPH_URL = "https://graph.facebook.com/v21.0"


def send_text(recipient_id, text):
    """Gửi tin nhắn text — tự chia nhỏ nếu > 2000 ký tự (Messenger limit)"""
    import time
    MAX_LEN = 1900  # để margin an toàn
    if len(text) <= MAX_LEN:
        url = f"{GRAPH_URL}/{PAGE_ID}/messages"
        payload = {
            "recipient": {"id": recipient_id},
            "messaging_type": "RESPONSE",
            "message": {"text": text},
        }
        resp = requests.post(url, params={"access_token": PAGE_ACCESS_TOKEN}, json=payload, timeout=10)
        return resp.json()

    # Split by paragraphs/newlines
    result = None
    while text:
        if len(text) <= MAX_LEN:
            chunk = text
            text = ""
        else:
            split_at = text.rfind("\n", 0, MAX_LEN)
            if split_at < 100:
                split_at = text.rfind(". ", 0, MAX_LEN)
            if split_at < 100:
                split_at = MAX_LEN
            chunk = text[:split_at].rstrip()
            text = text[split_at:].lstrip()

        url = f"{GRAPH_URL}/{PAGE_ID}/messages"
        payload = {
            "recipient": {"id": recipient_id},
            "messaging_type": "RESPONSE",
            "message": {"text": chunk},
        }
        result = requests.post(url, params={"access_token": PAGE_ACCESS_TOKEN}, json=payload, timeout=10).json()
        if text:
            time.sleep(0.5)
    return result


def send_quick_replies(recipient_id, text, replies):
    """Gửi tin nhắn với quick reply buttons
    replies = [{"title": "Option 1", "payload": "OPT_1"}, ...]
    """
    url = f"{GRAPH_URL}/{PAGE_ID}/messages"
    quick_replies = [
        {"content_type": "text", "title": r["title"], "payload": r["payload"]}
        for r in replies
    ]
    payload = {
        "recipient": {"id": recipient_id},
        "messaging_type": "RESPONSE",
        "message": {"text": text, "quick_replies": quick_replies},
    }
    resp = requests.post(url, params={"access_token": PAGE_ACCESS_TOKEN}, json=payload, timeout=10)
    return resp.json()


def send_typing(recipient_id, action="typing_on"):
    """Hiển thị typing indicator"""
    url = f"{GRAPH_URL}/{PAGE_ID}/messages"
    payload = {
        "recipient": {"id": recipient_id},
        "sender_action": action,
    }
    requests.post(url, params={"access_token": PAGE_ACCESS_TOKEN}, json=payload, timeout=5)


def get_user_profile(psid):
    """Lấy tên user từ PSID — dùng Conversations API"""
    try:
        # Conversations API trả tên participant (Profile API bị block quyền)
        resp = requests.get(
            f"{GRAPH_URL}/{PAGE_ID}/conversations",
            params={
                "access_token": PAGE_ACCESS_TOKEN,
                "fields": "participants",
                "user_id": psid,
            },
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json().get("data", [])
            if data:
                participants = data[0].get("participants", {}).get("data", [])
                for p in participants:
                    if str(p.get("id")) == str(psid):
                        name = p.get("name", "")
                        if name:
                            return {"name": name}
    except Exception as e:
        print(f"Get profile error: {e}")
    return {}
