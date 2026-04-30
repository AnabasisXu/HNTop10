#!/usr/bin/env python3
"""
Hacker News Top Posts Fetcher — with built-in AI enrichment v4.0
Pipeline: Algolia API -> fetch comments + article content -> LLM enrichment -> formatted report
No external agent context needed. Self-contained.
"""
import sys, os, json, urllib.request, urllib.error, time, re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# === Configuration ===
COUNT = 10
TIMEOUT = 15
COMMENT_TIMEOUT = 10
MAX_ARTICLE_CONTENT = 3000
LLM_TIMEOUT = 180
LLM_MAX_RETRIES = 2

# LLM API config — read from Hermes config or env vars
def get_llm_config():
    """Load LLM API config from environment variables or Hermes config.yaml."""
    # Priority 1: explicit env vars
    base_url = os.environ.get("LLM_BASE_URL")
    api_key = os.environ.get("LLM_API_KEY")
    model = os.environ.get("LLM_MODEL")
    if base_url and api_key and model:
        return base_url, api_key, model

    # Priority 2: Hermes-style env var (CUSTOM_APPLANE_API_API_KEY)
    custom_key = os.environ.get("CUSTOM_APPLANE_API_API_KEY", "")
    if custom_key:
        return "https://newapi.applane.qzz.io/v1", custom_key, model or "mimo-v2.5-pro"

    # Priority 3: Hermes config.yaml
    try:
        import yaml
        config_path = os.path.expanduser("~/.hermes/config.yaml")
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
        m = cfg.get("model", {})
        base_url = m.get("base_url", "")
        api_key = m.get("api_key", "")
        model = m.get("default", "")
        if base_url and api_key and model:
            return base_url, api_key, model
    except Exception:
        pass

    return None, None, None

# === HTTP helpers ===
def http_json(url, timeout=10):
    req = urllib.request.Request(url, headers={'User-Agent': 'Hermes-HN-Bot/4.0', 'Accept': 'application/json'})
    resp = urllib.request.urlopen(req, timeout=timeout)
    return json.loads(resp.read().decode('utf-8'))

def http_text(url, timeout=10):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 Hermes/4.0'})
    resp = urllib.request.urlopen(req, timeout=timeout)
    raw = resp.read()
    for enc in ['utf-8', 'latin-1', 'ascii']:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')

# === LLM API call ===
def call_llm(prompt, base_url, api_key, model, timeout=LLM_TIMEOUT):
    """Call OpenAI-compatible chat completions API with retry."""
    url = base_url.rstrip("/") + "/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 3000,
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "Mozilla/5.0 Hermes/4.0",
    })

    for attempt in range(LLM_MAX_RETRIES + 1):
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"].get("content", "").strip()
            if content:
                return content
            # reasoning model may have empty content, check reasoning_content
            reasoning = data["choices"][0]["message"].get("reasoning_content", "").strip()
            if reasoning and not content:
                print(f"[WARN] Got reasoning but empty content, retrying...", file=sys.stderr)
                if attempt < LLM_MAX_RETRIES:
                    time.sleep(2)
                    continue
            return content
        except urllib.error.HTTPError as e:
            if e.code in (502, 503, 504) and attempt < LLM_MAX_RETRIES:
                print(f"[WARN] LLM call got {e.code}, retry {attempt+1}/{LLM_MAX_RETRIES}...", file=sys.stderr)
                time.sleep(3 * (attempt + 1))
                continue
            print(f"[WARN] LLM call failed: {e}", file=sys.stderr)
            return None
        except Exception as e:
            if attempt < LLM_MAX_RETRIES:
                print(f"[WARN] LLM call error: {e}, retry {attempt+1}/{LLM_MAX_RETRIES}...", file=sys.stderr)
                time.sleep(2)
                continue
            print(f"[WARN] LLM call failed: {e}", file=sys.stderr)
            return None
    return None

# === Data fetching ===
def fetch_top_posts(count=10):
    url = f"https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=50"
    data = http_json(url, timeout=TIMEOUT)
    hits = sorted(data.get('hits', []), key=lambda x: x.get('points', 0) or 0, reverse=True)
    posts = []
    for h in hits[:count]:
        posts.append({
            'id': h.get('objectID'),
            'title': h.get('title', 'Untitled'),
            'url': h.get('url', f"https://news.ycombinator.com/item?id={h.get('objectID')}"),
            'points': h.get('points', 0) or 0,
            'author': h.get('author', ''),
            'comment_count': h.get('num_comments', 0) or 0,
            'time': h.get('created_at', ''),
            'hn_url': f"https://news.ycombinator.com/item?id={h.get('objectID')}",
        })
    return posts

def fetch_comments(post_id, max_comments=20):
    url = f"https://hn.algolia.com/api/v1/search?tags=comment,story_{post_id}&hitsPerPage={max_comments}"
    try:
        data = http_json(url, timeout=COMMENT_TIMEOUT)
        comments = []
        for c in data.get('hits', []):
            text = c.get('comment_text', '').replace('<p>', '\n\n').replace('<br>', '\n')
            text = re.sub(r'<[^>]+>', '', text).strip()
            if text:
                comments.append({
                    'author': c.get('author', ''),
                    'text': text[:500],
                })
        return sorted(comments, key=lambda x: len(x.get('text', '')), reverse=True)[:5]
    except Exception:
        return []

def fetch_article_content(url, timeout=8):
    if not url or 'news.ycombinator.com' in url:
        return None
    try:
        content = http_text(url, timeout=timeout)
        content = re.sub(r'<script[^>]*>.*?</script>', '', content, flags=re.DOTALL)
        content = re.sub(r'<style[^>]*>.*?</style>', '', content, flags=re.DOTALL)
        content = re.sub(r'<[^>]+>', ' ', content)
        content = re.sub(r'\s+', ' ', content).strip()
        if len(content) > MAX_ARTICLE_CONTENT:
            content = content[:MAX_ARTICLE_CONTENT] + '...'
        return content if len(content) > 100 else None
    except Exception:
        return None

# === AI Enrichment ===
ENRICHMENT_PROMPT_TEMPLATE = """You are a tech news analyst. Given this Hacker News post, generate a JSON object with exactly these fields:

1. "summary": 2-3 sentence summary of the core content and key data points (in Chinese)
2. "tags": array of 3-5 topic tags (in English, lowercase, specific — not generic like "tech" or "programming")
3. "terms": array of objects with "term" and "explain" fields — 2-3 uncommon technical terms worth explaining. Skip common abbreviations like CLI, API, Docker, cloud, startup. Each explanation should be 1-2 sentences with background on why it matters (in Chinese)
4. "investment": 1-2 sentence investment/market reference angle (in Chinese), or null if not applicable

Post title: {title}
Post URL: {url}
Points: {points}, Comments: {comment_count}

Article content (may be truncated):
{article_content}

Top comments:
{comments_text}

Reply with ONLY valid JSON, no markdown fences, no extra text."""

def enrich_post(post, base_url, api_key, model):
    """Use LLM to generate summary, tags, terms, investment for a single post."""
    comments_text = "\n".join(
        f"- [{c['author']}]: {c['text'][:200]}"
        for c in post.get('comments', [])[:3]
    ) or "(no comments)"

    article = post.get('article_content') or "(article content not available)"
    if len(article) > 2500:
        article = article[:2500] + "..."

    prompt = ENRICHMENT_PROMPT_TEMPLATE.format(
        title=post['title'],
        url=post.get('url', ''),
        points=post['points'],
        comment_count=post['comment_count'],
        article_content=article,
        comments_text=comments_text,
    )

    raw = call_llm(prompt, base_url, api_key, model)
    if not raw:
        return None

    # Parse JSON from response, handling possible markdown fences
    raw = re.sub(r'^```json\s*', '', raw.strip())
    raw = re.sub(r'\s*```$', '', raw.strip())
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Try to extract JSON object from response
    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if match:
        candidate = match.group()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            # Try fixing truncated JSON by closing open strings/arrays/objects
            fixed = candidate
            # Count unclosed braces/brackets
            open_braces = fixed.count('{') - fixed.count('}')
            open_brackets = fixed.count('[') - fixed.count(']')
            # If truncated mid-string, close it
            if fixed.count('"') % 2 != 0:
                fixed += '"'
            # Close arrays then objects
            fixed += ']' * max(0, open_brackets)
            fixed += '}' * max(0, open_braces)
            try:
                result = json.loads(fixed)
                print(f"[INFO] Recovered truncated JSON for post", file=sys.stderr)
                return result
            except json.JSONDecodeError:
                pass

    print(f"[WARN] Failed to parse LLM response for post {post['id']}: {raw[:200]}", file=sys.stderr)
    return None

# === Report formatting ===
def format_report(posts_with_enrichment):
    """Format the final report as plain text for delivery."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"[Hacker News Top {len(posts_with_enrichment)}] {now}",
        "=" * 50,
    ]

    for i, item in enumerate(posts_with_enrichment, 1):
        post = item['post']
        enrich = item.get('enrichment') or {}

        lines.append(f"\n#{i}  {post['title']}")
        lines.append(f"    Points: {post['points']}  |  Comments: {post['comment_count']}  |  Author: {post['author']}")
        lines.append(f"    [LINK] {post['url']}")
        lines.append(f"    [HN]   {post['hn_url']}")

        if enrich.get('summary'):
            lines.append(f"    [SUMMARY] {enrich['summary']}")

        if enrich.get('tags'):
            lines.append(f"    [TAGS] {', '.join(enrich['tags'])}")

        if enrich.get('terms'):
            for t in enrich['terms']:
                term = t.get('term', '')
                explain = t.get('explain', '')
                lines.append(f"    [TERM] {term}: {explain}")

        if enrich.get('investment'):
            lines.append(f"    [INVESTMENT] {enrich['investment']}")

        # Top comment
        comments = post.get('comments', [])
        if comments:
            c = comments[0]
            lines.append(f"    [TOP COMMENT] [{c['author']}]: {c['text'][:200]}")

        lines.append("-" * 50)

    return "\n".join(lines)

# === Main ===
def main():
    start_time = time.time()
    print(f"[{datetime.now()}] Starting HN fetcher v4.0 with AI enrichment", file=sys.stderr)

    # 1. Load LLM config
    base_url, api_key, model = get_llm_config()
    if not base_url or not api_key:
        print("[ERROR] No LLM API config found. Set LLM_BASE_URL + LLM_API_KEY or configure ~/.hermes/config.yaml", file=sys.stderr)
        sys.exit(1)
    print(f"[LLM] Using model={model}, endpoint={base_url}", file=sys.stderr)

    # 2. Fetch posts
    try:
        posts = fetch_top_posts(COUNT)
        print(f"[Algolia] Fetched {len(posts)} posts", file=sys.stderr)
    except Exception as e:
        print(f"[ERROR] Failed to fetch posts: {e}", file=sys.stderr)
        sys.exit(1)

    # 3. Fetch comments + article content (parallel)
    def process_post(post):
        comments = fetch_comments(post['id'])
        article_content = fetch_article_content(post.get('url'))
        return {**post, 'comments': comments, 'article_content': article_content}

    enriched_posts = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(process_post, p): p for p in posts}
        for f in as_completed(futures):
            try:
                enriched_posts.append(f.result())
            except Exception as e:
                p = futures[f]
                enriched_posts.append({**p, 'comments': [], 'article_content': None})

    enriched_posts.sort(key=lambda x: x.get('points', 0), reverse=True)
    fetch_time = time.time() - start_time
    print(f"[Fetch] Data collection done in {fetch_time:.1f}s", file=sys.stderr)

    # 4. AI Enrichment (parallel, max 3 concurrent to avoid rate limits)
    print(f"[Enrich] Starting AI enrichment for {len(enriched_posts)} posts...", file=sys.stderr)
    enrichment_start = time.time()

    def enrich_one(post):
        result = enrich_post(post, base_url, api_key, model)
        return {'post': post, 'enrichment': result}

    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(enrich_one, p): p for p in enriched_posts}
        for f in as_completed(futures):
            try:
                results.append(f.result())
            except Exception as e:
                p = futures[f]
                print(f"[WARN] Enrichment failed for {p['id']}: {e}", file=sys.stderr)
                results.append({'post': p, 'enrichment': None})

    # Sort back by points
    results.sort(key=lambda x: x['post']['points'], reverse=True)

    enrichment_time = time.time() - enrichment_start
    total_time = time.time() - start_time
    success_count = sum(1 for r in results if r.get('enrichment'))
    print(f"[Enrich] Done in {enrichment_time:.1f}s ({success_count}/{len(results)} succeeded)", file=sys.stderr)
    print(f"[Total] Pipeline completed in {total_time:.1f}s", file=sys.stderr)

    # 5. Output formatted report to stdout
    report = format_report(results)
    print(report)

if __name__ == "__main__":
    main()
