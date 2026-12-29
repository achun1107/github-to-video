---
name: github-to-video
description: |
  把一个 GitHub 仓库变成一支能发的竖屏知识短片（标题、文案、话题一起出）。
  输入仓库 URL、用户名/仓库名，或一批仓库清单；输出 18 秒 1080×1920 竖屏视频 + 抖音/小红书/B站发布包。
  触发场景：想把开源项目做成短视频、要用 GitHub 项目日更、要批量生产开源项目介绍视频、
  想知道「GitHub 项目怎么做成抖音视频」、要复刻某支知识类短视频的版式。
  关键词：github to video / 开源项目短视频 / repo 转视频 / 批量做开源视频 / 抖音知识类视频 / 短视频自动生成
metadata:
  author: achun
  version: "1.1.0"
  license: MIT
---

# github-to-video — 仓库链接 → 竖屏知识短片

把一个 GitHub 仓库，变成一支 18 秒、1080×1920、带解说配音与卡点配乐的竖屏短片，
外加一套可发布的标题 / 正文 / 话题。

---

## 一、这套东西能做什么

| 输入 | 输出 |
|---|---|
| `https://github.com/owner/repo` | `renders/final.mp4`（带配乐）+ `renders/final-blank.mp4`（留白，挂平台曲库） |
| 一批仓库（JSON 或候选清单） | N 条成片 + N 组文案 + 总览页 + 播放器 |

每条片子的结构（4 张卡，18 秒）：

1. **开场证据卡** —— 真实 GitHub 仓库页截图 + 「★ Star 5.5w」白胶囊
2. **数字卡** —— Star / Fork / 上线日期 三个真实数字
3. **可用卡** —— `git clone <url>` 命令 + 完全开源/本地可跑/随便改
4. **结论卡** —— 钩子 + 星数 + 语言 + 上线月份 + 仓库名

画面是 **t 的纯函数**（可任意 seek、可乱序渲染），确定性可校验。

---

## 二、最快跑通一条（5 分钟）

```bash
# 0. 装依赖 + 字体（fonts 43MB，仓库不带，SIL OFL 授权）
python -m pip install playwright pillow numpy scipy pyyaml edge-tts
python -m playwright install chromium
python engine/get_fonts.py

# 1. 一键出片（自动：浅克隆 → 抽内容 → recipe.js → film.js → 渲染 → 配乐 → 混音）
node tools/make-video.mjs --repo https://github.com/<owner>/<repo> --out . --jobs 4

# 2. 可选：解说配音（edge-tts，自动校准 17s）后重新混音
python tools/batch-tts3.py --proj .
python tools/mix.py . --lufs -14 --bg 0.16
```

要点：
- `make-video.mjs` 里 `recipe.mjs` 会在工程缺 `recipe.json` 时回落仓库根默认版式；
  `film.js` 缺失或未 `--keep-film` 时按 18s 模板（`tools/film-batch.js`）重新生成，
  Star / Fork / 上线日期 / 话题取自 GitHub API（代理不通时自动退 curl 直连，仍失败则用占位值）。
- `extract-content.mjs` 用 **node** 跑（不是 python）；目前只认 VitePress 风格
  `index.md` frontmatter（`hero:` / `features:`），普通仓库抽出的 headline 为空也能出片。
- 手改过 `film.js` 的，重跑时加 `--keep-film`，否则会被模板覆盖。

---

## 三、批量跑 100 条

```bash
python tools/batch-all.py --limit 100
```

8 步全自动、每步幂等（断了可续跑）：

| 步骤 | 脚本 | 做什么 |
|---|---|---|
| 1 | `harvest.py` | 多维筛选候选仓库 |
| 2 | `batch-build.py` | 建工程（content + film.js + 文案骨架） |
| 3 | `batch-deps.py` | 补 engine / recipe / assets / BGM |
| 4 | `batch-shot.py` | 截 GitHub 仓库页（Playwright） |
| 5 | `batch-tts3.py` | 合成配音（edge-tts，自动校准 17s） |
| 6 | `batch-render.py` | 渲染 + 混音 |
| 7 | `batch-copy.py` | 生成发布包（标题/正文/话题/封面） |
| 8 | `make-gallery.py` | 总览页 + 验收报告 |

---

## 四、筛选候选（运营视角）

```bash
python tools/harvest.py --min-stars 1000 --since 2026-10-01
```

硬门槛 `created:>2026-10-01 stars:>1000`，再按 5 个维度拆分：

- **热度**：不限话题
- **AI**：`topic:ai` / `topic:llm` / `topic:agent`
- **语言**：`language:Chinese` / `Python` / `TypeScript`
- **工具**：`topic:cli` / `topic:developer-tools`
- **Web**：`topic:web`

> ⚠️ GitHub Search **不支持** `a OR b` 混在 qualifier 里（会返回 422），必须拆成多次独立查询。

打分 = `stars + 维度覆盖数 × 800`，取前 N。

---

## 五、配音

```bash
python tools/batch-tts3.py --limit 100 --workers 5   # 推荐（自动校准时长）
python tools/legacy/batch-tts.py  --limit 100        # 旧版（文案偏短，会留静音），已归档到 legacy/
```

- 音色 `zh-CN-YunxiNeural`，起始 `--rate=+30% --pitch=+5Hz`
- 文案模板（4 句、约 130 字，数据驱动、不编造）：

  ```
  「<钩子>。<副标题>。
    <仓库名>，GitHub 上 <星数> 个 Star，<Fork> 个 Fork，<月> 月 <日> 号才上线。
    它是 <语言> 写的，不是概念，是 clone 下来就能跑的仓库。
    现在完全开源、本地就能部署，代码随便改。仓库名 <名>，GitHub 搜得到。」
  ```

> **关键约束**：配音时长必须覆盖片子时长（18 秒）。
>
> | 文案 | 时长 | 结果 |
> |---|---|---|
> | ~90 字（v1） | 9.1 秒 | ❌ 第 10 秒起完全无人声 |
> | ~180 字（v2） | 21–24 秒 | ❌ 超出画面，混音被截断 |
> | **~130 字（v3）** | **17.2–18.5 秒** | ✅ 实测 100/100 覆盖全片 |
>
> `batch-tts3.py` 会先合成一次，再按实测时长自动调 rate（超长 +2~60%，偏短降到 +18%），
> 保证每条贴在 17 秒左右。**跑完务必用 `check-voice.py` 复核**。

```bash
python tools/check-voice.py     # 把 18 秒切 9 段，任一段 < -30dB 即判断档
```

---

## 五之二、文案必须与解说同源（否则会「不对版」）

**踩过的坑**：`batch-copy.py` 和 TTS 是两套独立逻辑——

| 项 | 解说（观众听到） | 旧文案（发出去） |
|---|---|---|
| 标题 | 手机界最省的优化工具来了 | 5.5w★ 的开源神作：cleanyourtv |
| 数字 | 5.5 万 Star | 5.5w |
| 有而对方无 | 「不是概念，是 clone 下来就能跑的仓库」 | 「原文简介：…」「想看我拆哪一类…」 |

同一条视频两套话术，观众听着 A 看着 B。

**解法**：以 `vo1.srt`（配音字幕）为**唯一事实源**，反推文案。

```bash
python tools/legacy/copy-from-voice.py --limit 100   # 生成「解说即文案」的发布包
python tools/legacy/check-copy-sync.py               # 校验标题/副标题/正文与 srt 完全一致
```

规则：
- 标题 = 解说第 1 句（去句号）
- 副标题 = 解说第 2 句
- 正文 = **解说全文**（原样，不重写）+ 分隔线 + 补充信息
- 封面 = 标题 / 星数与月份 / 仓库名

校验输出 `解说/文案一致：100/100` 才算过。

---

## 六、配乐（两套，按平台规则选）

| 版本 | 文件 | 用途 |
|---|---|---|
| 带配乐 | `renders/final.mp4` | `tools/legacy/make-edm.py` **合成的 128BPM 鼓点**，工具自产、无第三方音乐素材，可直接发 |
| 留白 | `renders/final-blank.mp4` | 只有人声，音乐轨 −180dB，发布时挂平台曲库 |

```bash
python tools/legacy/make-edm.py audio/bgm/edm-cut.wav --bpm 128 --dur 18 --at 1.15
python tools/make-blanktrack.py --workers 8
```

> **别把"无版权"说成"整仓无版权"**：`audio/bgm/real/` 里那 5 首真实曲目是
> **Kevin MacLeod (incompetech.com)，CC BY 4.0，必须署名**（见该目录 `ATTRIBUTION.txt`）。
> 它们只用于 `tools/mix-real-demo.py` / `tools/phone-speaker-test.py` / `tools/compare-real-vs-synth.py`
> 这类对比测试，**不进交付成片**。一旦你要用真实曲目出片，署名行必须跟着文案走。
> 代码是 MIT，音频不是 MIT —— 仓库根 `NOTICE.md` 已分开声明。

**为什么要留白版**：抖音星图官方规则——只有站内「品牌精选」曲库免授权，站外内嵌火爆原曲属未授权，发布后有下架限流风险。
留白版让用户在 App 里挂曲，既用上平台热门 BGM，又不侵权。

配乐卡点：`offset = 首个镜头时刻 % 拍长`，保证重音落在切点上。

### 署名强制（自动，不靠人记）

```bash
python tools/bgm_attribution.py --report ../video-batch   # 全量看：哪些工程用了真实曲目
python tools/bgm_attribution.py --kind ../video-batch/<工程>   # 单个工程：real / synth / unknown
python tools/bgm_attribution.py --check out/发布包        # 缺署名即 exit 1
```

- `batch-copy.py` / `build-mobile-pack.py` 已内置：按工程判定 `real/synth/unknown`，自动把对应署名行写进文案；
- `build-mobile-pack.py` 遇到缺署名会**中断并 exit 1**，不会产出可直接发布的 txt；
- 判定为 `unknown` 的工程（识别不出配乐来源）一律按"必须人工核对"处理。


---

## 七、混音（别用 loudnorm）

```bash
python tools/mix-batch.py <工程目录>
```

三层电平：人声 +10dB（110–4500Hz 带通）｜BGM 0.20｜音效 0.07。
人声做侧链源压 BGM（`threshold 0.010 / ratio 12 / attack 4 / release 320`）。

> **坑**：`loudnorm` 会**重新平衡各层**，把刚调好的人声/音乐比例拉回去。
> 改成固定增益 + `alimiter` 峰值限制后才稳定。

实测目标：人声比纯音乐段高 **4–6 dB**。可用 `tools/legacy/levels2.py` 分频测量核对。

---

## 七之二、交付与发布（做完片子之后）

生成一堆 mp4 只是半成品，**交付物必须收敛到一个入口**，否则用的人永远找不到。

### 三条铁律（实战踩出来的）

1. **单一入口**：一个文件夹装下全部，名字以 `00-` 开头保证排序最前
2. **自解释命名**：`001-Gathin23-cleanyourtv-带配乐.mp4`，不看文档也知道是哪条、什么版本
3. **平铺**：层深 ≤ 2，不要 `repo/renders/final.mp4` 这种

### 交付目录结构

```bash
python tools/legacy/build-delivery.py     # 视频 + 文案 + 播放器收进 00-交付-xxx/
python tools/legacy/build-mobile-pack.py  # 手机发布包：mp4 + txt 成对，直接微信发手机
```

```
00-交付-100条视频/
├── ▶ 双击这里打开播放器.bat
├── ▶ 播放器.html
├── 说明-先看这个.md
├── videos/        200 个 mp4（硬链接，不占额外空间）
├── 文案/          100 个 md
└── 手机发布包/     mp4 + txt 成对（发抖音用这个）
```

视频用 **硬链接** 而不是复制：`os.link()`，同磁盘零额外占用。

### 手机发布包

```bash
python tools/legacy/build-mobile-pack.py
```

- 每条 `<编号>-<作者>-<仓库>.txt`：**正文即解说原文**，按句断行，整块粘贴到抖音描述框
- `全部文案-一次复制.txt`：100 条合集
- 传手机：微信「文件传输助手」，一次 3–5 条

### 发布前必查

```bash
python tools/legacy/check-subs-sync.py      # 画面字幕 = 解说（源数据比对）
python tools/legacy/check-sub-presence.py   # 逐条抽帧，确认字幕没丢
python tools/check-voice.py          # 0–18s 无静音断档
python tools/check-license.py        # 许可闸门：无许可仓库不放行
python tools/bgm_attribution.py --check out/发布包   # 配乐署名齐不齐
```

五条全绿再发。实测这套检查抓到过两条真 bug：长句超出卡片、交叠窗空帧。

### 内容风险自查

短视频平台对几类内容敏感，发布前先扫一遍仓库名：

| 类型 | 关键词 | 处理 |
|---|---|---|
| 成人 | nsfw / hentai / 18+ | 不发，或换项目 |
| 漏洞利用 | poc / exploit / shell | 换 |
| 破解 | crack / unlock / keygen | 换 |
| 去广告 | adblock / ad-cleaner | 换或改说法 |

`python tools/legacy/rebuild-slot.py --slot 7 --repo owner/safe-repo` 可以把某一条换成候选池里的安全项目，重新出片。

---

## 八、验收

```bash
python tools/verify-batch.py      # 规格 / 电平 / 素材 / 文案完整性
python tools/qc-frames.py         # 每条抽 4 帧，查黑屏与空卡
python tools/verify-candidates.py # 回查 GitHub 确认 created/star 合规
python tools/make-player.py       # 生成本地播放器（可点播、连播、看文案）
```

全部通过的标准：`OK=N / CHECK=0`，画面质检 `N/N`。

---

## 九、常见坑（都踩过）

| 症状 | 原因 | 解法 |
|---|---|---|
| GitHub Search 返回 422 | `OR` 混在 qualifier 里 | 拆成多次查询 |
| 渲染失败「页面没 READY」 | 英文简介里的 `'` 转义被吃掉 | 用 `_jsq()` 先转义反斜杠再转义单引号 |
| 并行渲染 180s 超时 | Windows `SO_REUSEADDR` 允许端口抢占 | `allow_reuse_address=False` + 3 次重试 |
| 混音人声被压回去 | `loudnorm` 重新平衡 | 换固定增益 + `alimiter` |
| subprocess 中文解码崩 | Windows 默认 GBK | `encoding='utf-8', errors='replace'` |
| 后半段没人声 | 配音写短了 | 目标 16–18 秒 / 130 字 |

---

## 十、合规与许可（对外交付 / 上架售卖必读）

这套工具处理的是**别人的开源项目**，成片要对外发布甚至售卖，就必须先把三件事做实。

### 1. 许可闸门（不出片前先过）

```bash
python tools/fetch-licenses.py        # 拉许可证进 video-batch/licenses.json（可续跑；有 GITHUB_TOKEN 更快）
python tools/check-license.py         # OK / REVIEW / BLOCK 三档
python tools/check-license.py --strict # copyleft 也算不放行
```

| 结论 | 含义 | 处理 |
|---|---|---|
| OK | MIT / Apache-2.0 / BSD / ISC / MPL / Unlicense / CC0 | 可出片 |
| REVIEW | GPL / AGPL / LGPL 或自定义许可 | 可出片，但**画面别整段搬 README 正文、图片、logo** |
| BLOCK | 无 LICENSE / 许可未知 / 拉取失败 | 不出片；确认风险后写进 `video-batch/licenses-allow.txt`（`owner/repo<TAB>理由`） |

`extract-content.mjs` 也会把许可写进 `content.json.license`，并支持 `--strict`（不宽松就 exit 3）。
**没有 LICENSE 的仓库 = 默认「保留所有权利」**，这是最容易被投诉的一类。

### 2. 截图里的第三方元素

开场证据卡用真实 GitHub 仓库页截图，里面有 GitHub 的界面商标、作者头像、项目 logo、README 正文。

- 别人的 logo / 头像 / README 图片 **不要整块保留**，统一降级为文字卡或做模糊；
- 只保留事实性信息：仓库名、star 数、语言、上线时间（这些可引用）；
- 商品页和样例片标注「截图仅作功能演示，版权归原作者」；
- **不要**说"官方""合作""授权"之类，容易和别人的服务混淆。

### 3. AI 生成标识

成片是合成配音 + 模板渲染，属 AI 生成内容。发布时：

- 画面固定角标标「AI 生成」，视频元数据里带生成标识；
- 发布文案里写一句 AI 辅助生成说明；
- 对外售卖"出片能力"（而不是只卖成品）时，另行评估备案义务。

### 4. 配音通道

`edge-tts` 属消费级边缘通道，**只适合自用/测试**。对外交付或售卖时换成有明确商用授权的 TTS，或让买方自备配音，并保留采购凭证。

### 5. 音视频/字体素材的许可边界

| 素材 | 许可 | 交付时要注意 |
|---|---|---|
| `audio/bgm/real/*.mp3` | Kevin MacLeod，CC BY 4.0 | 用就得署名；不进交付成片 |
| `tools/legacy/make-edm.py` 合成鼓点 | 工具自产 | 可自由使用 |
| `engine/` 下 Noto / Lora / JetBrainsMono 等字体 | OFL | 分发时保留 `OFL-*.txt` |
| `examples/samples/*.mp4` | 自制演示 | 对外展示时注明是演示 |

仓库根 `NOTICE.md` 已把"代码 MIT / 音频 CC BY / 字体 OFL"分开写清，别再用"整仓 MIT"对外表述。

---

## 十一、目录

```
skills/github-to-video/SKILL.md   本文件
tools/                            流水线脚本
engine/                           vk 渲染引擎（每帧是 t 的纯函数）
examples/samples/                 样例成片
docs/                             详细文档
```
