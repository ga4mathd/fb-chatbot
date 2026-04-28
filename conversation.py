"""Conversation state management — lưu trạng thái hội thoại mỗi khách"""
import json
import os
import time
import fcntl
import threading

STATE_FILE = os.path.join(os.path.dirname(__file__), "conversations.json")
_LOCK_FILE = STATE_FILE + ".lock"
_thread_lock = threading.Lock()


def _load():
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(data):
    # Atomic write with file + thread locking
    lock_fd = open(_LOCK_FILE, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()


def get_state(psid):
    """Lấy state của 1 user. Trả về dict hoặc None nếu chưa có."""
    data = _load()
    state = data.get(psid)
    if state:
        # Xóa state cũ hơn 24h
        if time.time() - state.get("updated_at", 0) > 86400:
            del data[psid]
            _save(data)
            return None
    return state


def set_state(psid, **kwargs):
    """Cập nhật state cho 1 user. Merge với state hiện tại."""
    with _thread_lock:
        data = _load()
        current = data.get(psid, {})
        current.update(kwargs)
        current["updated_at"] = time.time()
        data[psid] = current
        _save(data)
        return current


def clear_state(psid):
    """Xóa state của 1 user."""
    with _thread_lock:
        data = _load()
        data.pop(psid, None)
        _save(data)


def get_all_states():
    """Debug: xem tất cả conversations."""
    return _load()
