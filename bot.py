"""Bot AI chốt đơn — xử lý tin nhắn từ khách"""
import re
import subprocess
import os
import threading
import requests
from messenger import send_text, send_quick_replies, send_typing, get_user_profile
from conversation import get_state, set_state, clear_state
from pancake import create_order, lookup_order_by_phone
from config import PRODUCTS, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from logger import log_message, log_order, log_error, get_cached_response, add_to_cache
from fb_events import send_purchase_event

CLAUDE_CLI = "/home/claude/.local/bin/claude"
TRAINING_FILE = os.path.join(os.path.dirname(__file__), "training.md")

# Follow-up tracking
_followup_timers = {}

def schedule_followup(psid, delay_seconds=600):
    """Lên lịch follow-up nếu khách im sau delay_seconds (mặc định 10 phút)"""
    # Cancel timer cũ nếu có
    if psid in _followup_timers:
        _followup_timers[psid].cancel()

    def do_followup():
        state = get_state(psid) or {}
        step = state.get("step", "new")
        # Chỉ follow-up nếu khách chưa vào flow mua, chưa paused, và chưa mua
        if step in ("new", "waiting_name") and not state.get("purchased"):
            send_quick_replies(psid,
                "Bạn ơi, mình thấy bạn đang quan tâm sách AI AFFILIATE 2026 🙌\n\n"
                "Hiện đang có ưu đãi TẶNG KÈM khóa học AI + cộng đồng hỗ trợ trọn đời cho người mới!\n"
                "Bảo hành hoàn tiền 30 ngày nếu không hài lòng. Bạn muốn đặt không ạ?",
                [
                    {"title": "🛒 Đặt ngay 349K", "payload": "MUA_SACH"},
                    {"title": "💬 Hỏi thêm", "payload": "TU_VAN"},
                ]
            )
            log_message(psid, "out", "[FOLLOW-UP] Nhắc mua sau 10 phút", msg_type="followup")
        _followup_timers.pop(psid, None)

    timer = threading.Timer(delay_seconds, do_followup)
    timer.daemon = True
    timer.start()
    _followup_timers[psid] = timer

with open(TRAINING_FILE, "r") as f:
    TRAINING_DATA = f.read()


def notify_telegram(msg):
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg},
            timeout=5,
        )
    except Exception:
        pass


def get_chat_history(psid, limit=10):
    """Lấy lịch sử chat gần nhất của khách"""
    try:
        log_file = os.path.join(os.path.dirname(__file__), "logs",
                                __import__('datetime').datetime.now().strftime("%Y-%m-%d") + ".jsonl")
        if not os.path.exists(log_file):
            return ""
        history = []
        with open(log_file, "r") as f:
            for line in f:
                try:
                    e = __import__('json').loads(line.strip())
                    if e.get("psid") == psid and e.get("dir") in ("in", "out"):
                        role = "Khách" if e["dir"] == "in" else "Bot"
                        history.append(f"{role}: {e.get('text', '')[:200]}")
                except:
                    continue
        return "\n".join(history[-limit:])
    except:
        return ""


def call_claude_ai(system_prompt, user_message, chat_history=""):
    history_block = ""
    if chat_history:
        history_block = f"\n\nLỊCH SỬ HỘI THOẠI (gần nhất):\n{chat_history}\n"

    prompt = f"""{system_prompt}{history_block}

Tin nhắn MỚI NHẤT của khách: "{user_message}"

QUY TẮC TRẢ LỜI:
- Đọc lịch sử hội thoại để KHÔNG lặp lại câu chào hay giới thiệu đã nói
- Nếu đã chào rồi → KHÔNG chào lại, đi thẳng vào tư vấn
- Nếu khách nói "dạ", "ừ", "ok" → hiểu là đồng ý/muốn nghe tiếp → tiến tới bước tiếp theo
- Theo flow: chào → hỏi nhu cầu/pain point → trình bày giải pháp → chốt đơn
- Tối đa 3-4 câu, tự nhiên, thân thiện, không markdown
- Khi khách sẵn sàng → hướng dẫn nhắn "Mua sách" để lên đơn"""

    try:
        result = subprocess.run(
            [CLAUDE_CLI, "--print"],
            input=prompt,
            capture_output=True,
            text=True,
            timeout=30,
            env={**os.environ, "PATH": "/home/claude/.local/bin:/usr/local/bin:/usr/bin:/bin"},
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception as e:
        print(f"Claude CLI error: {e}")
    return None


def extract_phone(text):
    match = re.search(r"(?:0|\+84)\d{9,10}", text.replace(" ", "").replace(".", "").replace("-", ""))
    return match.group(0) if match else None


def extract_address(text):
    """Nhận diện địa chỉ — phải có dấu hiệu rõ ràng là địa chỉ giao hàng"""
    text_lower = text.lower()
    # Từ khóa địa chỉ rõ ràng
    addr_keywords = [
        r"(?:quận|huyện|tỉnh|tp|thành phố|phường|xã|đường|phố|ngõ|ngách|hẻm|kiệt|tổ|khu phố|kp\b|thôn|ấp|làng|xóm|bản|thị trấn|thị xã|tt\b|kcn|khu công nghiệp|lô|số nhà|tòa|chung cư|cccc|căn hộ|khu đô thị|kđt|kdc|khu dân cư|ktt|khu tập thể|liền kề|biệt thự|kiot|ki ốt|đại lộ|khối|tầng|phòng)\s?",
        r"(?:hà nội|hcm|hn\b|đà nẵng|sài gòn|sg\b|hải phòng|hp\b|cần thơ|bắc ninh|bắc giang|hưng yên|hải dương|thái bình|nam định|ninh bình|thanh h[oó][aá]|nghệ an|hà tĩnh|quảng bình|quảng trị|huế|quảng nam|quảng ngãi|bình định|phú yên|khánh hòa|ninh thuận|bình thuận|đồng nai|bình dương|bình phước|tây ninh|long an|tiền giang|bến tre|vĩnh long|đồng tháp|an giang|kiên giang|hậu giang|sóc trăng|bạc liêu|cà mau|lào cai|yên bái|phú thọ|vĩnh phúc|thái nguyên|tuyên quang|hà giang|cao bằng|bắc kạn|lạng sơn|sơn la|điện biên|lai châu|hòa bình|quảng ninh|đắk lắk|đắk nông|dak lak|gia lai|kon tum|lâm đồng|đà lạt|bà rịa|vũng tàu|brvt\b|phú quốc|mê linh|đông anh|gia lâm|sóc sơn|thanh trì|hoài đức|thạch thất|chương mỹ|ba vì|phúc thọ|đan phượng|từ liêm|cầu giấy|đống đa|hai bà trưng|hoàn kiếm|ba đình|tây hồ|long biên|hoàng mai|thanh xuân|hà đông|nam từ liêm|bắc từ liêm|thủ đức|gò vấp|bình thạnh|phú nhuận|tân bình|tân phú|bình tân|nhà bè|hóc môn|củ chi|cần giờ|bình chánh|ứng hòa|mỹ đức|phú xuyên|thường tín|thanh oai|quốc oai|sầm sơn|quận \d+|q\d+\b)",
    ]
    has_keyword = any(re.search(p, text_lower) for p in addr_keywords)
    # Số nhà + tên đường (ít nhất 2 từ sau số)
    has_house_number = bool(re.search(r"\d+[a-zA-ZÀ-ỹ/]?\s*[,\-]?\s*[a-zA-ZÀ-ỹ]+\s+[a-zA-ZÀ-ỹ]+", text))
    # Nhiều phần cách nhau bởi dấu phẩy HOẶC dấu gạch ngang (VD: "nội duệ - tiên du - bắc ninh")
    separators = re.split(r"[,\-–]", text)
    has_multi_parts = len(separators) >= 2 and len(text) >= 15

    # Relaxed: text dài >= 20 chars + có số + có >= 3 từ → likely địa chỉ
    has_number_and_words = bool(re.search(r'\d', text)) and len(text.split()) >= 3 and len(text) >= 20

    if has_keyword or (has_house_number and has_multi_parts) or (has_multi_parts and any(re.search(p, text_lower) for p in addr_keywords)) or (has_number_and_words and has_multi_parts):
        return text.strip()
    return None


CORRECT_URLS = {
    'teedoo.io/affiliate': 'teedoo.io/affiliate',
    'teedoo.io/san-pham/ai-lam-giau': 'teedoo.io/san-pham/ai-lam-giau',
    'teedoo.io/videoaff2026': 'teedoo.io/videoaff2026',
}

def fix_urls(text):
    """Fix các URL bị AI viết sai/rút gọn"""
    # Fix teedoo.io URLs bị cắt ngắn hoặc sai
    text = re.sub(r'teedoo\.io/affi(?!liate)\b\S*', 'teedoo.io/affiliate', text)
    text = re.sub(r'teedoo\.io/aff(?!iliate)\b\S*', 'teedoo.io/affiliate', text)
    text = re.sub(r'teedoo\.io/video(?!aff2026)\b\S*', 'teedoo.io/videoaff2026', text)
    text = re.sub(r'teedoo\.io/san-pham/ai(?!-lam-giau)\S*', 'teedoo.io/san-pham/ai-lam-giau', text)
    return text


COMMON_HO = {'nguyễn', 'nguyen', 'trần', 'tran', 'lê', 'le', 'phạm', 'pham',
    'hoàng', 'hoang', 'huỳnh', 'huynh', 'phan', 'vũ', 'vu', 'võ', 'vo',
    'đặng', 'dang', 'bùi', 'bui', 'đỗ', 'do', 'hồ', 'ho', 'ngô', 'ngo',
    'dương', 'duong', 'lý', 'ly', 'đào', 'dao', 'đinh', 'dinh', 'mai',
    'trương', 'truong', 'lương', 'luong', 'tô', 'to', 'hà', 'ha',
    'tạ', 'ta', 'cao', 'lâm', 'lam', 'châu', 'chau', 'tăng', 'tang',
    'quách', 'quach', 'lưu', 'luu', 'trịnh', 'trinh', 'doãn', 'doan'}

def is_vietnamese_name(text):
    """Check xem text có phải tên người Việt hợp lệ không.
    Yêu cầu: chứa họ Việt phổ biến (đầu hoặc cuối), 2-5 từ, toàn chữ cái."""
    text = text.strip()
    if len(text) < 3 or len(text) > 40:
        return False
    # Phải toàn chữ cái unicode + khoảng trắng
    if not re.match(r'^[\w\s]+$', text, re.UNICODE) or re.search(r'\d', text):
        return False
    words = text.split()
    if len(words) < 2 or len(words) > 5:
        return False
    if is_profanity(text):
        return False
    # Họ Việt phải nằm ở từ đầu HOẶC từ cuối (khách hay viết tên trước họ sau)
    first_word = words[0].lower()
    last_word = words[-1].lower()
    return first_word in COMMON_HO or last_word in COMMON_HO


BAD_WORDS = [
    'ngu', 'chó', 'đĩ', 'lồn', 'cặc', 'đụ', 'địt', 'mẹ mày', 'dmm', 'vcl', 'vl',
    'đéo', 'shit', 'fuck', 'bitch', 'ass', 'damn', 'dick', 'dốt', 'khốn', 'nát',
    'óc chó', 'thằng', 'con mẹ', 'bố mày', 'mày', 'tao', 'cứt', 'đồ ngu',
    'chết', 'điên', 'khùng', 'ngớ ngẩn', 'blm', 'clm', 'wtf',
]
# Pre-compile regex patterns với word boundary để không match substring (VD: "nguyễn" chứa "ngu")
_BAD_PATTERNS = [re.compile(r'(?:^|\s)' + re.escape(w) + r'(?:\s|$)', re.IGNORECASE) for w in BAD_WORDS]

def is_profanity(text):
    """Check xem text có chứa từ tục/xúc phạm không (word boundary, không match substring)"""
    text_lower = text.lower().strip()
    return any(p.search(text_lower) for p in _BAD_PATTERNS)


def is_order_info(text):
    """Check xem text có chứa thông tin đặt hàng (SĐT, địa chỉ, hoặc tên người) không"""
    return bool(extract_phone(text) or extract_address(text) or is_vietnamese_name(text))


def try_parse_all_info(text):
    """Thử parse tên + SĐT + địa chỉ từ 1 tin nhắn dài"""
    phone = extract_phone(text)

    # Tách theo dòng
    parts = re.split(r"[\n]+", text)
    parts = [p.strip() for p in parts if p.strip()]

    name = None
    address = None

    if len(parts) == 1:
        # Chỉ 1 dòng → check toàn bộ text là địa chỉ (tránh split dấu phẩy phá địa chỉ)
        if extract_address(text):
            address = text.strip()
        elif is_vietnamese_name(text):
            name = text.strip()
    else:
        # Nhiều dòng → parse từng dòng
        for part in parts:
            if extract_phone(part) and not phone:
                phone = extract_phone(part)
            elif not address and extract_address(part):
                address = part.strip()
            elif not name and is_vietnamese_name(part):
                name = part.strip()

    return name, phone, address


def handle_message(psid, text):
    """Xử lý 1 tin nhắn từ khách"""
    send_typing(psid)
    text = text.strip()
    text_lower = text.lower().strip()
    log_message(psid, "in", text)
    # Cancel follow-up timer khi khách nhắn lại
    if psid in _followup_timers:
        _followup_timers[psid].cancel()
        _followup_timers.pop(psid, None)
    state = get_state(psid) or {}
    step = state.get("step", "new")

    # ======= CHECK KHÁCH MUỐN NÓI CHUYỆN VỚI NGƯỜI THẬT → DỪNG BOT =======
    want_human_keywords = [
        'người thật', 'nhân viên', 'nói chuyện với người', 'ai trả lời',
        'bot trả lời', 'máy trả lời', 'không muốn nói với bot', 'mệt quá',
        'để ai', 'gặp nhân viên', 'gặp người', 'gặp admin', 'gặp chủ shop',
        'muốn gặp', 'cho gặp', 'kết nối nhân viên', 'nv tư vấn',
        'real person', 'human', 'staff', 'not a bot', 'talk to someone',
    ]
    frustrated_keywords = [
        'mất thời gian', 'vô dụng', 'không giúp được', 'hỗ trợ được cái gì',
        'chán quá', 'tệ quá', 'tào lao', 'không hỗ trợ', 'vớ vẩn',
        'lừa đảo', 'scam', 'phí thời gian',
        'waste', 'useless', 'terrible', 'worst',
    ]
    # Short words that need word boundary check (tránh match substring như "Nguyễn" chứa "ngu")
    _frustrated_short = [re.compile(r'(?:^|\s)' + re.escape(w) + r'(?:\s|$)', re.IGNORECASE)
                         for w in ['ngu', 'điên', 'khùng', 'dở']]
    is_frustrated = (
        any(kw in text_lower for kw in frustrated_keywords) or
        any(p.search(text_lower) for p in _frustrated_short)
    )
    if any(kw in text_lower for kw in want_human_keywords) or is_frustrated:
        clear_state(psid)
        set_state(psid, step="paused")
        send_text(psid, "Dạ mình xin lỗi vì chưa hỗ trợ tốt ạ! Nhân viên sẽ trả lời bạn ngay, bạn chờ chút xíu nhé 🙏")
        notify_telegram(f"⚠️ KHÁCH CẦN HỖ TRỢ\nPSID: {psid}\nTin nhắn: {text}\n→ Bot đã dừng, cần người rep!")
        return

    # Nếu đang paused (chờ nhân viên) → không rep
    if step == "paused":
        return

    # ======= KHÁCH KHÔNG TRUY CẬP ĐƯỢC KHÓA HỌC =======
    course_access_keywords = [
        'không truy cập', 'không vào được', 'không có dữ liệu', 'khóa học',
        'không đăng nhập', 'không xem được', 'số điện thoại không', 'không tìm thấy đơn',
        'truy cập khóa học', 'vào khóa học', 'mở khóa học', 'xem video',
        'học video', 'không mở được', 'video bị khóa',
    ]
    if any(kw in text_lower for kw in course_access_keywords):
        send_text(psid,
            "Dạ bạn ơi, nếu nhập SĐT mà báo không có dữ liệu đơn hàng thì bạn thử nhập số 0986603861 nhé!\n\n"
            "Đó là số hệ thống, bạn sẽ truy cập được khóa học ngay ạ 😊\n"
            "Nếu vẫn lỗi thì nhắn lại mình hỗ trợ tiếp nha!"
        )
        return

    # ======= KHÁCH HỎI TRẠNG THÁI VẬN CHUYỂN =======
    shipping_keywords = [
        'bao giờ giao', 'khi nào nhận', 'trạng thái đơn', 'check đơn', 'kiểm tra đơn',
        'đơn hàng', 'mã vận đơn', 'tracking', 'vận chuyển', 'giao hàng',
        'đơn tới đâu', 'đơn đến đâu', 'ship tới đâu', 'giao tới đâu',
        'đơn của tôi', 'đơn của mình', 'đã giao chưa',
        'gửi chưa', 'check dùm', 'check giúp', 'check hộ', 'kiểm tra giúp',
        'sách gửi', 'giao chưa', 'nhận chưa', 'tới chưa', 'đến chưa',
        'sách tới đâu', 'sách đến đâu', 'hàng tới đâu', 'hàng đến đâu',
        'sách đã giao', 'hàng đã giao', 'check sách', 'tra đơn',
        'ship chưa', 'đã ship', 'gửi hàng chưa', 'nhận sách', 'nhận hàng chưa',
        'kiểm tra dùm', 'check dùm mình', 'hàng gửi chưa',
        'đặt đến đâu', 'đặt tới đâu', 'kiểm tra cho', 'kiểm tra xem',
        'đến đâu rồi', 'tới đâu rồi', 'gửi sách', 'gửi chưa vậy',
        'sách đâu', 'hàng đâu', 'đơn đâu', 'ship đến đâu',
        'chưa thấy giao', 'sao chưa giao', 'chưa nhận được', 'chưa giao',
        'nhớ gửi', 'gửi cho mình', 'bao giờ nhận', 'mấy ngày nữa',
    ]
    # Detect shipping intent: có "kiểm tra"/"check" + "sách"/"đơn"/"hàng"/"đặt"
    _has_check = any(w in text_lower for w in ['kiểm tra', 'check', 'tra cứu', 'xem'])
    _has_order_ref = any(w in text_lower for w in ['sách', 'đơn', 'hàng', 'đặt', 'mua', 'ship', 'giao'])
    _is_shipping_intent = _has_check and _has_order_ref
    # Khách nhắn địa chỉ giao hàng mà không có "kiểm tra/check" → đặt mới, không phải check đơn cũ
    _is_new_order_signal = bool(extract_address(text)) and not _has_check
    if step == "waiting_shipping_phone":
        # Khách vừa gửi SĐT để check đơn
        phone_check = extract_phone(text)
        if phone_check:
            _check_and_reply_shipping(psid, phone_check)
            clear_state(psid)
        else:
            send_text(psid, "Bạn gửi SĐT đặt hàng để mình tra cứu nhé (VD: 0912345678)")
        return

    if (any(kw in text_lower for kw in shipping_keywords) or _is_shipping_intent) and not _is_new_order_signal:
        # Thử lấy SĐT từ tin nhắn luôn
        phone_in_msg = extract_phone(text)
        if phone_in_msg:
            _check_and_reply_shipping(psid, phone_in_msg)
            return
        # Không có SĐT → xin SĐT
        set_state(psid, step="waiting_shipping_phone")
        send_text(psid, "Dạ bạn cho mình SĐT đặt hàng để mình kiểm tra trạng thái đơn nhé! 📦")
        return

    # ======= CHECK YÊU CẦU HẬU ĐƠN HÀNG KHÁC (hủy, sửa đơn, etc.) =======
    post_order_keywords = [
        'hủy đơn', 'hủy giúp', 'đơn trùng', 'đặt trùng',
        'sửa đơn', 'đổi địa chỉ', 'đổi sđt',
        'xác nhận lại', 'chỉ đặt', 'hủy', 'cancel', 'hoàn tiền', 'trả hàng',
    ]
    # "đã đặt", "đặt rồi", "mua rồi" + "chưa giao/chưa nhận" → shipping flow, không phải post_order
    _shipping_cues = ['chưa giao', 'chưa nhận', 'chưa thấy', 'chưa thay', 'chưa có', 'chưa tới',
                      'chưa đến', 'chưa ship', 'đến đâu', 'tới đâu', 'bao giờ', 'khi nào']
    _ordered_words = ['đã đặt', 'đặt rồi', 'đặt rui', 'mua rồi', 'đã mua', 'mua rồi mà']
    _has_ordered = any(kw in text_lower for kw in _ordered_words)
    _has_shipping_cue = any(kw in text_lower for kw in _shipping_cues)

    # Nếu khách nói "đặt rồi + chưa giao" → chuyển vào shipping flow
    if _has_ordered and _has_shipping_cue and not _is_new_order_signal:
        phone_in_msg = extract_phone(text)
        if phone_in_msg:
            _check_and_reply_shipping(psid, phone_in_msg)
            return
        set_state(psid, step="waiting_shipping_phone")
        send_text(psid, "Dạ bạn cho mình SĐT đặt hàng để mình kiểm tra trạng thái đơn nhé! 📦")
        return

    text_lower = text.lower().strip()
    is_post_order = any(kw in text_lower for kw in post_order_keywords)

    if is_post_order:
        # Clear order flow state — khách đang hỏi về đơn cũ, không đặt mới
        clear_state(psid)
        chat_history = get_chat_history(psid)
        ai_response = call_claude_ai(get_consult_prompt(), text, chat_history)
        if ai_response:
            send_text(psid, ai_response)
        else:
            send_text(psid, "Mình ghi nhận yêu cầu rồi ạ! Mình sẽ kiểm tra và phản hồi lại sớm nhất nhé 🙏")
        # Gửi thông báo cho Vanh về yêu cầu hậu đơn hàng
        profile = get_user_profile(psid)
        customer_name = profile.get("name", psid)
        notify_telegram(
            f"📋 YÊU CẦU HẬU ĐƠN HÀNG\n"
            f"👤 {customer_name}\n"
            f"💬 \"{text}\"\n"
            f"🤖 Bot đã trả lời, cần Vanh kiểm tra xử lý!"
        )
        return

    # ======= ĐANG TRONG FLOW ĐẶT HÀNG =======
    if step in ("waiting_name", "waiting_phone", "waiting_address"):
        name_parsed, phone_parsed, address_parsed = try_parse_all_info(text)
        has_order_info = is_order_info(text)

        # Nếu KHÔNG có thông tin đặt hàng → khách đang hỏi/nói chuyện → route AI
        if not has_order_info:
            chat_history = get_chat_history(psid)
            ai_response = call_claude_ai(get_consult_prompt(), text, chat_history)
            if ai_response:
                send_text(psid, ai_response)
            else:
                send_text(psid, "Bạn cứ hỏi mình nhé! 😊")
            # Không nhắc "gửi Họ tên" nữa — nếu khách muốn mua tiếp sẽ tự gửi info
            return

        # === CÓ thông tin đặt hàng → parse và xử lý ===
        if step == "waiting_name":
            if phone_parsed:
                name = name_parsed or state.get("customer_name", "")
                if not name:
                    profile = get_user_profile(psid)
                    name = profile.get("name", "Khách hàng")
                set_state(psid, customer_name=name, phone=phone_parsed)
                if address_parsed:
                    set_state(psid, step="confirming", address=address_parsed)
                    send_confirm(psid)
                else:
                    set_state(psid, step="waiting_address")
                    send_text(psid, f"Cảm ơn {name}! Cuối cùng cho mình địa chỉ giao hàng nhé 🏠")
                return
            elif name_parsed:
                set_state(psid, customer_name=name_parsed)
                # Check nếu đã có đủ phone + address từ trước → confirm luôn
                updated_state = get_state(psid) or {}
                if updated_state.get("phone") and updated_state.get("address"):
                    set_state(psid, step="confirming")
                    send_confirm(psid)
                elif updated_state.get("phone"):
                    set_state(psid, step="waiting_address")
                    send_text(psid, f"Cảm ơn {name_parsed}! Bạn cho mình địa chỉ giao hàng nhé 🏠")
                else:
                    set_state(psid, step="waiting_phone")
                    send_text(psid, f"Cảm ơn {name_parsed}! Bạn cho mình số điện thoại nhận hàng nhé 📱")
                return
            elif address_parsed:
                # Khách gửi địa chỉ trước → lưu, hỏi tên
                set_state(psid, address=address_parsed)
                send_text(psid, "Mình nhận địa chỉ rồi! Bạn cho mình họ tên người nhận nhé 😊")
                return

        elif step == "waiting_phone":
            phone = phone_parsed or extract_phone(text)
            if phone:
                set_state(psid, phone=phone)
                if address_parsed:
                    set_state(psid, step="confirming", address=address_parsed)
                    send_confirm(psid)
                else:
                    if name_parsed:
                        set_state(psid, customer_name=name_parsed)
                    set_state(psid, step="waiting_address")
                    send_text(psid, "Tốt lắm! Cuối cùng cho mình địa chỉ giao hàng nhé 🏠")
                return
            else:
                # has_order_info=True nhưng không có SĐT → có thể là tên hoặc địa chỉ
                if name_parsed:
                    set_state(psid, customer_name=name_parsed)
                send_text(psid, "Bạn cho mình số điện thoại nhận hàng nhé (VD: 0912345678) 📱")
                return

        elif step == "waiting_address":
            text_stripped = text.strip()
            # Nếu là tên → cập nhật tên, hỏi lại địa chỉ
            if is_vietnamese_name(text_stripped) and not address_parsed:
                set_state(psid, customer_name=text_stripped)
                send_text(psid, f"Cảm ơn {text_stripped}! Giờ cho mình địa chỉ giao hàng nhé (số nhà, đường, quận/huyện, tỉnh/TP) 🏠")
                return

            address = address_parsed or text_stripped
            if len(address) < 10:
                send_text(psid, "Địa chỉ hơi ngắn. Bạn ghi đầy đủ số nhà, đường, quận/huyện, tỉnh/TP giúp mình nhé!")
                return
            if phone_parsed and not state.get("phone"):
                set_state(psid, phone=phone_parsed)
            if name_parsed and not state.get("customer_name"):
                set_state(psid, customer_name=name_parsed)
            set_state(psid, step="confirming", address=address)
            send_confirm(psid)
            return

    # Bước: xác nhận đơn
    if step == "confirming":
        text_upper = text.upper().strip()
        if any(w in text_upper for w in ["CONFIRM", "XÁC NHẬN", "OK", "ĐỒNG Ý", "CÓ", "YES", "✅", "ĐƯỢC", "ĐẶT", "CHỐT", "LẤY", "GỬI", "SHIP", "LUÔN"]):
            submit_order(psid)
            return
        elif any(w in text_upper for w in ["EDIT", "SỬA", "KHÔNG", "❌", "HỦY", "LẠI"]):
            set_state(psid, step="waiting_name")
            send_text(psid, "OK, mình nhập lại nhé. Bạn cho mình họ tên người nhận:")
            return

    # ======= PHÁT HIỆN Ý ĐỊNH MUA =======
    buy_signals = ["mua", "đặt", "order", "lấy", "mua sách", "đặt hàng", "lấy 1 cuốn",
                   "mua 1 cuốn", "cho mình 1 cuốn", "muốn mua", "đặt 1", "mua ngay",
                   "chốt", "lấy sách", "mua luôn", "gửi cho", "ship cho", "giao cho",
                   "gửi mk", "gửi mình", "1 cuốn", "1 quyển", "cho 1"]
    text_lower = text.lower()

    # ======= AUTO-COLLECT ORDER INFO ACROSS MESSAGES =======
    # Chỉ chạy khi step="new" (chưa vào flow đặt hàng)
    # Nếu đã trong flow (waiting_name/phone/address) → để order flow xử lý
    name_p, phone_p, addr_p = try_parse_all_info(text)
    has_any_info = bool(name_p or phone_p or addr_p)

    if has_any_info and step == "new":
        # Gom info vào state, không ghi đè nếu đã có
        update = {}
        if phone_p and not state.get("phone"):
            update["phone"] = phone_p
        if addr_p and not state.get("address"):
            update["address"] = addr_p
        if name_p and not state.get("customer_name"):
            update["customer_name"] = name_p

        if update:
            set_state(psid, **update)
            state = get_state(psid) or {}

        # Đủ 3 trường (hoặc đủ 2: phone + address, dùng FB name làm fallback) → submit luôn
        has_phone = bool(state.get("phone"))
        has_addr = bool(state.get("address"))
        has_name = bool(state.get("customer_name"))

        if has_phone and has_addr:
            # Nếu chưa có tên → dùng FB profile
            if not has_name:
                profile = get_user_profile(psid)
                fb_name = profile.get("name", "Khách hàng")
                set_state(psid, customer_name=fb_name)

            # Set product nếu chưa có
            if not state.get("product"):
                set_state(psid, product=detect_product(text_lower))

            set_state(psid, step="confirming")
            send_confirm(psid)
            return

        # Có info nhưng chưa đủ → hỏi thêm field còn thiếu
        if has_phone and not has_addr:
            send_text(psid, "Mình đã ghi nhận SĐT rồi! Bạn cho mình địa chỉ giao hàng nhé 🏠")
            set_state(psid, step="waiting_address")
            return
        if has_addr and not has_phone:
            send_text(psid, "Mình đã ghi nhận địa chỉ rồi! Bạn cho mình SĐT nhận hàng nhé 📱")
            set_state(psid, step="waiting_phone")
            return
        if has_name and not has_phone and not has_addr:
            send_text(psid, f"Cảm ơn {state.get('customer_name')}! Bạn cho mình SĐT và địa chỉ nhận hàng nhé 📱🏠")
            set_state(psid, step="waiting_phone")
            return

    if any(signal in text_lower for signal in buy_signals):
        product_key = detect_product(text_lower)
        profile = get_user_profile(psid)
        fb_name = profile.get("name", "")

        # Thử parse info từ tin nhắn mua luôn
        name_p, phone_p, addr_p = try_parse_all_info(text)

        set_state(psid, step="waiting_name", product=product_key)
        product = PRODUCTS[product_key]

        if name_p and phone_p and addr_p:
            # Khách gửi đủ info luôn
            set_state(psid, step="confirming", customer_name=name_p, phone=phone_p, address=addr_p)
            send_confirm(psid)
        elif phone_p:
            name = name_p or fb_name or ""
            set_state(psid, customer_name=name, phone=phone_p)
            if addr_p:
                set_state(psid, step="confirming", address=addr_p)
                send_confirm(psid)
            else:
                set_state(psid, step="waiting_address")
                send_text(psid, f"OK {name}! Cho mình địa chỉ giao hàng nhé 🏠")
        else:
            send_text(
                psid,
                f"Tuyệt vời! 🎉 Đặt [{product['name']}] - {product['price']:,}đ\n"
                f"🎁 Tặng kèm: Khóa học AI + Cộng đồng hỗ trợ trọn đời!\n\n"
                f"Bạn cho mình Họ tên, SĐT, địa chỉ nhận hàng nhé (FREESHIP COD toàn quốc, nhận hàng mới thanh toán 349K)!"
            )
        return

    # ======= SAFETY NET: khách xác nhận nhưng step bị lệch =======
    confirm_words = ["OK", "XÁC NHẬN", "ĐỒNG Ý", "CÓ", "YES", "ĐƯỢC", "CHỐT", "CONFIRM",
                     "RỒI", "ĐÚNG", "ĐẶT", "LẤY", "GỬI", "LUÔN", "ĐI", "NHÉ", "MUA"]
    confirm_phrases = ["ở trên rồi", "trên rồi", "gửi rồi", "cho rồi", "đã gửi", "info ở trên",
                       "thông tin ở trên", "giao hàng", "giao hag", "dc giao", "được giao",
                       "ship cho", "gửi cho", "đặt luôn", "lên đơn", "mua luôn", "chốt đơn"]
    text_upper = text.upper().strip()
    has_order_info = state.get("phone") and state.get("address")
    if has_order_info and (any(w in text_upper for w in confirm_words) or any(p in text_lower for p in confirm_phrases)):
        # Có đủ info đơn hàng trong state + khách confirm → submit luôn
        set_state(psid, step="confirming")
        submit_order(psid)
        return

    # ======= AUTO-ORDER: nếu có đủ phone+address (từ state hoặc tin nhắn) → tạo đơn luôn =======
    _cur_name, _cur_phone, _cur_addr = try_parse_all_info(text)
    _state_phone = state.get("phone") or _cur_phone
    _state_addr = state.get("address") or _cur_addr
    _state_name = state.get("customer_name") or _cur_name

    if _state_phone and _state_addr:
        # Đã có đủ SĐT + địa chỉ → tạo đơn tự động
        if not _state_name:
            profile = get_user_profile(psid)
            _state_name = profile.get("name", "Khách hàng")
        # Lưu state + submit
        product_key = state.get("product", detect_product(text_lower))
        set_state(psid, step="confirming", customer_name=_state_name, phone=_state_phone,
                  address=_state_addr, product=product_key)
        submit_order(psid)
        return

    # Nếu chỉ có phone chưa có address, hoặc ngược lại → lưu vào state và hỏi tiếp
    if _cur_phone and not state.get("phone"):
        set_state(psid, phone=_cur_phone)
        if _cur_name:
            set_state(psid, customer_name=_cur_name)
    if _cur_addr and not state.get("address"):
        set_state(psid, address=_cur_addr)
        if _cur_name:
            set_state(psid, customer_name=_cur_name)

    # ======= TƯ VẤN AI =======
    fallback = "Cảm ơn bạn đã nhắn tin! Sách AI AFFILIATE 2026 là cuốn sách hướng dẫn kiếm tiền online bằng affiliate + AI — không cần vốn, không lộ mặt. Giá 349K, có lộ trình 30 ngày. Bạn muốn tìm hiểu thêm hay đặt hàng luôn? 😊"
    try:
        # Check cache trước
        cached = get_cached_response(text)
        if cached:
            send_text(psid, cached)
            log_message(psid, "out", cached, msg_type="cached")
            return

        chat_history = get_chat_history(psid)
        ai_response = call_claude_ai(get_consult_prompt(), text, chat_history)
        if ai_response:
            ai_response = fix_urls(ai_response)
            # CHẶN AI ẢO GIÁC: nếu AI bịa xác nhận đơn hàng → thay bằng hướng dẫn mua
            _fake_order_patterns = [
                'đã ghi nhận đơn', 'đã nhận đơn', 'đã lên đơn', 'đã tạo đơn',
                'đã xác nhận đơn', 'đã nhận đủ thông tin', 'đã ghi nhận thông tin',
                'chuyển cho bộ phận', 'chuyển thông tin', 'bộ phận vận chuyển',
                'đơn hàng của bạn đã', 'ship cod về', 'giao hàng cho bạn',
                'thanh toán cho shipper', 'nhận hàng rồi thanh toán',
            ]
            if any(p in ai_response.lower() for p in _fake_order_patterns):
                ai_response = "Cảm ơn bạn đã gửi thông tin! Để mình lên đơn chính xác, bạn nhắn \"Mua sách\" giúp mình nhé! 😊"
            # Thêm quick reply buttons nếu chưa vào flow mua
            if step == "new":
                send_quick_replies(psid, ai_response, [
                    {"title": "🛒 Mua ngay 349K", "payload": "MUA_SACH"},
                    {"title": "💬 Tư vấn thêm", "payload": "TU_VAN"},
                ])
                # Lên lịch follow-up 30 phút nếu khách im
                schedule_followup(psid, delay_seconds=1800)
            else:
                send_text(psid, ai_response)
            log_message(psid, "out", ai_response)
            return
    except Exception as e:
        print(f"❌ AI consultation error: {e}")

    # Fallback — luôn gửi khi AI fail hoặc exception
    try:
        send_text(psid, fallback)
        log_message(psid, "out", fallback, msg_type="fallback")
        log_error(psid, "claude_cli_failed", "Claude CLI returned None")
    except Exception as e:
        print(f"❌ Fallback send error: {e}")


def detect_product(text_lower):
    if "nâng cấp" in text_lower:
        return "nang_cap"
    elif "7 cỗ" in text_lower or "7 co" in text_lower or "cỗ máy" in text_lower:
        return "7_co_may"
    elif "kinh doanh" in text_lower or "1 mình" in text_lower or "một mình" in text_lower:
        return "kinh_doanh_1_minh"
    return "ai_affiliate"


def get_consult_prompt():
    return f"""Bạn là chuyên viên chăm sóc khách hàng của TEEDOO. Tên thương hiệu là TEEDOO — KHÔNG BAO GIỜ nói Lollibooks, Lollibook, hay bất kỳ tên nào khác. Bạn bán sách "AI AFFILIATE 2026". Giá DUY NHẤT: 349.000đ, FREESHIP COD toàn quốc.

KIẾN THỨC SẢN PHẨM (đọc kỹ để trả lời chính xác):
{TRAINING_DATA[:15000]}

CÁCH TRẢ LỜI — QUAN TRỌNG NHẤT:
1. LUÔN trả lời THẲNG vào câu hỏi khách. Khách hỏi gì → đáp ngay câu đó.
2. KHÔNG hỏi ngược "bạn muốn tư vấn gì?" khi khách đã hỏi rõ rồi.
3. KHÔNG lặp giới thiệu sách nếu đã nói ở tin trước.
4. KHÔNG nói "mình cần hỗ trợ gì thêm không?" — thay bằng thông tin hữu ích hoặc push mua.
5. Mỗi tin nhắn tối đa 2-3 câu, DƯỚI 300 ký tự. Ngắn gọn, đi thẳng vào vấn đề.

VÍ DỤ TRẢ LỜI ĐÚNG:
- Khách: "Sách dạy gì?" → "Sách dạy cách kiếm tiền bằng affiliate + AI: chọn sản phẩm, tạo nội dung bằng AI, chạy ads, tự động hóa thu nhập. Có lộ trình 30 ngày cầm tay chỉ việc luôn ạ!"
- Khách: "Có cần vốn không?" → "Không cần vốn ạ! Sách hướng dẫn mô hình affiliate — bạn giới thiệu sản phẩm người khác, họ mua thì bạn nhận hoa hồng. Chỉ cần điện thoại/máy tính là bắt đầu được."
- Khách: "Có video hướng dẫn không?" → "Có ạ! Mua sách được tặng kèm khoá học video chi tiết từng bước + vào nhóm Zalo hỗ trợ trực tiếp."
- Khách: "Giá bao nhiêu?" → "349.000đ freeship COD toàn quốc ạ! Nhận hàng rồi trả tiền, tặng kèm khoá học + cộng đồng hỗ trợ. Bạn nhắn 'Mua sách' để mình lên đơn nhé!"
- Khách: "dạ" / "ok" / "ừ" → Hiểu là đồng ý, tiến tới bước tiếp theo trong flow, KHÔNG hỏi lại.

CÂU HỎI THƯỜNG GẶP — TRẢ LỜI NGAY:
- "Có phí ship không?" → "FREESHIP toàn quốc, chỉ trả 349K khi nhận hàng ạ!"
- "Người mới được không?" → "Được luôn! Lộ trình 30 ngày, không cần kinh nghiệm."
- "Có bảo hành không?" → "Hoàn tiền 100% trong 30 ngày nếu không hài lòng ạ."
- "Link Zalo" → "Link nhóm Zalo hỗ trợ: https://zalo.me/g/vgfn0hhm2khozylfnvq8"
- "Cần mua thêm AI không?" → "Không cần! Sách dùng các công cụ AI miễn phí (ChatGPT, Gemini...). Bạn không mất thêm chi phí nào."
- "Muốn đặt hàng" → "Bạn nhắn 'Mua sách' để mình lên đơn nhé! 349K freeship COD."

QUY TẮC CỨNG:
- Giá LUÔN là 349.000đ. KHÔNG BAO GIỜ nói giá khác (399K, 299K...).
- FREESHIP — KHÔNG có phí ship, phí vận chuyển hay bất kỳ phí nào khác.
- KHÔNG hứa thu nhập cụ thể, không hứa giàu nhanh.
- KHÔNG markdown, emoji vừa đủ (1-2 emoji/tin).
- KHÔNG nói "đã lên đơn/xác nhận đơn" — bạn KHÔNG có quyền tạo đơn. Hướng dẫn: "Nhắn 'Mua sách' để mình lên đơn nhé!"
- Nếu khách muốn sửa/hủy đơn → "Mình ghi nhận và chuyển cho nhân viên xử lý. Bạn chờ phản hồi nhé!"
- KHÔNG nói lòng vòng, KHÔNG hỏi ngược khi khách đã hỏi rõ."""


def _check_and_reply_shipping(psid, phone):
    """Tra cứu đơn hàng trên Pancake theo SĐT và gửi kết quả cho khách"""
    result = lookup_order_by_phone(phone)
    if not result["success"]:
        send_text(psid, f"Xin lỗi, mình chưa tra cứu được. Bạn thử lại sau hoặc liên hệ hotline nhé!")
        return

    orders = result.get("orders", [])
    if not orders:
        send_text(psid, f"Mình không tìm thấy đơn hàng nào với SĐT {phone}.\nBạn kiểm tra lại SĐT đặt hàng giúp mình nhé!")
        return

    # Lấy đơn mới nhất
    order = orders[0]
    status = order["status"]
    tracking = order.get("tracking_number")
    carrier = order.get("carrier")
    name = order.get("name", "")
    address = order.get("address", "")

    tracking_link = order.get("tracking_link")

    msg = f"📦 Thông tin đơn hàng của {name}:\n\n"
    msg += f"📱 SĐT: {phone}\n"
    msg += f"🏠 Địa chỉ: {address}\n"
    msg += f"📋 Trạng thái: {status}\n"

    if tracking:
        msg += f"\n🚚 Mã vận đơn: {tracking}\n"
        if carrier:
            msg += f"🏢 Đơn vị vận chuyển: {carrier}\n"
        if tracking_link:
            msg += f"\n🔗 Tra cứu vận đơn: {tracking_link}"
        else:
            msg += "\nBạn có thể tra cứu mã vận đơn trên web của đơn vị vận chuyển để xem chi tiết nhé!"
    elif tracking_link:
        msg += f"\n🔗 Tra cứu đơn hàng tại đây: {tracking_link}"
    else:
        sc = order.get("status_code", 0)
        if sc == 0:
            msg += "\n⏳ Đơn vừa tạo, đang chờ xử lý nhé!"
        elif sc == 1:
            msg += "\n✅ Đơn đã được xác nhận, sẽ đóng gói và gửi sớm!"
        elif sc == 2:
            msg += "\n🚚 Đơn đã gửi hàng, đang trên đường đến bạn!"
        elif sc == 3:
            msg += "\n🎉 Đơn đã giao thành công rồi nha!"
        elif sc in (4, 5, 16, 20):
            msg += "\n↩️ Đơn đang trong trạng thái hoàn trả."
        elif sc == 6:
            msg += "\n❌ Đơn đã bị hủy."
        else:
            msg += "\n📝 Mình sẽ kiểm tra và cập nhật cho bạn sớm!"

    send_text(psid, msg)


def send_confirm(psid):
    state = get_state(psid)
    name = state.get("customer_name", "")
    phone = state.get("phone", "")
    address = state.get("address", "")
    product_key = state.get("product", "ai_affiliate")
    product = PRODUCTS.get(product_key, PRODUCTS["ai_affiliate"])

    # Nếu chưa có tên → lấy từ FB Conversations API, fallback hỏi
    if not name or name in ("Khách hàng", "bạn", ""):
        profile = get_user_profile(psid)
        fb_name = profile.get("name", "")
        if fb_name:
            name = fb_name
            set_state(psid, customer_name=name)
        else:
            set_state(psid, step="waiting_name")
            send_text(psid, "Bạn cho mình họ tên người nhận hàng nhé! 😊")
            return

    # Đủ info → submit luôn, không cần xác nhận
    set_state(psid, step="confirming")
    submit_order(psid)


def submit_order(psid):
    state = get_state(psid)
    name = state.get("customer_name", "")
    phone = state.get("phone", "")
    address = state.get("address", "")
    product_key = state.get("product", "ai_affiliate")

    result = create_order(name, phone, address, product_key)

    if result["success"]:
        product = PRODUCTS.get(product_key, PRODUCTS["ai_affiliate"])
        send_text(
            psid,
            f"🎉 Đặt hàng thành công!\n\n"
            f"Đơn hàng {product['name']} sẽ được giao đến bạn trong 2-5 ngày.\n"
            f"Ship COD — bạn thanh toán khi nhận hàng nhé!\n\n"
            f"👉 Tham gia nhóm Zalo để nhận hỗ trợ:\nhttps://zalo.me/g/vgfn0hhm2khozylfnvq8\n\n"
            f"Cảm ơn bạn đã tin tưởng Teedoo! Nếu cần hỗ trợ gì thêm cứ nhắn mình 🙏",
        )
        notify_telegram(
            f"🛒 ĐƠN MỚI TỪ MESSENGER BOT!\n"
            f"👤 {name}\n📱 {phone}\n🏠 {address}\n"
            f"📦 {product['name']} - {product['price']:,}đ"
        )
        log_order(psid, name, phone, address, product['name'], True)
        # Gửi sự kiện Purchase lên Facebook
        order_id = result.get("order", {}).get("data", {}).get("system_id", "")
        send_purchase_event(psid, phone, name, product['name'], product['price'], order_id)
        # Đánh dấu đã mua → follow-up sẽ không nhắc mua lại
        clear_state(psid)
        set_state(psid, purchased=True)
    else:
        send_text(psid, "Có lỗi khi tạo đơn, mình sẽ xử lý thủ công nhé. Bạn yên tâm!")
        log_order(psid, name, phone, address, product_key, False, result.get('error'))
        notify_telegram(
            f"❌ LỖI TẠO ĐƠN PANCAKE!\n"
            f"👤 {name} | 📱 {phone}\n"
            f"Error: {result.get('error', 'Unknown')}"
        )


def handle_postback(psid, payload):
    if payload == "CONFIRM_ORDER":
        handle_message(psid, "CONFIRM_ORDER")
    elif payload == "EDIT_ORDER":
        handle_message(psid, "EDIT_ORDER")
    elif payload == "MUA_SACH":
        handle_message(psid, "Mua sách")
    elif payload == "TU_VAN":
        handle_message(psid, "Tư vấn thêm về sách")
    elif payload == "GET_STARTED":
        profile = get_user_profile(psid)
        name = profile.get("first_name", "bạn")
        send_text(
            psid,
            f"Chào {name}! Mình là trợ lý Teedoo 🙌\n\n"
            f"Bạn đang tìm hiểu về sách AI AFFILIATE 2026 — cuốn sách hướng dẫn kiếm tiền online bằng AI, không cần vốn, không cần lộ mặt.\n\n"
            f"Bạn muốn mình giới thiệu thêm hay đặt hàng luôn?"
        )
