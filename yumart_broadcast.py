#!/usr/bin/env python3
"""YU Mart — Broadcast tin nhắn cho khách inbox 180 ngày qua API"""
import requests
import json
import time
import random
import os
from datetime import datetime, timedelta

APP_TOKEN = "EAARh8PBSStQBRG8kO3uKw0aSz8bkIcWtJEsJT6JZBrHIVaZB85wrcCZBwS8kJT3KLB9DRMyZBxuc6fo6ddRrOeyKWBMhJr8TUsq2cdI175x6n4bZAI21jNn1OJpj7NJlWD2D7Ql4ZCNdwmuKyOuB565ojNR7KCXAsU862TZAblNCPIdX07NKVl0VbaGdzlcgNFE"
GRAPH_URL = "https://graph.facebook.com/v21.0"

PAGES = {
    "390260314507146": "YU Mart - Hàng nội địa Nhật Bản (1)",
    "318651895145855": "YU mart (2)",
}

IMAGE_PATH = os.path.join(os.path.dirname(__file__), "yumart_dhc.jpg")

MESSAGES = [
    "Chị ơi lâu rồi không thấy ghé 😊 YU Mart vừa mở nhóm Zalo riêng cho khách thân, nhắn mời chị vào luôn.\n\nTuần này ai vào nhóm mua Son DHC Lip Cream được 85k — trong cửa hàng đang 120k. Nhóm còn có deal sớm, hàng mới về thông báo trước khi đăng page.\n\nChị vào nhóm tại đây nha: https://zalo.me/g/8ssm4indrpeswwsjcsow 🌸",

    "Chị ơi YU Mart mở nhóm Zalo VIP rồi — nhắn riêng mời chị vào vì hay ghé bên mình 🙏\n\nTrong nhóm được mua Son Dưỡng DHC Lip Cream Nhật giá 85k, ngoài này 120k. Tuần này thôi nha chị, lấy số lượng có hạn.\n\nNgoài ra nhóm hay có flash sale riêng, hàng mới về YU Mart báo trước luôn. Link đây chị ơi: https://zalo.me/g/8ssm4indrpeswwsjcsow",

    "Chào chị, YU Mart nhắn thăm 😄 Vừa tạo nhóm Zalo riêng cho khách thân — deal không đăng ngoài, chỉ báo trong nhóm thôi.\n\nĐang có Son DHC Lip Cream Nhật xịn, nhóm mua 85k, cửa hàng 120k. Hết tuần này là hết giá này rồi chị ơi.\n\nLink vào nhóm nè chị: https://zalo.me/g/8ssm4indrpeswwsjcsow 🌸",

    "Chị ơi YU Mart mở nhóm Zalo VIP rồi nè! Mời chị vào vì hay ủng hộ bên mình 😊\n\nVào nhóm tuần này được mua Son Dưỡng DHC Lip Cream Nhật 85k luôn — cửa hàng đang 120k. Còn được báo hàng mới, flash sale riêng trước cả page.\n\nChị vào đây nha: https://zalo.me/g/8ssm4indrpeswwsjcsow",

    "Chị có hay dùng son dưỡng không ạ? 🌸 YU Mart đang có Son DHC Lip Cream Nhật nội địa chuẩn — khách trong nhóm Zalo VIP mua 85k, ngoài cửa hàng 120k.\n\nNhắn mời chị vì hay ghé YU Mart. Nhóm có deal riêng, hàng về thông báo sớm, thỉnh thoảng flash sale không đăng public.\n\nCòn chỗ tuần này thôi nha chị, link đây: https://zalo.me/g/8ssm4indrpeswwsjcsow 😊",
]

TELEGRAM_BOT_TOKEN = "8608385434:AAGIMcYs_sN8zpaJoXh7npSY7IcSUZ3w9Ac"
TELEGRAM_CHAT_ID = "7626448242"


def notify_telegram(msg):
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg},
            timeout=5,
        )
    except Exception:
        pass


def get_page_token(page_id):
    resp = requests.get(f"{GRAPH_URL}/{page_id}", params={
        "access_token": APP_TOKEN,
        "fields": "access_token"
    }, timeout=10)
    return resp.json().get("access_token", "")


def get_all_conversations(page_id, page_token, days=180):
    """Lấy tất cả conversations trong N ngày gần nhất"""
    since = datetime.now() - timedelta(days=days)
    conversations = []
    url = f"{GRAPH_URL}/{page_id}/conversations"
    params = {
        "access_token": page_token,
        "fields": "id,participants,updated_time",
        "limit": 100,
    }

    while url:
        resp = requests.get(url, params=params if "graph.facebook.com" in url else None, timeout=15)
        data = resp.json()

        for conv in data.get("data", []):
            updated = conv.get("updated_time", "")
            if updated:
                conv_time = datetime.fromisoformat(updated.replace("+0000", "+00:00").replace("Z", "+00:00"))
                if conv_time.replace(tzinfo=None) < since:
                    return conversations  # Đã quá 180 ngày, dừng

            # Lấy customer PSID (không phải page)
            for p in conv.get("participants", {}).get("data", []):
                if p["id"] != page_id:
                    conversations.append({
                        "psid": p["id"],
                        "name": p.get("name", "bạn"),
                        "conv_id": conv["id"],
                        "updated": updated,
                    })

        url = data.get("paging", {}).get("next")
        if not url:
            break
        params = None  # next URL already has params

    return conversations


def upload_image(page_id, page_token, image_path):
    """Upload ảnh lên page để dùng attachment_id"""
    url = f"{GRAPH_URL}/{page_id}/message_attachments"
    with open(image_path, "rb") as f:
        resp = requests.post(url, params={"access_token": page_token}, data={
            "message": json.dumps({"attachment": {"type": "image", "payload": {"is_reusable": True}}})
        }, files={"filedata": f}, timeout=30)
    result = resp.json()
    return result.get("attachment_id")


def send_message(page_id, page_token, psid, text, attachment_id=None, tag=None):
    """Gửi tin nhắn với HUMAN_AGENT tag"""
    url = f"{GRAPH_URL}/{page_id}/messages"

    # Gửi ảnh trước (nếu có)
    if attachment_id:
        img_payload = {
            "recipient": {"id": psid},
            "messaging_type": "RESPONSE",
            "message": {
                "attachment": {
                    "type": "image",
                    "payload": {"attachment_id": attachment_id}
                }
            },
        }
        resp = requests.post(url, params={"access_token": page_token}, json=img_payload, timeout=10)
        img_result = resp.json()
        if "error" in img_result:
            return img_result
        time.sleep(random.uniform(1, 3))

    # Gửi text
    payload = {
        "recipient": {"id": psid},
        "messaging_type": "RESPONSE",
        "message": {"text": text},
    }
    resp = requests.post(url, params={"access_token": page_token}, json=payload, timeout=10)
    return resp.json()


def run_broadcast(dry_run=False):
    total_sent = 0
    total_fail = 0
    total_skip = 0

    for page_id, page_name in PAGES.items():
        print(f"\n{'='*50}")
        print(f"📢 Page: {page_name} ({page_id})")
        print(f"{'='*50}")

        page_token = get_page_token(page_id)
        if not page_token:
            print(f"❌ Không lấy được token cho page {page_id}")
            continue

        # Upload ảnh
        attachment_id = None
        if os.path.exists(IMAGE_PATH):
            print("📸 Uploading ảnh DHC...")
            attachment_id = upload_image(page_id, page_token, IMAGE_PATH)
            if attachment_id:
                print(f"✅ Ảnh uploaded: {attachment_id}")
            else:
                print("⚠️ Upload ảnh thất bại, gửi text only")

        # Lấy conversations
        print("📋 Đang lấy danh sách conversations 180 ngày...")
        conversations = get_all_conversations(page_id, page_token, days=180)
        print(f"📊 Tìm thấy {len(conversations)} conversations")

        if dry_run:
            print(f"🔍 DRY RUN — không gửi thật")
            for c in conversations[:10]:
                print(f"  → {c['name']} ({c['psid']}) | {c['updated'][:10]}")
            print(f"  ... và {len(conversations) - 10} người nữa")
            continue

        # Gửi tin nhắn
        for i, conv in enumerate(conversations):
            psid = conv["psid"]
            name = conv["name"].split(" ")[0] if conv["name"] else "bạn"

            # Random tin nhắn, thay "Chị" bằng tên
            msg = random.choice(MESSAGES)
            # Giữ nguyên "Chị" vì phù hợp target audience YU Mart

            print(f"[{i+1}/{len(conversations)}] Gửi → {conv['name']} ({psid})...", end=" ")

            result = send_message(page_id, page_token, psid, msg, attachment_id)

            if "error" in result:
                error_code = result["error"].get("code", 0)
                error_msg = result["error"].get("message", "")[:100]
                print(f"❌ Error {error_code}: {error_msg}")
                total_fail += 1

                # Nếu bị rate limit → chờ
                if error_code == 4:
                    print("⏳ Rate limited, chờ 60s...")
                    time.sleep(60)
                # Nếu ngoài window → skip (expected)
                elif error_code == 10 or "outside" in error_msg.lower() or "cannot" in error_msg.lower():
                    total_skip += 1
            else:
                print(f"✅ OK")
                total_sent += 1

            # Delay random
            delay = random.uniform(3, 8)
            time.sleep(delay)

        print(f"\n📊 Kết quả page {page_name}: Gửi {total_sent} | Fail {total_fail} | Skip {total_skip}")

    # Báo cáo
    report = (
        f"📢 BROADCAST YU MART HOÀN TẤT\n"
        f"✅ Gửi thành công: {total_sent}\n"
        f"❌ Lỗi: {total_fail}\n"
        f"⏭ Skip (ngoài window): {total_skip}\n"
        f"📊 Tổng conversations: {total_sent + total_fail + total_skip}"
    )
    print(f"\n{report}")
    notify_telegram(report)


if __name__ == "__main__":
    import sys
    dry_run = "--dry" in sys.argv
    run_broadcast(dry_run=dry_run)
