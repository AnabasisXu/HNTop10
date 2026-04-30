#!/usr/bin/env python3
"""
Hacker News Top Posts Fetcher — Algolia Edition v3.0
No cache. Simple pipeline: fetch posts + comments + article content.
"""
import sys, os, json, urllib.request, urllib.error, time, re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# Configuration
COUNT = 10
TIMEOUT = 15
COMMENT_TIMEOUT = 10
MAX_ARTICLE_CONTENT = 3000

def http_json(url, timeout=10):
    req = urllib.request.Request(url, headers={'User-Agent': 'Hermes-HN-Bot/3.0', 'Accept': 'application/json'})
    resp = urllib.request.urlopen(req, timeout=timeout)
    return json.loads(resp.read().decode('utf-8'))

def http_text(url, timeout=10):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 Hermes/3.0'})
    resp = urllib.request.urlopen(req, timeout=timeout)
    raw = resp.read()
    for enc in ['utf-8', 'latin-1', 'ascii']:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')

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

def main():
    print(f"Starting Hacker News fetcher at {datetime.now()}", file=sys.stderr)

    try:
        posts = fetch_top_posts(COUNT)
        print(f"Algolia returned {len(posts)} posts", file=sys.stderr)
    except Exception as e:
        print(f"[ERROR] Failed to fetch posts: {e}", file=sys.stderr)
        sys.exit(1)

    def process_post(post):
        comments = fetch_comments(post['id'])
        article_content = fetch_article_content(post.get('url'))
        return {**post, 'comments': comments, 'article_content': article_content}

    results = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(process_post, p): p for p in posts}
        for f in as_completed(futures):
            try:
                results.append(f.result())
            except Exception as e:
                p = futures[f]
                results.append({**p, 'comments': [], 'article_content': None})

    results.sort(key=lambda x: x.get('points', 0), reverse=True)

    print(f"Fetched {len(results)} posts with comments and article content", file=sys.stderr)
    print(json.dumps(results, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
