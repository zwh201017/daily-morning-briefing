"""
Daily Morning Briefing · 每日科技简报
云端版本 - 通过 RSS + DeepSeek API 生成简报并推送 Telegram
"""

import os
import json
import requests
import feedparser
from openai import OpenAI
from datetime import datetime, timezone, timedelta

# ─────────────────────────────────────────
# RSS 信源配置（tier: 1=一级, 2=二级, 3=三级）
# ─────────────────────────────────────────
RSS_SOURCES = [
    # 一级信源
    {"url": "https://feeds.bloomberg.com/technology/news.rss",          "name": "Bloomberg",     "tier": 1},
    {"url": "https://feeds.reuters.com/reuters/technologyNews",          "name": "Reuters",       "tier": 1},
    # 二级信源
    {"url": "https://techcrunch.com/feed/",                              "name": "TechCrunch",    "tier": 2},
    {"url": "https://www.theverge.com/rss/index.xml",                   "name": "The Verge",     "tier": 2},
    {"url": "https://feeds.arstechnica.com/arstechnica/index",          "name": "Ars Technica",  "tier": 2},
    {"url": "https://36kr.com/feed",                                     "name": "36氪",          "tier": 2},
    # 三级信源
    {"url": "https://news.ycombinator.com/rss",                         "name": "Hacker News",   "tier": 3},
]

CST = timezone(timedelta(hours=8))


# ─────────────────────────────────────────
# Step 1: 抓取 RSS 新闻（过去 24 小时）
# ─────────────────────────────────────────
def fetch_news() -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    all_items = []

    for source in RSS_SOURCES:
        try:
            feed = feedparser.parse(source["url"], request_headers={"User-Agent": "Mozilla/5.0"})
            count = 0
            for entry in feed.entries[:15]:
                published_parsed = entry.get("published_parsed") or entry.get("updated_parsed")
                if published_parsed:
                    pub_dt = datetime(*published_parsed[:6], tzinfo=timezone.utc)
                    if pub_dt < cutoff:
                        continue

                summary = entry.get("summary", "") or entry.get("description", "")
                summary = summary[:600].replace("<p>", "").replace("</p>", " ").replace("<br>", " ")

                all_items.append({
                    "title":     entry.get("title", "").strip(),
                    "summary":   summary.strip(),
                    "source":    source["name"],
                    "tier":      source["tier"],
                    "link":      entry.get("link", ""),
                    "published": entry.get("published", "最近"),
                })
                count += 1

            print(f"  ✅ {source['name']}: {count} 条")
        except Exception as e:
            print(f"  ⚠️  {source['name']} 抓取失败: {e}")

    return all_items


# ─────────────────────────────────────────
# Step 2+3: 调用 DeepSeek API 分析并生成简报
# ─────────────────────────────────────────
def generate_briefing(items: list[dict]) -> str:
    client = OpenAI(
        api_key=os.environ["DEEPSEEK_API_KEY"],
        base_url="https://api.deepseek.com",
    )

    today = datetime.now(CST).strftime("%Y年%m月%d日")
    items_json = json.dumps(items, ensure_ascii=False, indent=2)

    prompt = f"""你是一位资深科技新闻编辑，擅长从海量信息中识别"一手信源"并评估"传播热度"。
你具备优秀的翻译能力，请将所有外媒信息准确、地道地转化为中文，保留专业术语（如 LLM、SOTA、IPO 等）。

以下是从各大科技媒体 RSS 抓取的最新新闻（tier: 1=一级信源, 2=二级信源, 3=三级信源）：

{items_json}

═══ 信源权重 ═══
• 一级（Bloomberg、Reuters、The Information、晚点LatePost）→ 直接推送
• 二级（TechCrunch、The Verge、Ars Technica、36氪、界面新闻）→ 多源交叉后推送
• 三级（Hacker News、Product Hunt）→ 仅热度参考

═══ 处理规则（按顺序执行）═══
1. 去重：同一事件只保留 tier 最低（权重最高）或发布最早的一条
2. 真实性过滤：剔除标题党、软文、广告、无事实依据的猜测
3. 价值优先：
   - AI/ML 重大技术突破（模型发布、SOTA、重要研究）
   - 重磅并购/融资（金额 >1亿美元）
   - 监管政策变动（AI法规、反垄断、数据安全）
   - 现象级产品发布或重大功能更新
   - CEO 级别重要人事变动
4. 内容模糊、无法核实、链接失效 → 归入【忽略】

═══ 分级标准 ═══
【紧急 Breaking】🔴：影响整个行业走向的重大新闻，每日 0-2 条
【精选 Daily Focus】⭐：有深度值得阅读，每日 4-8 条
【忽略 Discard】：不在输出中显示

═══ 输出格式（直接给出可发送的纯文本）═══

🌅 每日科技简报 · {today}

━━━━━━━━━━━━━━━
🔴 紧急 Breaking
━━━━━━━━━━━━━━━
[若无紧急新闻，写：今日暂无紧急新闻]

[新闻标题（中文）]
[2-3句摘要：发生了什么 + 为什么重要，包含关键数据]
📰 来源：[媒体名] · [时间]

━━━━━━━━━━━━━━━
⭐ 精选 Daily Focus
━━━━━━━━━━━━━━━

1. [新闻标题（中文）]
[1-2句摘要，突出新闻价值]
📰 [媒体名]

2. [新闻标题（中文）]
[1-2句摘要]
📰 [媒体名]

[最多8条]

━━━━━━━━━━━━━━━
📊 今日：紧急X条 | 精选X条 | 过滤X条
🤖 DeepSeek AI 编辑整理

注意：所有外文必须翻译为流畅中文；摘要要有实质内容，不做空洞表述。"""

    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=3000,
    )

    return response.choices[0].message.content


# ─────────────────────────────────────────
# Step 4: 发送到 Telegram（自动分段）
# ─────────────────────────────────────────
def send_telegram(message: str, bot_token: str, chat_id: str) -> bool:
    MAX_LEN = 3800
    api_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    def send_chunk(text: str) -> bool:
        resp = requests.post(
            api_url,
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=20,
        )
        result = resp.json()
        if not result.get("ok"):
            print(f"  ❌ Telegram 错误: {result.get('description')}")
        return result.get("ok", False)

    if len(message) <= MAX_LEN:
        return send_chunk(message)

    chunks, current = [], ""
    for line in message.split("\n"):
        if len(current) + len(line) + 1 > MAX_LEN:
            if current:
                chunks.append(current.rstrip())
            current = line + "\n"
        else:
            current += line + "\n"
    if current:
        chunks.append(current.rstrip())

    success = True
    for i, chunk in enumerate(chunks):
        ok = send_chunk(chunk)
        print(f"  {'✅' if ok else '❌'} 第 {i+1}/{len(chunks)} 段发送{'成功' if ok else '失败'}")
        success = success and ok

    return success


# ─────────────────────────────────────────
# 主流程
# ─────────────────────────────────────────
def main():
    print(f"\n{'='*50}")
    print(f"🌅 每日科技简报启动 · {datetime.now(CST).strftime('%Y-%m-%d %H:%M CST')}")
    print(f"{'='*50}\n")

    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id   = os.environ["TELEGRAM_CHAT_ID"]

    print("📡 Step 1: 抓取 RSS 新闻...")
    items = fetch_news()
    print(f"     共获取 {len(items)} 条原始新闻\n")

    if not items:
        print("⚠️  未获取到任何新闻，任务终止")
        return

    print("🤖 Step 2: 调用 DeepSeek API 分析筛选...")
    briefing = generate_briefing(items)
    print("     简报生成完毕\n")

    print("📤 Step 3: 发送到 Telegram...")
    ok = send_telegram(briefing, bot_token, chat_id)
    print(f"\n{'✅ 简报发送成功！' if ok else '❌ 发送失败，请检查配置'}")
    print(f"{'='*50}\n")


if __name__ == "__main__":
    main()
