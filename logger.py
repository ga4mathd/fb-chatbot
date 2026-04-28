"""Conversation logger — ghi lại toàn bộ hội thoại để phân tích"""
import json
import os
import time
from datetime import datetime

LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
CACHE_FILE = os.path.join(os.path.dirname(__file__), "response_cache.json")

os.makedirs(LOG_DIR, exist_ok=True)


def _today_file():
    return os.path.join(LOG_DIR, datetime.now().strftime("%Y-%m-%d") + ".jsonl")


def log_message(psid, direction, text, msg_type="text", extra=None):
    """Ghi 1 tin nhắn vào log
    direction: 'in' (khách gửi) hoặc 'out' (bot trả lời)
    """
    entry = {
        "ts": time.time(),
        "time": datetime.now().strftime("%H:%M:%S"),
        "psid": psid,
        "dir": direction,
        "type": msg_type,
        "text": text[:500],
    }
    if extra:
        entry.update(extra)

    with open(_today_file(), "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def log_order(psid, name, phone, address, product, success, error=None):
    """Ghi log đơn hàng"""
    entry = {
        "ts": time.time(),
        "time": datetime.now().strftime("%H:%M:%S"),
        "psid": psid,
        "type": "order",
        "name": name,
        "phone": phone,
        "address": address,
        "product": product,
        "success": success,
        "error": error,
    }
    with open(_today_file(), "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def log_error(psid, error_type, detail):
    """Ghi log lỗi"""
    entry = {
        "ts": time.time(),
        "time": datetime.now().strftime("%H:%M:%S"),
        "psid": psid,
        "type": "error",
        "error_type": error_type,
        "detail": str(detail)[:300],
    }
    with open(_today_file(), "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def get_daily_stats(date_str=None):
    """Lấy thống kê trong ngày"""
    if not date_str:
        date_str = datetime.now().strftime("%Y-%m-%d")
    log_file = os.path.join(LOG_DIR, date_str + ".jsonl")

    if not os.path.exists(log_file):
        return None

    stats = {
        "total_messages_in": 0,
        "total_messages_out": 0,
        "unique_users": set(),
        "orders_success": 0,
        "orders_failed": 0,
        "errors": [],
        "questions": [],  # Câu hỏi từ khách
        "voice_messages": 0,
    }

    with open(log_file, "r") as f:
        for line in f:
            try:
                entry = json.loads(line.strip())
                if entry.get("dir") == "in":
                    stats["total_messages_in"] += 1
                    stats["unique_users"].add(entry.get("psid", ""))
                    if entry.get("text"):
                        stats["questions"].append(entry["text"])
                    if entry.get("type") == "voice":
                        stats["voice_messages"] += 1
                elif entry.get("dir") == "out":
                    stats["total_messages_out"] += 1
                elif entry.get("type") == "order":
                    if entry.get("success"):
                        stats["orders_success"] += 1
                    else:
                        stats["orders_failed"] += 1
                elif entry.get("type") == "error":
                    stats["errors"].append(entry)
            except json.JSONDecodeError:
                continue

    stats["unique_users"] = len(stats["unique_users"])
    return stats


# === RESPONSE CACHE ===

def load_cache():
    try:
        with open(CACHE_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_cache(cache):
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def get_cached_response(question):
    """Tìm cached response cho câu hỏi phổ biến"""
    cache = load_cache()
    q_lower = question.lower().strip()
    for key, value in cache.items():
        if key in q_lower or q_lower in key:
            return value
    return None


def add_to_cache(question, response):
    """Thêm response vào cache"""
    cache = load_cache()
    cache[question.lower().strip()] = response
    save_cache(cache)
