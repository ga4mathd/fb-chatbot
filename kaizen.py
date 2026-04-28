#!/usr/bin/env python3
"""
Daily Kaizen — chạy mỗi tối, review log bot, tổng hợp, tự sửa lỗi, build cache.
Gửi báo cáo ngắn gọn qua Telegram.
"""
import os
import sys
import json
import subprocess
from datetime import datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))
from logger import get_daily_stats, load_cache, save_cache
from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

CLAUDE_CLI = "/home/claude/.local/bin/claude"
LARK_WEBHOOK = "https://open.larksuite.com/open-apis/bot/v2/hook/982ca7ed-b22c-4af2-a570-5f6713c03498"
KAIZEN_HISTORY = os.path.join(os.path.dirname(__file__), "kaizen_history.json")


def send_telegram(text):
    import requests
    try:
        requests.post(LARK_WEBHOOK, json={"msg_type": "text", "content": {"text": f"[Teedoo Bot] {text}"}}, timeout=10)
    except:
        pass
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "disable_web_page_preview": True},
            timeout=10,
        )
    except:
        pass


def load_kaizen_history():
    try:
        with open(KAIZEN_HISTORY, "r") as f:
            return json.load(f)
    except:
        return {"recurring_issues": [], "auto_fixes": []}


def save_kaizen_history(history):
    with open(KAIZEN_HISTORY, "w") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def find_common_questions(questions):
    if len(questions) < 5:
        return []
    q_text = "\n".join(f"- {q}" for q in questions[:100])
    prompt = f"""Tin nhắn khách gửi bot bán sách AI AFFILIATE 2026:
{q_text}

Nhóm thành TOP 5 câu hỏi phổ biến. Trả lời JSON array:
[{{"question": "...", "answer": "câu trả lời thân thiện, 2-3 câu"}}]
Chỉ JSON, không giải thích."""

    try:
        result = subprocess.run(
            [CLAUDE_CLI, "--print"],
            input=prompt, capture_output=True, text=True, timeout=60,
            env={**os.environ, "PATH": "/home/claude/.local/bin:/usr/local/bin:/usr/bin:/bin"},
        )
        if result.returncode == 0 and result.stdout.strip():
            text = result.stdout.strip()
            start = text.find("[")
            end = text.rfind("]") + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])
    except Exception as e:
        print(f"Error finding common questions: {e}")
    return []


def analyze_and_auto_fix(today, convo_text, history):
    """Phân tích hội thoại + tự sửa lỗi. Chỉ báo Vanh nếu lỗi lặp lại."""
    prompt = f"""Phân tích hội thoại bot Teedoo (bán sách AI Affiliate 2026).

{convo_text}

Trả lời JSON:
{{
  "issues": [
    {{"id": "mô tả ngắn lỗi", "severity": "high/medium/low", "fix_type": "cache/training/code", "fix_cache_key": "keyword khách hỏi", "fix_cache_value": "câu trả lời đúng"}}
  ],
  "good_points": ["điểm tốt 1", "điểm tốt 2"],
  "summary": "1 dòng tóm tắt tình hình hôm nay"
}}

Chỉ JSON. fix_cache_key + fix_cache_value chỉ cần khi fix_type=cache."""

    try:
        result = subprocess.run(
            [CLAUDE_CLI, "--print"],
            input=prompt, capture_output=True, text=True, timeout=90,
            env={**os.environ, "PATH": "/home/claude/.local/bin:/usr/local/bin:/usr/bin:/bin"},
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None, []

        text = result.stdout.strip()
        start = text.find("{")
        end = text.rfind("}") + 1
        if start < 0 or end <= start:
            return None, []

        analysis = json.loads(text[start:end])
        issues = analysis.get("issues", [])
        auto_fixed = []
        recurring = []

        # Auto-fix cache issues
        cache = load_cache()
        for issue in issues:
            fix_type = issue.get("fix_type", "")
            issue_id = issue.get("id", "")

            if fix_type == "cache" and issue.get("fix_cache_key") and issue.get("fix_cache_value"):
                key = issue["fix_cache_key"].lower().strip()
                cache[key] = issue["fix_cache_value"]
                auto_fixed.append(issue_id)
                history["auto_fixes"].append({
                    "date": today,
                    "issue": issue_id,
                    "fix": f"cache: {key}"
                })
            else:
                # Check if recurring (appeared before)
                past_issues = [h.get("issue", "") for h in history.get("recurring_issues", [])]
                if issue_id in past_issues:
                    recurring.append(issue)
                else:
                    # First time - auto-note, don't bother Vanh
                    history.setdefault("recurring_issues", []).append({
                        "date": today,
                        "issue": issue_id,
                        "severity": issue.get("severity", "medium")
                    })

        if auto_fixed:
            save_cache(cache)

        return analysis, recurring

    except Exception as e:
        print(f"Analysis error: {e}")
        return None, []


def run_kaizen():
    # Chạy 8h sáng VN → phân tích data của HÔM QUA (ngày VN)
    today = (datetime.now(VN_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"[{datetime.now()}] Running daily kaizen for {today}...")

    stats = get_daily_stats(today)
    if not stats:
        print("No logs today, skipping.")
        return

    history = load_kaizen_history()

    # === 1. THỐNG KÊ ===
    chot_rate = f"{stats['orders_success'] / stats['unique_users'] * 100:.1f}%" if stats['unique_users'] > 0 else "0%"
    report = f"""📊 TEEDOO BOT — {today}
👥 {stats['unique_users']} khách | 💬 {stats['total_messages_in']} tin nhắn
🛒 {stats['orders_success']} đơn | 📈 Chốt: {chot_rate}"""

    if stats['orders_failed'] > 0:
        report += f" | ❌ {stats['orders_failed']} đơn lỗi"
    if stats['voice_messages'] > 0:
        report += f"\n🎤 {stats['voice_messages']} voice"

    # === 2. LỖI HỆ THỐNG ===
    if stats['errors']:
        error_types = Counter(e.get('error_type', 'unknown') for e in stats['errors'])
        err_str = ", ".join(f"{t}:{c}" for t, c in error_types.most_common(3))
        report += f"\n⚠️ Lỗi: {err_str}"

    # === 3. CÂU HỎI PHỔ BIẾN + BUILD CACHE ===
    common = []
    if len(stats['questions']) >= 5:
        common = find_common_questions(stats['questions'])
        if common:
            cache = load_cache()
            new_cached = 0
            for item in common:
                q = item.get("question", "")
                a = item.get("answer", "")
                if q and a and q.lower().strip() not in cache:
                    cache[q.lower().strip()] = a
                    new_cached += 1
            if new_cached > 0:
                save_cache(cache)

            report += f"\n\n🔄 TOP {len(common)} CÂU HỎI PHỔ BIẾN:"
            for i, item in enumerate(common, 1):
                q = item.get("question", "")
                a = item.get("answer", "")
                report += f"\n{i}. {q}"
                report += f"\n   → {a[:100]}"
            if new_cached > 0:
                report += f"\n✅ +{new_cached} câu mới vào cache"

    # === 4. PHÂN TÍCH + TỰ SỬA ===
    analysis = None
    recurring = []
    if stats['total_messages_in'] >= 10:
        log_file = os.path.join(os.path.dirname(__file__), "logs", f"{today}.jsonl")
        convo_text = ""
        if os.path.exists(log_file):
            convos = {}
            with open(log_file, "r") as f:
                for line in f:
                    try:
                        e = json.loads(line.strip())
                        psid = e.get("psid", "")
                        if psid:
                            if psid not in convos:
                                convos[psid] = []
                            role = "Khách" if e.get("dir") == "in" else "Bot"
                            convos[psid].append(f"{role}: {e.get('text', '')[:200]}")
                    except:
                        continue
            sorted_c = sorted(convos.items(), key=lambda x: -len(x[1]))
            for psid, msgs in sorted_c[:15]:
                convo_text += f"\n--- Khách {psid[:8]} ({len(msgs)} tin) ---\n"
                convo_text += "\n".join(msgs[-8:]) + "\n"

        if convo_text:
            analysis, recurring = analyze_and_auto_fix(today, convo_text, history)

    if analysis:
        issues = analysis.get("issues", [])
        auto_fixes = [i for i in issues if i.get("fix_type") == "cache"]
        other_issues = [i for i in issues if i.get("fix_type") != "cache"]

        # Lỗi phát hiện + đã sửa
        if issues:
            report += f"\n\n⚡ LỖI PHÁT HIỆN ({len(issues)}):"
            for i, issue in enumerate(issues, 1):
                severity = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(issue.get("severity", ""), "⚪")
                fix_status = "✅ đã sửa cache" if issue.get("fix_type") == "cache" else "📝 ghi nhận"
                report += f"\n{i}. {severity} {issue.get('id', '')} → {fix_status}"

        # Summary
        summary = analysis.get("summary", "")
        if summary:
            report += f"\n\n💡 {summary}"

        # Lỗi lặp lại - cần Vanh xem
        if recurring:
            report += "\n\n🔴 LỖI LẶP LẠI (cần xem):"
            for r in recurring[:3]:
                report += f"\n  • {r.get('id', '')} [{r.get('severity', '')}]"

    save_kaizen_history(history)

    # === 5. GỬI BÁO CÁO ===
    print(report)
    send_telegram(report)
    print(f"[{datetime.now()}] Kaizen done.")


if __name__ == "__main__":
    run_kaizen()
