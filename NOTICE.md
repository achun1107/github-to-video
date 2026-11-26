# NOTICE — 许可与素材来源

本仓库**不是整仓单一许可**。不同的东西适用不同的条款，对外交付/售卖前请按下面分开理解。

## 1. 代码：MIT

`LICENSE` 里的 MIT 许可，覆盖：`tools/`、`engine/`、`skills/`、文档脚本等本仓库作者原创的代码与文字。

## 2. 音频：分开看

| 路径 | 来源 | 许可 | 使用要求 |
|---|---|---|---|
| `audio/bgm/real/*.mp3` | Kevin MacLeod (incompetech.com) | **CC BY 4.0** | 使用时**必须署名**（见 `audio/bgm/real/ATTRIBUTION.txt`），不适用 MIT |
| `tools/make-edm.py` 生成的鼓点 | 本工具合成 | 随本仓库 MIT | 无第三方权利，可自由使用 |

交付成片默认用的是**合成鼓点**（`final.mp4`），不带任何第三方音乐素材。
一旦改用 `audio/bgm/real/` 里的真实曲目，署名行必须跟着文案/简介走：

```
Music: Kevin MacLeod (incompetech.com) — Licensed under Creative Commons:
By Attribution 4.0 International (CC BY 4.0) https://creativecommons.org/licenses/by/4.0/
```

`tools/bgm_attribution.py` 会自动判定并注入这一行；`build-mobile-pack.py` 缺署名会直接中断。

## 3. 字体：OFL

`engine/fonts/` 下的 Noto Sans/Serif SC、Lora、Cormorant Garamond、Courier Prime、JetBrains Mono
均按 SIL Open Font License 1.1 分发，各自许可原文见同目录 `OFL-*.txt`。
**再分发时请一并保留这些 OFL 文件**，不要单独摘出字体文件对外发放。

## 4. 样例片与截图

`examples/samples/*.mp4` 是本工具生成的演示片，其中出现的 GitHub 仓库页面截图、项目名、
作者头像、项目 logo，**版权与商标权归各自所有者**，仅作功能演示之用，不构成任何授权、
合作或背书关系。

## 5. 被拍摄项目的内容

本工具会把第三方开源项目的公开信息（仓库名、简介、star 数、语言、上线时间）转成短视频。
对这些项目的正文、图片、logo 的复制程度受各自许可证约束：

- 有宽松许可（MIT / Apache-2.0 / BSD / ISC 等）：可引用关键信息；
- copyleft：可引用，但不要整段搬运正文与图片；
- **无 LICENSE**：默认「保留所有权利」，不出片，除非人工确认。

发布前跑：

```bash
python tools/fetch-licenses.py
python tools/check-license.py
```

## 6. 免责

本仓库作者不对使用者将其用于任何具体场景的合规性作出保证。对外发布、售卖、二次分发前，
请自行核对上述各项许可与所在地法律要求。
