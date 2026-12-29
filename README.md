# github-to-video

**把任意 GitHub 仓库变成一支能发的竖屏知识短片。**

输入一个仓库链接，输出一支 18 秒 · 1080×1920 · 带解说配音与卡点配乐的竖屏视频，
外加一套可直接粘贴的标题 / 正文 / 话题。

> repo → reel。开箱即用，无需剪辑软件。

---

## 它解决什么问题

做开源项目内容的人都有同一个困境：

- 项目更新快，一条条手剪根本追不上
- 截图、打码、配字幕、卡点配乐，每题 40 分钟起
- 批量做 100 条时，人已经不想活了

这套东西把流程压成**一条命令**。我给一个仓库链接，它给出：

| 产出 | 说明 |
|---|---|
| `renders/final.mp4` | 带自合成卡点配乐，无版权，直接能发 |
| `renders/final-blank.mp4` | 留白人声版，发布时挂平台曲库 BGM |
| `copy.md` | 标题 / 正文 / 话题 / 封面三行 |

---

## 快速开始

### 依赖

```bash
pip install -r requirements.txt
python -m playwright install chrome
```

除 Python 包之外还需要系统里有这几样（Windows 下路径要能直接调用）：

| 工具 | 用途 | 说明 |
|---|---|---|
| `git` | 浅克隆仓库 | 认证失败时设 `GIT_TERMINAL_PROMPT=0`，并配好代理（见下） |
| `ffmpeg` / `ffprobe` | 渲染、混音、抽帧、封面 | [ffmpeg.org](https://ffmpeg.org/download.html)，解压后把 `bin/` 加进 `PATH` |
| `node` (18+) | 跑 `make-video.mjs` 等入口 | [nodejs.org](https://nodejs.org)，或 `scoop install nodejs` |
| Chrome | Playwright 截图 / 渲染 | 不用额外装，`python -m playwright install chrome` 会装到用户目录 |

国内网络拉 github.com 常被重置，项目会自动读系统代理（注册表 `ProxyServer`）；
也可以手动指定：`$env:GIT_PROXY="http://127.0.0.1:7897"`（或系统代理开着即可）。

### Windows 注意事项

- **命令行编码**：日志里的中文乱码时先跑一次 `chcp 65001`（或把终端换成 Windows Terminal）。
- **长路径**：工程目录建议放在盘根附近（如 `D:\DSH\achun\`），别放在超深的路径里——
  `_repos` 会叠加很长，超过 260 字符后部分工具会打不开文件。
- **Junction（目录软链）**：`make-video.mjs` 会往工程里写 `engine` junction 指回仓库。
  有的网盘 / 杀毒软件会拦 junction，报 `Permission denied` 时把工程目录排除即可。
- **并发 Chrome**：`--jobs 4` 意味着同时开 4 个无头 Chrome，内存至少留 4 GB 余量；
  渲染失败先降到 `--jobs 2` 再看日志。
- **edge-tts**：偶发网络失败会自动重试 3 次；仍然失败时检查代理是否放行
  `speech.platform.bing.com`。

```bash
node tools/make-video.mjs --repo https://github.com/owner/repo --out . --jobs 4
```

`make-video.mjs` 一条命令做完全部：浅克隆仓库 → `extract-content.mjs` 抽内容 →
`recipe.mjs` 出版式（工程里没有 `recipe.json` 时自动回落仓库根默认值）→
没有 `film.js` 就按 18 秒批量模板生成一份（Star/Fork/上线日期取自 GitHub API）→
渲染 → 配乐 → 混音。产出的 `renders/final.mp4` 就是成片。

想分步跑的话：

```bash
git clone --depth 1 https://github.com/owner/repo _repos/repo
node tools/extract-content.mjs _repos/repo -o content.json   # 注意用 node，不是 python
python tools/shot-github.py https://github.com/owner/repo -o assets/repo.png
node tools/recipe.mjs .        # recipe.json → recipe.js
python engine/render.py . --jobs 4
```

加解说配音（可选，需要能访问微软 edge-tts 服务）：

```bash
python tools/batch-tts3.py --proj .   # 生成 audio/vo1.mp3（自动校准到 17s）
python tools/mix.py . --lufs -14 --bg 0.16   # 带 vo 重新混音 → renders/final.mp4
python tools/mix.py . --blank --lufs -14 --bg 0.16   # 只留人声+音效 → renders/final-blank.mp4
python tools/publish-kit.py --proj .        # publish/cover.jpg + publish/copy.txt
```

`publish-kit.py` 输出刻意保持三行：标题（≤24 个中文视觉宽度，含话题标签和完整仓库名）、
正文（是什么/解决什么/为什么现在值得看）、话题（固定不超过 5 个）。标题不塞钩子，
是因为钩子已经由封面大字承担；完整仓库名保留在标题里，平台搜索更容易命中。
封面默认取 6 秒的数字卡帧（那一帧本身就是设计好的成品版式：仓库名 + Star/Fork/日期 +
一句话功能 + 截图），原样抽出不裁切不叠字；左下角播放器时间码用 `delogo` 抹掉。
仓库根的 `assets/repo.png` 现在会带占位哨兵，新工程必须重新截图。

> `extract-content.mjs` 是纯规则解析，目前只认 VitePress 风格的 `index.md`
> frontmatter（`hero:` / `features:` 缩进结构）。普通 GitHub 仓库抽不出
> headline 时画面仍能出，只是说明条内容会比较素；通用抽取在路线图里。

---

## 一条片子的结构

| 时间 | 卡片 | 画面 |
|---|---|---|
| 0.15–1.15s | 双闪 | Star 数大字闪过 |
| 1.15–4.05s | 开场证据卡 | **真实 GitHub 仓库页截图** + 「★ Star 5.5w」白胶囊 |
| 4.05–8.30s | 数字卡 | Star / Fork / 上线日期 |
| 8.30–12.60s | 可用卡 | `git clone <url>` + 完全开源 / 本地可跑 / 随便改 |
| 12.60–18.0s | 结论卡 | 钩子 + 星数 + 语言 + 上线月份 + 仓库名 |

固定头部：钩子 + 副标题；卡内底部说明条，关键词上色。
版式常量集中在 `recipe.json`——换版式改参数，不动画面代码。

---

## 批量生产

```bash
python tools/batch-all.py --limit 100
```

从多维筛选（10 月至今 / 1000+ Star / AI·工具·语言·Web 4 个维度）到 100 条成片，
全流程幂等，断了可以续跑。

**实测成本**：单条约 87 秒，100 条约 2.4 小时，占用 0.5 GB。

### 磁盘清理

工程占空间的大头不是成片（`final.mp4` 才 2.8 MB），是克隆下来的仓库
（`_repos/`，大仓库一条就几百 MB）和混音中间件（`raw.mp4` + `score.wav`，约 6 MB）。

```bash
python tools/cleanup.py --root D:\DSH\achun            # dry-run，只看能省多少
python tools/cleanup.py --root D:\DSH\achun --apply    # 删 _repos/（随时能重新 clone）
python tools/cleanup.py --root D:\DSH\achun --apply --deep   # 连 raw.mp4/score.wav 一起删
```

`--deep` 删掉的是**重混音的输入**：删了就不能再改电平重出一版，只能重新渲染。
发布前确认不再改再 `--deep`。成片、配音、字幕、封面、发布包永不删。

---

## 关于配乐（重要）

平台规则：**站内曲库免授权，站外内嵌的爆火原曲属未授权**（会被限流/下架）。

所以每条片子出两个版本：

- `final.mp4` —— 自合成 128BPM 电子鼓点，无版权
- `final-blank.mp4` —— 只有人声，发布时在 App 里挂平台「品牌精选」曲库

---

## 验证

```bash
python tools/verify-batch.py    # 规格 / 电平 / 素材 / 文案
python tools/qc-frames.py       # 每条抽 4 帧查黑屏
python tools/make-player.py     # 生成本地播放器
```

---

## 目录

```
skills/github-to-video/SKILL.md   给 AI agent 用的完整说明
tools/                            流水线脚本（筛选 / 截图 / 配音 / 渲染 / 混音 / 文案）
tools/legacy/                     已归档的旧脚本（不再被主流水线引用，用前先看 legacy/README.md）
engine/                           vk 渲染引擎（每帧是 t 的纯函数）
examples/samples/                 3 支样例成片
docs/pitfalls.md                  踩坑记录
```

---

## License

MIT。样例成片中的仓库截图版权归各仓库所有者，仅作演示用途。
