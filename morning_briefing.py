#!/usr/bin/env python3
"""
每日早报机器人 - 采集AI新闻 + 加密货币行情，发送到Telegram
数据源：Google News RSS（免费）+ CoinGecko API（免费）
"""

import os
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]


def fetch_ai_news(max_items=4):
    queries = ["artificial intelligence AI", "人工智能"]
    news_items = []
    for query in queries:
        if len(news_items) >= max_items:
            break
        encoded = urllib.parse.quote(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                root = ET.fromstring(resp.read())
            for item in root.findall(".//item"):
                title = item.findtext("title", "").strip()
                source_el = item.find("source")
                source = source_el.text.strip() if source_el is not None else "Google News"
                if title and not any(n["title"] == title for n in news_items):
                    news_items.append({"title": title[:60], "source": source})
                if len(news_items) >= max_items:
                    break
        except Exception as e:
            print(f"[WARN] error: {e}")
    return news_items[:max_items]


def fetch_crypto_prices():
    url = ("https://api.coingecko.com/api/v3/simple/price"
           "?ids=bitcoin,ethereum&vs_currencies=usd&include_24hr_change=true")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        btc = data.get("bitcoin", {})
        eth = data.get("ethereum", {})
        return {"btc_price": btc.get("usd", 0), "btc_change": btc.get("usd_24h_change", 0),
                "eth_price": eth.get("usd", 0), "eth_change": eth.get("usd_24h_change", 0)}
    except Exception as e:
        print(f"[WARN] error: {e}")
        return None


def fetch_fear_greed():
    try:
        req = urllib.request.Request("https://api.alternative.me/fng/?limit=1",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        entry = data["data"][0]
        return f"{entry['value']} ({entry['value_classification']})"
    except:
        return "数据获取失败"


def fmt_change(pct):
    return f"{'+'if pct>=0 else ''}{pct:.2f}% {'📈'if pct>=0 else '📉'}"

def fmt_price(p):
    return f"{p:,.0f}" if p >= 1000 else f"{p:,.2f}"


def build_message(news_items, crypto, fear_greed):
    tz_cn = timezone(timedelta(hours=8))
    now = datetime.now(tz_cn)
    date_str = now.strftime("%m月%d日")
    time_str = now.strftime("%H:%M")
    news_block = ""
    for i, item in enumerate(news_items):
        emoji = ["1️⃣","2️⃣","3️⃣","4️⃣","5️⃣"][i] if i < 5 else f"{i+1}."
        news_block += f"\n{emoji} {item['title']}\n来源：{item['source']}\n"
    if crypto:
        crypto_block = (f"BTC  ${fmt_price(crypto['btc_price'])}  {fmt_change(crypto['btc_change'])}\n"
                        f"ETH  ${fmt_price(crypto['eth_price'])}  {fmt_change(crypto['eth_change'])}\n\n"
                        f"市场情绪：恐惧贪婪指数 {fear_greed}")
    else:
        crypto_block = "行情数据获取失败"
    return (f"每日早报 {date_str}\n\nAI科技前沿\n{news_block}\n"
            f"加密货币行情\n{crypto_block}\n\n数据更新时间：{time_str}")


def send_telegram(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())


def main():
    print("Fetching AI news...")
    news = fetch_ai_news(max_items=4)
    print(f"Got {len(news)} news items")
    crypto = fetch_crypto_prices()
    fear_greed = fetch_fear_greed()
    message = build_message(news, crypto, fear_greed)
    result = send_telegram(message)
    if result.get("ok"):
        print("Sent successfully!")
    else:
        print(f"Failed: {result}")
        exit(1)


if __name__ == "__main__":
    main()
