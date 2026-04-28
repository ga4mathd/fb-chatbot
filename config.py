import os
from dotenv import load_dotenv

load_dotenv()

PAGE_ID = os.getenv("PAGE_ID")
PAGE_ACCESS_TOKEN = os.getenv("PAGE_ACCESS_TOKEN")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")

PANCAKE_API_KEY = os.getenv("PANCAKE_API_KEY")
PANCAKE_SHOP_ID = os.getenv("PANCAKE_SHOP_ID")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", 8585))

# Pancake POS
PANCAKE_BASE_URL = f"https://pos.pages.fm/api/v1/shops/{PANCAKE_SHOP_ID}"
PANCAKE_ORDER_SOURCES = "251876041344205"  # Page Teedoo
PANCAKE_MARKETER_ID = "65ba2f23-0364-4027-a025-81c8c66c3c0b"

# Products
PRODUCTS = {
    "ai_affiliate": {
        "name": "AI Affiliate 2026",
        "variation_id": "7645ab9d-6620-449d-92a6-5f1342286d70",
        "price": 349000,
    },
    "nang_cap": {
        "name": "Nâng Cấp Bản Thân",
        "variation_id": "ecb1f077-1e9c-4787-b2f7-f9d6d3ba8b24",
        "price": 349000,
    },
    "7_co_may": {
        "name": "7 Cỗ Máy AI 2026",
        "variation_id": "56670e15-2e26-482e-b329-d8ccc1686fc4",
        "price": 349000,
    },
    "kinh_doanh_1_minh": {
        "name": "Kinh Doanh Một Mình Bằng AI",
        "variation_id": "b1c6b7fe-fed9-4734-b3b4-7321fedbdbf2",
        "price": 349000,
    },
}
