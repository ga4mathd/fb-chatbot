"""Pancake POS API — tạo đơn hàng + trigger n8n Zalo CSKH"""
import requests
from config import PANCAKE_BASE_URL, PANCAKE_API_KEY, PANCAKE_ORDER_SOURCES, PANCAKE_MARKETER_ID, PRODUCTS

N8N_WEBHOOK_URL = "https://asia-708091.phoaify.com/webhook/pancake-order"


def create_order(full_name, phone, address, product_key="ai_affiliate", quantity=1, note=""):
    """Tạo đơn hàng trên Pancake POS + trigger n8n webhook cho Zalo CSKH"""
    product = PRODUCTS.get(product_key)
    if not product:
        return {"success": False, "error": f"Sản phẩm '{product_key}' không tồn tại"}

    payload = {
        "bill_full_name": full_name,
        "bill_phone_number": phone,
        "customer": {
            "name": full_name,
            "phone_number": phone,
        },
        "shipping_address": {
            "full_name": full_name,
            "phone_number": phone,
            "full_address": address,
            "address": address,
        },
        "items": [
            {
                "variation_id": product["variation_id"],
                "quantity": quantity,
                "price": product["price"],
            }
        ],
        "page_id": PANCAKE_ORDER_SOURCES,
        "assigning_seller_id": PANCAKE_MARKETER_ID,
        "note": note,
    }

    url = f"{PANCAKE_BASE_URL}/orders?api_key={PANCAKE_API_KEY}"
    resp = requests.post(url, json=payload, timeout=15)

    if resp.status_code in (200, 201):
        data = resp.json()
        order = data.get("data", data)

        # Trigger n8n webhook cho Zalo CSKH drip campaign
        _trigger_n8n_zalo(order, full_name, phone)

        return {"success": True, "order": data}
    else:
        return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:200]}"}


STATUS_MAP = {
    0: "Mới",
    1: "Đã xác nhận",
    2: "Đã gửi hàng",
    3: "Đã giao thành công",
    4: "Đang hoàn",
    5: "Đã hoàn",
    6: "Đã hủy",
    8: "Chờ in",
    9: "Đã in",
    11: "Chờ hàng",
    13: "Đang đóng gói",
    15: "Chờ lấy hàng",
    16: "Hoàn 1 phần",
    20: "Đã hoàn",
}


def lookup_order_by_phone(phone):
    """Tra cứu đơn hàng theo SĐT khách trên Pancake"""
    url = f"{PANCAKE_BASE_URL}/orders?api_key={PANCAKE_API_KEY}&search={phone}&limit=5"
    try:
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            return {"success": False, "error": f"HTTP {resp.status_code}"}

        orders = resp.json().get("data", [])
        if not orders:
            return {"success": True, "orders": [], "message": "Không tìm thấy đơn hàng nào"}

        results = []
        for o in orders:
            shipping = o.get("shipping_label") or {}
            status_code = o.get("status", 0)
            # tracking_number có thể nằm ở shipping_label hoặc ở root
            tracking = (
                shipping.get("tracking_number")
                or o.get("tracking_number")
                or None
            )
            carrier = (
                shipping.get("partner_name")
                or o.get("shipping_company")
                or None
            )
            tracking_link = o.get("tracking_link")
            results.append({
                "id": o.get("system_id", o.get("id", "")),
                "name": o.get("bill_full_name", ""),
                "phone": o.get("bill_phone_number", ""),
                "status": STATUS_MAP.get(status_code, f"Trạng thái {status_code}"),
                "status_code": status_code,
                "tracking_number": tracking,
                "carrier": carrier,
                "tracking_link": tracking_link,
                "address": (o.get("shipping_address") or {}).get("full_address", ""),
                "items": [item.get("name", "") for item in o.get("items", [])],
                "total": o.get("total_price", 0),
            })
        return {"success": True, "orders": results}
    except Exception as e:
        return {"success": False, "error": str(e)}


def _trigger_n8n_zalo(order, full_name, phone):
    """Gọi n8n webhook để trigger luồng Zalo CSKH 30 ngày"""
    try:
        # Gửi data giống format Pancake webhook gốc (cần có id cho HTTP Request node)
        webhook_payload = {
            "id": order.get("system_id", order.get("id", "")),
            "status": 0,
            "status_name": "new",
            "event_type": "create",
            "customer": {
                "name": full_name,
                "phone_numbers": [phone],
            },
        }
        requests.post(N8N_WEBHOOK_URL, json=webhook_payload, timeout=10)
        print(f"✅ Triggered n8n Zalo CSKH for {phone}")
    except Exception as e:
        print(f"⚠️ Failed to trigger n8n webhook: {e}")
