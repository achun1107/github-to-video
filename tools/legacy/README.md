# legacy/

已归档的旧脚本。单条路径和批量路径都不再依赖这些文件；它们仅作为工具演进的历史保留，
如果要用，路径是 `tools/legacy/<脚本名>`。主流水线见 [../README.md](../README.md)。

| 类别 | 脚本 |
|---|---|
| 旧版配音 | `batch-tts.py`（文案偏短、会留静音）、`batch-tts2.py` |
| 旧版配乐合成 | `make-edm.py`、`make-edm2.py`、`cut-music.py`、`cut-real-bgm.py` |
| 旧版混音 | `remix-all.py`、`isolate-bgm.py`、`ab-bgm.py` |
| 旧版文案/交付 | `copy-from-voice.py`、`check-copy-sync.py`、`build-delivery.py`、`build-mobile-pack.py`、`inject-attribution.py`、`export-urls.py` |
| 旧版校验 | `check-sub-presence.py`、`check-subs-sync.py`、`check-delivery-sync.py`、`verify-bgm-mix.py`、`levels2.py`、`rebuild-slot.py` |
| 其它一次性分析 | `analyze-bgm.py`、`analyze-music.py`、`assign-bgm.py`、`clean-temp.py`、`douyin-list-streams.py`、`douyin-streams.py`、`get-real-bgm.py`、`film-template.js` |

主流水线仍在 `tools/`：`make-video.mjs`（单条）、`batch-all.py`（批量）、
`mix.py` / `publish-kit.py` / `cleanup.py` / `console.py` / `batch-tts3.py` 等。
