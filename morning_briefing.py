#!/usr/bin/env python3
"""
每日早报机器人 v2 - Claude AI 主编版
数据源：Reuters / TechCrunch / The Verge / Ars Technica / VentureBeat + Google News AI专项
编辑逻辑：Claude Haiku 担任AI主编，执行去重、分级、翻译、摘要
"""

import os, json, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

TELEGRAM_TOKEN   = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# ── 信源配置（Tier 1 = 最权威） ──────────────────────────────────────────
SOURCES = [
    # T1
    {"name": "Reuters Technology", "url": "https://feeds.reuters.com/reuters/technologyNews", "tier": 1},
    # T2
    {"name": "TechCrunch",  "url": "https://techcrunch.com/feed/",                           "tier": 2},
    {"name": "The Verge",   "url": "https://www.theverge.com/rss/index.xml",                 "tier": 2},
    {"name": "Ars Technica","url": "https://feeds.arstechnica.com/arstechnica/technology-lab","tier": 2},
    {"name": "VentureBeat", "url": "https://venturebeat.com/feed/",                          "tier": 2},
    {"name": "Wired",       "url": "https://www.wired.com/feed/rss",                         "tier": 2},
]

# Google News 补充AI专项（命中概率更高）
AI_QUERIES = [
    "OpenAI OR Anthropic OR Google DeepMind AI",
    "artificial intelligence regulation policy",
    "人工智能 大模型 发布",
]

EDITOR_SYSTEM_PROMPT = """你是一位资深的科技新闻编辑，擅长从海量信息中识别"一手信源"并评估"传播热度"。

# 信源分级
- T1（一级）: Reuters, Bloomberg, The Information, 晚点LatePost → 权重最高，直接推送
- T2（二级）: TechCrunch, The Verge, Ars Technica, VentureBeat, Wired, 36氪, 界面新闻 → 多源交叉后推送
- T3（三级）: 其他 → 仅作热度参考

# 处理规则
1. **去重**：同一事件只保留信源等级最高（或发布最早）的一条
2. **真实性过滤**：剔除标题党、软文、无事实依据的猜测
3. **价值判断**：优先选择 → 重大技术突破(AI SOTA)、大厂重磅并购、监管政策变动、现象级产品发布
4. **分级**：
   - 【紧急】Breaking：影响整个行业的重大新闻，需立即推送
   - 【精选】Daily Focus：有深度、值得阅读，放入晚报
   - 【忽略】Discard：重复信息、低质量、内容模糊

# 输出要求（严格JSON，不要输出任何其他内容）
{
  "breaking": [
    {"title": "中文标题（原创翻译，专业准确）", "summary": "一句话摘要不超过35字", "source": "来源名"}
  ],
  "daily_focus": [
    {"title": "中文标题", "summary": "一句话摘要不超过35字", "source": "来源名"}
  ]
}

约束：
- breaking 最多 2 条，daily_focus 最多 4 条
- 所有标题、摘要必须翻译为流畅中文，保留专业术语
- 如果没有足够质量的 breaking 新闻，breaking 可以为空列表
- 只输出 JSON，不要有任何解释或前言"""


# ── 抓取函数 ────────────────────────────────────────────────────────────

def fetch_rss(source, max_items=10):
    items = []
    try:
        req = urllib.request.Request(
            source["url"],
            headers={"User-Agent": "Mozilla/5.0 (compatible; NewsBot/2.0)"}
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read()
        root = ET.fromstring(raw)
        NS = "{http://www.w3.org/2005/Atom}"
        entries = root.findall(".//item") or root.findall(f".//{NS}entry")
        for entry in entries[:max_items]:
            title_el = entry.find("title") or entry.find(f"{NS}title")
            link_el  = entry.find("link")  or entry.find(f"{NS}link")
            desc_el  = (entry.find("description") or entry.find(f"{NS}summary")
                        or entry.find(f"{NS}content"))
            title = (title_el.text or "").strip() if title_el is not None else ""
            link  = ""
            if link_el is not None:
                link = link_el.get("href", link_el.text or "").strip()
            desc = ""
            if desc_el is not None:
                raw_desc = desc_el.text or ""
                # 去除 HTML 标签（简单版）
                import re
                desc = re.sub(r"<[^>]+>", "", raw_desc).strip()[:300]
            if title:
                items.append({
                    "title": title, "link": link, "desc": desc,
                    "source": source["name"], "tier": source["tier"],
                })
    except Exception as e:
        print(f"  [WARN] {source['name']} 抓取失败: {e}")
    return items


def fetch_google_news(query, max_items=6):
    items = []
    try:
        encoded = urllib.parse.quote(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            root = ET.fromstring(resp.read())
        TIER1 = ["reuters", "bloomberg", "the information", "latpost", "晚点"]
        TIER2 = ["techcrunch", "the verge", "ars technica", "venturebeat",
                 "wired", "36kr", "36氪", "界面", "mit technology"]
        for item in root.findall(".//item")[:max_items]:
            title = (item.findtext("title") or "").strip()
            source_el = item.find("source")
            src = (source_el.text or "Google News").strip() if source_el is not None else "Google News"
            tier = 3
            src_lower = src.lower()
            if any(k in src_lower for k in TIER1):
                tier = 1
            elif any(k in src_lower for k in TIER2):
                tier = 2
            if title:
                items.append({"title": title, "link": "", "desc": "",
                              "source": src, "tier": tier})
    except Exception as e:
        print(f"  [WARN] Google News 抓取失败: {e}")
    return items

# ── Claude AI 主编 ───────────────────────────────────────────────────────

def call_claude_editor(news_list):
    """调用 Claude Haiku 作为 AI 主编进行筛选"""
    if not ANTHROPIC_API_KEY:
        return None

    # 构建输入（最多传 50 条，避免 token 超限）
    candidates = news_list[:50]
    news_text = "\n".join([
        f"[{i+1}] 标题: {n['title']}\n    来源: {n['source']} (T{n['tier']})\n    摘要: {n['desc'][:120] or '无'}"
        for i, n in enumerate(candidates)
    ])

    payload = json.dumps({
        "model": "claude-haiku-4-5-20251001",
        "max_tokens": 1200,
        "system": EDITOR_SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": f"请处理以下 {len(candidates)} 条新闻：\n\n{news_text}"}]
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-api-key": ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            result = json.loads(resp.read())
        raw = result["content"][0]["text"].strip()
        start, end = raw.find("{"), raw.rfind("}") + 1
        return json.loads(raw[start:end])
    except Exception as e:
        print(f"  [WARN] Claude API 失败: {e}")
        return None


def fallback_filter(news_list):
    """降级：基于关键词评分（无 Claude API 时使用）"""
    HIGH_KW = [
        "gpt", "claude", "gemini", "openai", "anthropic", "deepmind", "llm",
        "acqui", "merger", "billion", "regulation", "ban", "lawsuit",
        "sota", "breakthrough", "open source", "launch", "release",
        "大模型", "并购", "监管", "禁令", "发布", "开源", "突破", "收购"
    ]
    seen, result = set(), {"breaking": [], "daily_focus": []}
    for n in sorted(news_list, key=lambda x: x["tier"]):
        key = n["title"].lower()[:35]
        if key in seen:
            continue
        seen.add(key)
        score = (3 - n["tier"]) * 3
        for kw in HIGH_KW:
            if kw in n["title"].lower():
                score += 2
        item = {"title": n["title"][:65], "summary": n["desc"][:60] or "详见原文", "source": n["source"]}
        if score >= 7 and len(result["breaking"]) < 2:
            result["breaking"].append(item)
        elif len(result["daily_focus"]) < 4:
            result["daily_focus"].append(item)
    return result

# ── 加密行情 ─────────────────────────────────────────────────────────────

def fetch_crypto():
    try:
        req = urllib.request.Request(
            "https://api.coingecko.com/api/v3/simple/price"
            "?ids=bitcoin,ethereum&vs_currencies=usd&include_24hr_change=true",
            headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            d = json.loads(resp.read())
        btc, eth = d.get("bitcoin", {}), d.get("ethereum", {})
        return {
            "btc_price": btc.get("usd", 0), "btc_change": btc.get("usd_24h_change", 0),
            "eth_price": eth.get("usd", 0), "eth_change": eth.get("usd_24h_change", 0),
        }
    except Exception as e:
        print(f"  [WARN] 加密行情失败: {e}")
        return None


def fetch_fng():
    try:
        req = urllib.request.Request("https://api.alternative.me/fng/?limit=1",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            d = json.loads(resp.read())
        e = d["data"][0]
        return f"{e['value']} · {e['value_classification']}"
    except:
        return "N/A"


def fc(pct):
    return f"{'+'if pct>=0 else ''}{pct:.2f}% {'📈'if pct>=0 else '📉'}"

def fp(p):
    return f"{p:,.0f}" if p >= 1000 else f"{p:,.2f}"


# ── 组装消息 ─────────────────────────────────────────────────────────────

def build_message(editorial, crypto, fng):
    tz_cn = timezone(timedelta(hours=8))
    now   = datetime.now(tz_cn)
    date_str = now.strftime("%m月%d日")
    time_str = now.strftime("%H:%M")

    breaking    = editorial.get("breaking", [])
    daily_focus = editorial.get("daily_focus", [])
    mode = "有Claude AI主编" if ANTHROPIC_API_KEY else "降级模式（无AI主编）"

    msg = f"🌅 *每日早报* · {date_str}\n\n"

    if breaking:
        msg += "━━━━━━━━━━━━━━━\n🚨 *紧急 · Breaking*\n━━━━━━━━━━━━━━━\n\n"
        for item in breaking:
            msg += f"🔴 *{item['title']}*\n{item['summary']}\n📰 来源：{item['source']}\n\n"

    if daily_focus:
        msg += "━━━━━━━━━━━━━━━\n🤖 *精选 · AI 科技*\n━━━━━━━━━━━━━━━\n\n"
        emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]
        for i, item in enumerate(daily_focus[:4]):
            emoji = emojis[i] if i < len(emojis) else "▪️"
            msg += f"{emoji} {item['title']}\n{item['summary']}\n📰 来源：{item['source']}\n\n"

    msg += "━━━━━━━━━━━━━━━\n💰 *加密货币行情*\n━━━━━━━━━━━━━━━\n\n"
    if crypto:
        msg += f"₿ BTC　${fp(crypto['btc_price'])}　{fc(crypto['btc_change'])}\n"
        msg += f"Ξ ETH　${fp(crypto['eth_price'])}　{fc(crypto['eth_change'])}\n\n"
        msg += f"📊 恐惧贪婪指数：{fng}\n\n"
    else:
        msg += "⚠️ 行情数据获取失败\n\n"

    msg += f"━━━━━━━━━━━━━━━\n⏰ {time_str} · {mode}"
    return msg


def send_telegram(text):
    url     = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": text,
                          "parse_mode": "Markdown"}).encode("utf-8")
    req = urllib.request.Request(url, data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())


# ── 主流程 ───────────────────────────────────────────────────────────────

def main():
    print("=" * 50)
    print("📡 第一步：多源抓取新闻")
    all_news = []
    for source in SOURCES:
        items = fetch_rss(source, max_items=10)
        print(f"  ✓ {source['name']}: {len(items)} 条")
        all_news.extend(items)

    for query in AI_QUERIES:
        items = fetch_google_news(query, max_items=6)
        print(f"  ✓ Google News [{query[:30]}]: {len(items)} 条")
        all_news.extend(items)

    print(f"  → 共抓取 {len(all_news)} 条原始新闻")

    print("\n🤖 第二步：AI 主编审核")
    editorial = None
    if ANTHROPIC_API_KEY:
        editorial = call_claude_editor(all_news)
        if editorial:
            print(f"  ✓ Claude 审核完成 | Breaking: {len(editorial.get('breaking',[]))} | 精选: {len(editorial.get('daily_focus',[]))}")
    if not editorial:
        print("  → 使用关键词降级过滤")
        editorial = fallback_filter(all_news)

    print("\n💰 第三步：获取加密行情")
    crypto = fetch_crypto()
    fng    = fetch_fng()
    if crypto:
        print(f"  ✓ BTC ${fp(crypto['btc_price'])} | ETH ${fp(crypto['eth_price'])}")

    print("\n📨 第四步：发送 Telegram")
    message = build_message(editorial, crypto, fng)
    result  = send_telegram(message)
    if result.get("ok"):
        print("  ✅ 发送成功！")
    else:
        print(f"  ❌ 发送失败：{result}")
        exit(1)
    print("=" * 50)


if __name__ == "__main__":
    main()
