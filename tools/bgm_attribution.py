# -*- coding: utf-8 -*-
"""配乐来源识别 + 署名强制注入（合规闸门）。

背景：本工具链有两条配乐路径
  1) tools/legacy/make-edm.py → 合成鼓点（自产，无第三方音乐素材）
  2) audio/bgm/real/*.mp3 → Kevin MacLeod / incompetech，CC BY 4.0，**发布必须带署名**
混用而不署名 = 违反 CC BY 4.0，属于侵权 + 虚假宣传，风险落在发布者头上。

用法：
  python tools/bgm_attribution.py --check <发布包目录>      # 缺署名直接 exit 1
  python tools/bgm_attribution.py --kind <工程目录>         # 打印该工程配乐类型
  python tools/bgm_attribution.py --report <video-batch>    # 全量统计真实曲目使用情况

在代码里用：
  from bgm_attribution import kind_of_project, line_for, ensure_line, AttributionMissing
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# ── 署名文本（照 ATTRIBUTION.txt 原样，改动前先核对许可要求） ──
REAL_ATTRIBUTION = (
    'Music: Kevin MacLeod (incompetech.com) — '
    'Licensed under Creative Commons: By Attribution 4.0 International (CC BY 4.0) '
    'https://creativecommons.org/licenses/by/4.0/'
)
SYNTH_ATTRIBUTION = '配乐：本工具合成鼓点（128 BPM，工具自产，无第三方音乐素材）'
UNKNOWN_ATTRIBUTION = '配乐来源未标注：发布前必须人工核对并补齐署名'

# 判定用的特征：真实曲目被剪进工程后通常留下这些文件名
REAL_PAT = re.compile(r'^(real|bgm-real|real-bgm|km-|incompetech)', re.I)
SYNTH_PAT = re.compile(r'^(edm-cut|bed_edm|synth|drum)', re.I)
AUDIO_EXT = {'.wav', '.mp3', '.m4a', '.aac', '.flac'}


class AttributionMissing(RuntimeError):
    """工程用了真实曲目，但文案里没有署名。"""


def kind_of_project(project_dir: Path) -> str:
    """返回 'real' | 'synth' | 'unknown'。

    判定顺序：先看有没有真实曲目痕迹（工程内音频文件 / music.json 标注），
    再看有没有合成鼓点痕迹。两者都有时按 real 处理（保守，宁可多写署名）。
    """
    project_dir = Path(project_dir)
    if not project_dir.exists():
        return 'unknown'

    # 显式标注优先级最高
    meta = project_dir / 'music.json'
    if meta.exists():
        try:
            import json
            src = str(json.loads(meta.read_text(encoding='utf-8')).get('source', '')).lower()
            if src in ('real', 'synth'):
                return src
        except Exception:
            pass

    has_real = has_synth = False
    for p in project_dir.rglob('*'):
        if p.is_file() and p.suffix.lower() in AUDIO_EXT:
            name = p.name.lower()
            if REAL_PAT.search(name):
                has_real = True
            elif SYNTH_PAT.search(name):
                has_synth = True
    if has_real:
        return 'real'
    if has_synth:
        return 'synth'
    return 'unknown'


def line_for(kind: str) -> str:
    return {'real': REAL_ATTRIBUTION, 'synth': SYNTH_ATTRIBUTION}.get(kind, UNKNOWN_ATTRIBUTION)


def needs_attribution(kind: str) -> bool:
    """real 必须署名；unknown 视为必须人工确认；synth 无需署名但建议标注。"""
    return kind in ('real', 'unknown')


def ensure_line(text: str, kind: str) -> str:
    """把署名行补到文案末尾；已存在则原样返回。"""
    target = line_for(kind)
    if target in text:
        return text
    # 已经有第三方署名（避免重复或漏加另一种）
    if 'Creative Commons' in text or 'incompetech' in text:
        return text
    return text.rstrip() + '\n\n' + target + '\n'


def check_text(text: str, kind: str, where: str = '') -> None:
    if not needs_attribution(kind):
        return
    if kind == 'real' and REAL_ATTRIBUTION in text:
        return
    if kind == 'unknown' and (REAL_ATTRIBUTION in text or UNKNOWN_ATTRIBUTION in text):
        return
    raise AttributionMissing(f'{where or "<text>"}: 配乐类型={kind}，文案缺少署名行')


def check_delivery(root: Path, project_root: Path | None = None) -> list[str]:
    """扫一个发布包目录下的 .md / .txt，逐个核对署名。返回问题列表（空=通过）。"""
    root = Path(root)
    problems: list[str] = []
    if not root.exists():
        return [f'目录不存在: {root}']
    if project_root is None:
        # 工具链布局：<repo>/tools/bgm_attribution.py → <repo>/../video-batch
        cand = Path(__file__).resolve().parent.parent.parent / 'video-batch'
        project_root = cand if cand.exists() else None

    dirs = [d for d in project_root.iterdir() if d.is_dir()] if project_root else []
    aggregate_kw = ('发布包-', '全部文案', '清单', '合集')

    for f in sorted(root.rglob('*')):
        if not f.is_file() or f.suffix.lower() not in ('.md', '.txt'):
            continue
        text = f.read_text(encoding='utf-8', errors='replace')
        is_aggregate = any(k in f.name for k in aggregate_kw)

        if is_aggregate:
            # 合集：每条形如「NNN 仓库名」的段落各带署名，整体只要出现过署名即视为已覆盖
            if REAL_ATTRIBUTION in text or SYNTH_ATTRIBUTION in text:
                continue
            problems.append(f'{f.relative_to(root)}  (合集，全文无任何署名行)')
            continue

        # 单条：按工程判定类型
        slug = re.sub(r'^\d{3}-', '', f.stem).lower()
        kind = 'unknown'
        for d in dirs:
            if d.name.lower() in slug:
                kind = kind_of_project(d)
                break
        if kind != 'unknown' and line_for(kind) in text:
            continue
        if kind == 'unknown' and (REAL_ATTRIBUTION in text or SYNTH_ATTRIBUTION in text
                                  or UNKNOWN_ATTRIBUTION in text):
            continue
        problems.append(f'{f.relative_to(root)}  (kind={kind})')
    return problems


def report(batch_root: Path) -> dict:
    batch_root = Path(batch_root)
    stat = {'real': [], 'synth': [], 'unknown': []}
    for d in sorted(batch_root.iterdir()):
        if d.is_dir():
            stat[kind_of_project(d)].append(d.name)
    return stat


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] in ('-h', '--help'):
        print(__doc__)
        return 0

    cmd = args[0]
    target = Path(args[1]) if len(args) > 1 else Path('.')

    if cmd == '--kind':
        print(kind_of_project(target))
        return 0

    if cmd == '--report':
        stat = report(target)
        for k in ('real', 'synth', 'unknown'):
            print(f'{k}: {len(stat[k])} 个工程')
            for name in stat[k][:10]:
                print(f'  - {name}')
            if len(stat[k]) > 10:
                print(f'  ... 还有 {len(stat[k]) - 10} 个')
        if stat['real']:
            print('\n⚠️  有工程用了真实曲目，这些工程的文案必须带 CC BY 4.0 署名。')
        return 0

    if cmd == '--check':
        # 约定：工程在 <repo>/../video-batch（未显式给时按脚本位置推断）
        project_root = None
        for cand in (target.parent / 'video-batch',
                     target.parent.parent / 'video-batch',
                     Path(__file__).resolve().parent.parent.parent / 'video-batch'):
            if cand.exists():
                project_root = cand
                break
        problems = check_delivery(target, project_root)
        if problems:
            print(f'❌ 署名校验失败：{len(problems)} 个文案缺署名')
            for p in problems[:50]:
                print('  - ' + p)
            if len(problems) > 50:
                print(f'  ... 还有 {len(problems) - 50} 个')
            return 1
        print(f'✅ 署名校验通过：{target}')
        return 0

    print(f'未知命令: {cmd}')
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
