import os
from datetime import datetime, timedelta, timezone
import requests
from playwright.sync_api import sync_playwright

PRODUCT_URL = "https://www.zara.com/tr/tr/cift-tarafli-suni-kurk-ceket-p04341741.html?v1=609450316"
TARGET_COLOR_ID = "609450316"
TARGET_SIZE = "S"
CACHE_FILE = "last_hour.txt"

def notify(text):
    r = requests.post(
        f"https://api.telegram.org/bot{os.environ['TG_BOT_TOKEN']}/sendMessage",
        json={"chat_id": os.environ["TG_CHAT_ID"], "text": text},
        timeout=15,
    )
    r.raise_for_status()

def get_status(page):
    data = page.evaluate(
        "async (u) => { const r = await fetch(u); return r.ok ? await r.json() : null; }",
        f"{PRODUCT_URL}&ajax=true",
    )
    colors = ((data or {}).get("product") or {}).get("detail", {}).get("colors") or []
    color = next((c for c in colors if str(c.get("id")) == TARGET_COLOR_ID), None) or (colors[0] if colors else None)
    for s in (color or {}).get("sizes") or []:
        if (s.get("name") or "").strip().upper() == TARGET_SIZE:
            return (s.get("availability") or "").strip().lower()

    btn = page.locator("button[data-qa-action='add-to-cart']")
    if btn.count() > 0 and btn.first.is_visible():
        btn.first.click()
        page.wait_for_timeout(1500)

    labels = page.locator("[data-qa-qualifier='size-selector-sizes-size-label']")
    for i in range(labels.count()):
        if labels.nth(i).inner_text().strip().upper() != TARGET_SIZE:
            continue
        txt = labels.nth(i).locator("xpath=ancestor::li[1]").inner_text().lower()
        return "unavailable" if any(k in txt for k in ("coming soon", "benzer ürünler", "tükendi")) else "in_stock"
    return "not_found"

with sync_playwright() as p:
    browser = p.chromium.launch(
        channel="chrome",
        headless=False,
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
    )
    context = browser.new_context(locale="tr-TR", timezone_id="Europe/Istanbul")
    context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page = context.new_page()
    try:
        page.goto(PRODUCT_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(5000)
        status = get_status(page)
        now_tr = datetime.now(timezone(timedelta(hours=3)))
        saat = now_tr.strftime("%H:%M")
        hour_key = now_tr.strftime("%Y-%m-%d-%H")
        print(f"Title: {page.title()} | Beden {TARGET_SIZE}: {status}", flush=True)

        if status == "not_found":
            print("Bu tur engellendi, 5 dk sonra yeni IP ile denenecek.")
        elif status in {"in_stock", "low_on_stock"}:
            notify(f"🚨 ZARA S BEDEN AÇILDI ({status}):\n{PRODUCT_URL}")
        else:
            last_hour = open(CACHE_FILE).read().strip() if os.path.exists(CACHE_FILE) else ""
            if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" or last_hour != hour_key:
                notify(f"🕒 [{saat}] Zara S durum: {status}")
                open(CACHE_FILE, "w").write(hour_key)
    finally:
        browser.close()
