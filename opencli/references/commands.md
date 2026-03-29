# OpenCLI Command Reference

Run `opencli list` for the live registry. Use `opencli <site> <command> --help` for details.

## Public API (no browser needed)

| Site | Commands |
|------|----------|
| **hackernews** | `top` `new` `best` `ask` `show` `jobs` `search` `user` |
| **arxiv** | `search` `paper` |
| **google** | `news` `search` `suggest` `trends` |
| **wikipedia** | `search` `summary` `random` `trending` |
| **stackoverflow** | `hot` `search` `bounties` `unanswered` |
| **imdb** | `search` `title` `top` `trending` `person` `reviews` |
| **bbc** | `news` |
| **bloomberg** | `main` `markets` `economics` `industries` `tech` `politics` `businessweek` `opinions` `feeds` `news` |
| **devto** | `top` `tag` `user` |
| **dictionary** | `search` `synonyms` `examples` |
| **lobsters** | `hot` `newest` `active` `tag` |
| **apple-podcasts** | `search` `episodes` `top` |
| **bluesky** | `trending` `search` `profile` `user` `thread` `feeds` `following` `followers` `starter-packs` |
| **paperreview** | `submit` `review` `feedback` |
| **steam** | `top-sellers` |
| **xiaoyuzhou** | `podcast` `podcast-episodes` `episode` |
| **hf** | `top` |
| **sinafinance** | `news` |
| **v2ex** | `hot` `latest` `topic` `node` `user` `member` `replies` `nodes` (public); `daily` `me` `notifications` (browser) |

## Browser Commands (need Chrome login)

### Social Media
| Site | Commands |
|------|----------|
| **twitter** | `trending` `search` `timeline` `bookmarks` `likes` `profile` `thread` `article` `post` `reply` `delete` `like` `follow` `unfollow` `bookmark` `download` `accept` `reply-dm` `block` `unblock` `hide-reply` `followers` `following` `notifications` |
| **reddit** | `hot` `frontpage` `popular` `search` `subreddit` `read` `user` `user-posts` `user-comments` `upvote` `save` `comment` `subscribe` `saved` `upvoted` |
| **instagram** | `explore` `profile` `search` `user` `followers` `following` `follow` `unfollow` `like` `unlike` `comment` `save` `unsave` `saved` |
| **facebook** | `feed` `profile` `search` `friends` `groups` `events` `notifications` `memories` `add-friend` `join-group` |
| **linkedin** | `search` `timeline` |
| **jike** | `feed` `search` `create` `like` `comment` `repost` `notifications` `post` `topic` `user` |

### Chinese Platforms
| Site | Commands |
|------|----------|
| **zhihu** | `hot` `search` `question` `download` |
| **bilibili** | `hot` `search` `me` `favorite` `history` `feed` `subtitle` `dynamic` `ranking` `following` `user-videos` `download` `comments` |
| **xiaohongshu** | `search` `notifications` `feed` `user` `download` `publish` `creator-notes` `creator-note-detail` `creator-notes-summary` `creator-profile` `creator-stats` |
| **weibo** | `hot` `search` |
| **douban** | `search` `top250` `subject` `photos` `download` `marks` `reviews` `movie-hot` `book-hot` |
| **douyin** | `hot` `search` `feed` `user` `download` `user-videos` `comments` `music` `following` `trending` `live` `favorites` `favorites-list` |
| **boss** | `search` `detail` `recommend` `joblist` `greet` `batchgreet` `send` `chatlist` `chatmsg` `invite` `mark` `exchange` `resume` `stats` |
| **xueqiu** | `feed` `hot-stock` `hot` `search` `stock` `watchlist` `earnings-date` `fund-holdings` `fund-snapshot` |
| **weread** | `shelf` `search` `book` `highlights` `notes` `notebooks` `ranking` |
| **36kr** | `news` `hot` `search` `article` |

### Finance
| Site | Commands |
|------|----------|
| **yahoo-finance** | `quote` |
| **barchart** | `quote` `options` `greeks` `flow` |
| **coupang** | `search` `add-to-cart` |

### Other
| Site | Commands |
|------|----------|
| **youtube** | `search` `video` `transcript` |
| **tiktok** | `search` `trending` `user` `download` `user-videos` `comments` `music` `following` `feed` `hashtags` `likes` `live` `favorites` `favorites-list` |
| **web** | `read` |
| **jd** | `item` |
| **ctrip** | `search` |
| **reuters** | `search` |
| **smzdm** | `search` |
| **weixin** | `download` |
| **pixiv** | `search` `trending` `user` `illust` `bookmark` `download` |
| **linux-do** | `feed` `categories` `tags` `search` `topic` `user-topics` `user-posts` |
| **medium** | `feed` `search` `user` |
| **producthunt** | `posts` `today` `hot` `browse` |
| **yollomi** | `generate` `video` `edit` `upload` `models` `remove-bg` `upscale` `face-swap` `restore` `try-on` `background` `object-remover` |
| **jimeng** | `generate` `history` |
| **substack** | `search` `read` `newsletter` |

## Desktop App Control (need running Electron app)

| App | Commands |
|-----|----------|
| **cursor** | `status` `send` `read` `new` `dump` `composer` `model` `extract-code` `ask` `screenshot` `history` `export` |
| **chatgpt** | `status` `new` `send` `read` `ask` `model` |
| **codex** | `status` `send` `read` `new` `dump` `extract-diff` `model` `ask` `screenshot` `history` `export` |
| **antigravity** | `status` `send` `read` `new` `dump` `extract-code` `model` `watch` |
| **notion** | `status` `search` `read` `new` `write` `sidebar` `favorites` `export` |
| **discord-app** | `status` `send` `read` `channels` `servers` `search` `members` |
| **chatwise** | `status` `new` `send` `read` `ask` `model` `history` `export` `screenshot` |
| **doubao-app** | `status` `new` `send` `read` `ask` `screenshot` `dump` |
| **doubao** | `status` `new` `send` `read` `ask` |
