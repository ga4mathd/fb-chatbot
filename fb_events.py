"""Facebook Conversions API — gửi sự kiện Purchase khi khách đặt hàng qua Messenger"""
import requests
import hashlib
import time
from config import PAGE_ACCESS_TOKEN

PIXEL_ID = "1259289766031011"
GRAPH_URL = f"https://graph.facebook.com/v21.0/{PIXEL_ID}/events"


def _hash_sha256(value):
    """Hash theo chuẩn Facebook CAPI"""
    if not value:
        return None
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()


def send_purchase_event(psid, phone, name, product_name, price, order_id=None):
    """Gửi sự kiện Purchase lên Facebook Conversions API"""
    try:
        # Chuẩn hóa SĐT: 0xxx → 84xxx
        normalized_phone = phone
        if phone.startswith("0"):
            normalized_phone = "84" + phone[1:]

        user_data = {
            "fn": [_hash_sha256(name)],
            "ph": [_hash_sha256(normalized_phone)],
            "country": [_hash_sha256("vn")],
        }

        # Thêm PSID để match với Messenger user
        if psid:
            user_data["page_id"] = "251876041344205"
            user_data["page_scoped_user_id"] = psid

        event = {
            "event_name": "Purchase",
            "event_time": int(time.time()),
            "action_source": "chat",
            "messaging_channel": "messenger",
            "user_data": user_data,
            "custom_data": {
                "currency": "VND",
                "value": price,
                "content_name": product_name,
                "content_type": "product",
                "order_id": str(order_id) if order_id else "",
            },
        }

        payload = {
            "data": [event],
        }

        resp = requests.post(
            GRAPH_URL,
            params={"access_token": PAGE_ACCESS_TOKEN},
            json=payload,
            timeout=10,
        )

        result = resp.json()
        if resp.status_code == 200:
            print(f"✅ FB Purchase event sent: {result}")
        else:
            print(f"⚠️ FB event error: {result}")
        return result

    except Exception as e:
        print(f"❌ FB event error: {e}")
        return None
