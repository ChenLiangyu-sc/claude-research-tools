---
name: opencli
description: "Turn websites and desktop apps into CLI commands. Use this skill aggressively whenever the user wants to browse, search, scrape, fetch, post, download, or control online services or apps from the command line, especially for social media, 中文平台（如"知乎热榜""B站热门""小红书搜索"）, news, finance, academic sources, or desktop apps like Cursor, ChatGPT, Notion, and Discord. Trigger on both English and Chinese phrases such as "fetch tweets," "hackernews top," "stock quote," "arxiv paper," "知乎热榜," "微博热搜," and "发送消息到 Cursor." Prioritize recall over precision: opencli covers 60+ sites and 391 commands, works with Chrome login sessions, and adds zero LLM cost."
---

# OpenCLI Skill

OpenCLI turns any website, Electron app, or local tool into a CLI command. It reuses your Chrome login session so credentials never leave the browser. Zero LLM cost at runtime — deterministic structured output.

## Decision: When to Use OpenCLI vs Other Tools

Use opencli when the user wants data from a **specific site or app** that opencli supports. Use `opencli list` to check if a site is available.

Use **WebSearch** or **webReader** instead when:
- The user asks a general knowledge question, not data from a specific site
- The target site is not in `opencli list`
- You need to search the open web without a specific target

## Command Modes

| Mode | Browser needed? | When to use |
|------|-----------------|-------------|
| **public** | No | Always works — hackernews, arxiv, devto, wikipedia, etc. |
| **cookie** | Yes (Chrome login) | Social media & Chinese platforms — twitter, zhihu, bilibili, etc. |
| **ui** | Yes (desktop app) | Electron apps — cursor, chatgpt, notion, discord, etc. |

Check mode: `opencli <site> <command> --help` shows the strategy line.

## Workflow

1. **Identify site + command** from the user's request. If unsure, run `opencli list` to discover.
2. **Public mode** → run directly.
3. **Cookie/ui mode** → first run `opencli doctor`. If disconnected:
   - Extension missing → guide user to load `extension/` folder in `chrome://extensions/`
   - Chrome not logged in → ask user to log into the target site in Chrome
4. **Choose output format**:
   - Displaying to user → default table (no `-f` flag)
   - Parsing/processing further → add `-f json`
5. **Always use `--limit`** to cap results (default is often 20-30, use 5-15 for faster response).
6. **Present results** — summarize key info, don't dump raw output.

## Key Commands (read `references/commands.md` for full list)

```bash
# Discovery
opencli list                              # All 391 commands
opencli <site> <command> --help           # Usage for any command

# Hot/trending (most common use case)
opencli hackernews top --limit 10         # No browser needed
opencli zhihu hot --limit 10              # Needs Chrome
opencli twitter trending --limit 10       # Needs Chrome
opencli bilibili hot --limit 10           # Needs Chrome
opencli weibo hot --limit 10              # Needs Chrome
opencli reddit hot --limit 10             # Needs Chrome

# Search
opencli twitter search "<q>" --filter top --limit 10
opencli arxiv search "<q>" --limit 10     # No browser needed
opencli zhihu search "<q>"
opencli xiaohongshu search "<q>"

# Read/deep-dive
opencli twitter thread <tweet_id>         # Full tweet thread
opencli twitter profile <username>        # User profile
opencli zhihu question <id>               # Question + answers
opencli web read <url>                    # Read any webpage

# Desktop apps (control AI tools!)
opencli cursor send "<msg>"               # Send to Cursor
opencli chatgpt ask "<question>"          # Ask ChatGPT
```

## AI Discovery Features

```bash
opencli explore <url>                     # Auto-discover a website's API
opencli synthesize                        # Generate adapter from discovery
opencli cascade <url>                     # Find auth strategies
opencli register <cli-name>               # Register any local CLI tool
```

These let you extend opencli to any website or tool. `explore` discovers available endpoints, `synthesize` generates a ready-to-use adapter.

## Error Handling

- **"Extension not connected"** → Load the OpenCLI extension in `chrome://extensions/` (Developer Mode → Load unpacked → select `extension/` folder)
- **Empty results** → Chrome not logged into target site. Log in first.
- **Daemon not running** → Start: `node <opencli-path>/dist/daemon.js &`
- **WSL2** → Windows Chrome can't reach WSL2 localhost. Use port forwarding or check daemon is listening.

## Full Command Reference

See `references/commands.md` for the complete list of all 60+ sites and 391 commands organized by category and mode.
