import feedparser
import json
import os
import time
import requests
from datetime import datetime, timezone

# 1. 配置你要监控的 RSS 源（可随时增删）
RSS_FEEDS = [
    {"name": "量子位", "category": "国内前沿", "url": "https://www.qbitai.com/feed"},
    {"name": "机器之心", "category": "深度技术", "url": "https://www.jiqizhixin.com/rss"},
    {"name": "36氪AI", "category": "商业动态", "url": "https://36kr.com/feed"},
    {"name": "VentureBeat AI", "category": "海外一手", "url": "https://venturebeat.com/category/ai/feed/"},
    {"name": "Hacker News AI", "category": "极客热议", "url": "https://hnrss.org/newest?q=AI+OR+LLM+OR+GPT+OR+Gemini"},
    {"name": "HuggingFace Papers", "category": "开源论文", "url": "https://papers.takara.ai/api/feed"}
]

DATA_FILE = "news.json"
MAX_ITEMS = 120  # 网页最多保留最新 120 条新闻

# 2. 可选：调用大模型自动翻译英文标题 & 生成简短摘要（兼容 OpenAI 接口规范）
def summarize_with_ai(title, raw_summary):
    api_key = os.environ.get("LLM_API_KEY")
    base_url = os.environ.get("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1") # 默认通义千问兼容接口
    model = os.environ.get("LLM_MODEL", "qwen-max")

    # 如果没配置 API Key，直接返回原标题和截取的原文摘要
    if not api_key:
        clean_summary = raw_summary.replace("<p>", "").replace("</p>", "")[:120]
        return title, clean_summary

    prompt = f"""你是一个资深的AI科技编辑。请处理以下新闻：
原标题：{title}
原摘要：{raw_summary[:400]}

要求：
1. 如果原标题是英文，请翻译成地道、吸引眼球的中文科技新闻标题；如果是中文则微调使其更精炼。
2. 用一句话（不超过60个字）提炼这条新闻的核心看点或对开发者的价值。
3. 严格按以下 JSON 格式返回，不要输出任何其他多余文字：
{{"title": "中文标题", "summary": "一句话核心看点"}}"""

    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3
            },
            timeout=20
        )
        content = resp.json()["choices"][0]["message"]["content"].strip()
        # 清理可能存在的 markdown 代码块标记
        if content.startswith("```"):
            content = content.strip("`").replace("json", "").strip()
        result = json.loads(content)
        return result.get("title", title), result.get("summary", raw_summary[:100])
    except Exception as e:
        print(f"AI 处理失败，降级使用原文: {e}")
        return title, raw_summary[:100]

def main():
    # 读取历史数据用于去重
    existing_news = []
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                existing_news = json.load(f)
            except json.JSONDecodeError:
                existing_news = []

    seen_links = {item["link"] for item in existing_news}
    new_items = []

    for feed in RSS_FEEDS:
        print(f"正在抓取: {feed['name']}...")
        parsed = feedparser.parse(feed["url"])
        # 每个源每次最多取最新 8 条
        for entry in parsed.entries[:8]:
            link = entry.get("link", "")
            if not link or link in seen_links:
                continue

            raw_title = entry.get("title", "").strip()
            raw_summary = entry.get("summary", entry.get("description", "")).strip()
            
            # 简单过滤非 AI 相关内容（针对综合源如 36氪）
            if feed["name"] == "36氪AI" and not any(k in raw_title.upper() for k in ["AI", "大模型", "智能体", "OPENAI", "GEMINI", "算力", "英伟达", "千问", "DEEPSEEK"]):
                continue

            zh_title, ai_summary = summarize_with_ai(raw_title, raw_summary)

            new_items.append({
                "title": zh_title,
                "original_title": raw_title,
                "summary": ai_summary,
                "link": link,
                "source": feed["name"],
                "category": feed["category"],
                "timestamp": int(time.time()),
                "date_str": datetime.now(timezone.utc).strftime("%m-%d %H:%M")
            })
            seen_links.add(link)

    # 新抓取的排在最前面，合并旧数据并截断
    updated_news = (new_items + existing_news)[:MAX_ITEMS]

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(updated_news, f, ensure_ascii=False, indent=2)

    print(f"抓取完成！新增 {len(new_items)} 条，当前总计 {len(updated_news)} 条。")

if __name__ == "__main__":
    main()
