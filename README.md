# HNTop10

每日自动抓取 [Hacker News](https://news.ycombinator.com/) Top 10 热门帖子，AI 生成中文报告，包含摘要、术语解释和投资参考。

## 特性

- **极速数据源**: 使用 Algolia HN Search API，2 秒完成抓取（比 Firebase 快 22 倍）
- **并行处理**: 多线程同时抓取帖子、评论和文章内容
- **AI 增强**: 自动生成中文摘要、标签、术语解释、投资分析
- **多格式输出**: 支持纯文本和 Markdown 格式

## 快速开始

### 环境要求

- Python 3.8+
- LLM API（OpenAI 兼容接口）

### 安装

```bash
git clone https://github.com/AnabasisXu/HNTop10.git
cd HNTop10
```

### 配置

设置 LLM API 环境变量（三选一）:

**方式 1: 环境变量**
```bash
export LLM_BASE_URL="https://api.openai.com/v1"
export LLM_API_KEY="sk-xxx"
export LLM_MODEL="gpt-4o-mini"
```

**方式 2: 自定义环境变量**
```bash
export CUSTOM_APPLANE_API_API_KEY="sk-xxx"
# 自动使用 https://newapi.applane.qzz.io/v1 和 mimo-v2.5-pro
```

**方式 3: Hermes 配置文件**
编辑 `~/.hermes/config.yaml`，配置 model 部分。

### 运行

**v4.0（推荐，自包含）**
```bash
python3 scripts/fetch_enriched.py
```

**v3.0（Agent 增强模式）**
```bash
python3 scripts/fetch.py
```

## 输出示例

```
[Hacker News Top 10] 2026-04-30 06:00
==================================================

#1  Show HN: I built a tool to auto-generate changelogs from git commits
    Points: 523  |  Comments: 187  |  Author: pg
    [LINK] https://example.com/changelog-tool
    [HN]   https://news.ycombinator.com/item?id=123456
    [SUMMARY] 开发者创建了一个从 Git 提交自动生成变更日志的工具，支持 conventional commits...
    [TAGS] devtools, git, changelog, automation
    [TERM] Conventional Commits: 一种标准化的提交信息格式，用于自动化版本管理和变更日志生成...
    [INVESTMENT] 对 DevOps 工具链公司有潜在影响，可能成为 CI/CD 流水线的标准组件
    [TOP COMMENT] [hacker123]: This is exactly what we needed...
--------------------------------------------------
```

## 版本对比

| 版本 | 脚本 | 耗时 | 成功率 | 特点 |
|------|------|------|--------|------|
| v4.0 | `fetch_enriched.py` | ~4.6 min | 10/10 | 自包含，内置 LLM 调用 |
| v3.0 | `fetch.py` | ~9.5 min | 0-3/10 | Agent 增强，易被截断 |

## 定时任务

### Cron (Linux)

```bash
# 每天早上 6 点执行
0 6 * * * cd /path/to/HNTop10 && python3 scripts/fetch_enriched.py > /tmp/hn_report.txt 2>/dev/null
```

### Hermes Agent

```bash
hermes cron create --name "HN Top 10" --schedule "0 6 * * *" \
  --prompt "Run: python3 /path/to/HNTop10/scripts/fetch_enriched.py 2>/dev/null\nOutput the script's stdout as your final response."
```

## 数据源

使用 [Algolia HN Search API](https://hn.algolia.com/api/)：
- 端点: `https://hn.algolia.com/api/v1/search?tags=front_page`
- 无需认证，10,000 请求/小时/IP
- 响应时间 ~2 秒

## 输出格式说明

每条帖子包含:
- **标题**: 英文原文 + 中文翻译
- **数据**: 点赞数、评论数、作者
- **链接**: 原文链接 + HN 讨论链接
- **摘要**: 2-3 句中文概括核心内容
- **标签**: 3-5 个英文主题标签
- **术语**: 2-3 个技术术语的中文解释
- **投资**: 市场/投资角度分析

## Pitfalls

1. **Cloudflare 403**: 某些 API 需要设置 `User-Agent` header
2. **推理模型空响应**: `max_tokens` 需 >= 2000
3. **JSON 截断**: 脚本自动尝试修复截断的 JSON
4. **504 超时**: 内置重试机制（最多 3 次）

## License

MIT

## 贡献

欢迎提交 Issue 和 Pull Request！
