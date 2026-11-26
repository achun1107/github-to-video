# -*- coding: utf-8 -*-
"""发布前许可闸门：判定每个工程能不能出片对外发布。

  python tools/check-license.py                 # 出报告；有 BLOCK 则 exit 1
  python tools/check-license.py --strict        # copyleft / 未知 也算不放行
  python tools/check-license.py --allow-file X  # 指定白名单（默认 video-batch/licenses-allow.txt）

判定来源（按优先级）：
  1) video-batch/<工程>/content.json 的 license 字段（新版 extract-content.mjs 写入）
  2) video-batch/licenses.json       缓存（tools/fetch-licenses.py 抓取）
  3) 本地克隆 _repos/<name> 的 LICENSE / COPYING

结论：
  OK        许可宽松（MIT/Apache/BSD/ISC/MPL/Unlicense/CC0…）→ 可出片
  REVIEW    copyleft 或自定义许可 → 可出片，但画面别整段搬 README/图片，需人工过一眼
  BLOCK     无许可 / 许可未知 / 拉取失败 → 不出片，进白名单需写理由

白名单文件格式（每行）：  owner/repo<TAB>理由
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BATCH = ROOT.parent / 'video-batch'
CACHE = BATCH / 'licenses.json'
DEFAULT_ALLOW = BATCH / 'licenses-allow.txt'

PERMISSIVE = {
    'MIT', 'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'ISC', 'MPL-2.0',
    'Unlicense', 'CC0-1.0', '0BSD', 'BSL-1.0', 'Zlib',
}

LIC_LOCAL = [
    'LICENSE', 'LICENSE.md', 'LICENSE.txt', 'LICENSE.rst', 'COPYING',
    'COPYING.md', 'LICENSE-MIT', 'LICENSE-APACHE', 'LICENCE', 'UNLICENSE',
]


def classify(text: str) -> str:
    if re.search(r'GNU AFFERO GENERAL PUBLIC LICENSE', text, re.I):
        return 'AGPL-3.0'
    if re.search(r'GNU LESSER GENERAL PUBLIC LICENSE', text, re.I):
        return 'LGPL-3.0'
    if re.search(r'GNU GENERAL PUBLIC LICENSE', text, re.I):
        return 'GPL-2.0' if re.search(r'Version 2', text, re.I) else 'GPL-3.0'
    if re.search(r'Apache License[\s,]*Version 2\.0', text, re.I):
        return 'Apache-2.0'
    if re.search(r'Mozilla Public License', text, re.I):
        return 'MPL-2.0'
    if re.search(r'Permission is hereby granted, free of charge', text, re.I):
        return 'MIT'
    if re.search(r'Redistribution and use in source and binary forms', text, re.I):
        return 'BSD-3-Clause' if re.search(r'Neither the name|names of its contributors', text, re.I) else 'BSD-2-Clause'
    if re.search(r'Permission to use, copy, modify, and/?or distribute', text, re.I):
        return 'ISC'
    if re.search(r'This is free and unencumbered software released into the public domain', text, re.I):
        return 'Unlicense'
    if re.search(r'CC0 1\.0 Universal', text, re.I):
        return 'CC0-1.0'
    if re.search(r'Boost Software License', text, re.I):
        return 'BSL-1.0'
    return 'NOASSERTION'


def load_allow(path: Path) -> dict:
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        parts = re.split(r'\t+|\s{2,}', line, maxsplit=1)
        out[parts[0].strip().lower()] = parts[1].strip() if len(parts) > 1 else ''
    return out


def licence_for(project_dir: Path, repo: str, cache: dict) -> tuple[str, str]:
    """返回 (spdx, 来源说明)"""
    cj = project_dir / 'content.json'
    if cj.exists():
        try:
            lic = json.loads(cj.read_text(encoding='utf-8')).get('license')
            if isinstance(lic, dict) and lic.get('spdx'):
                return lic['spdx'], 'content.json'
        except Exception:
            pass

    if repo in cache:
        spdx = str(cache[repo].get('spdx') or '')
        if spdx and not spdx.startswith('ERROR'):
            return spdx, 'licenses.json'
        if spdx.startswith('ERROR'):
            return 'UNKNOWN', 'licenses.json(拉取失败)'

    name = repo.split('/')[-1]
    for cand in (ROOT.parent / '_repos' / name, ROOT.parent / '_repos' / repo.replace('/', '-')):
        if not cand.exists():
            continue
        for f in LIC_LOCAL:
            p = cand / f
            if p.exists():
                return classify(p.read_text(encoding='utf-8', errors='replace')), f'_repos/{cand.name}'
        return 'NONE', f'_repos/{cand.name}(无许可文件)'

    return 'UNKNOWN', '无数据'


def verdict(spdx: str, strict: bool) -> tuple[str, str]:
    """返回 (结论, 说明)"""
    s = (spdx or '').upper()
    if spdx in PERMISSIVE:
        return 'OK', ''
    if s in ('NONE', 'UNKNOWN'):
        return 'BLOCK', '无许可文件 / 无数据 —— 默认保留所有权利'
    if s in ('NOASSERTION', 'ERROR') or s.startswith('ERROR'):
        return 'BLOCK', '许可无法识别或拉取失败'

    # CC 系列：NC（禁商用）与 ND（禁演绎）在售卖/改编场景直接不放行
    if s.startswith('CC-BY-NC') or '-NC-' in s:
        return 'BLOCK', 'CC 非商用条款 —— 上架售卖属商用，不可用'
    if s.startswith('CC-BY-ND') or '-ND-' in s:
        return 'BLOCK', 'CC 禁止演绎 —— 改写成片属演绎，不可用'
    if s.startswith('CC-BY-SA'):
        return 'REVIEW', 'CC 署名 + 相同方式共享 —— 需署名，且改编成果需按 SA 发布'
    if s.startswith('CC-BY'):
        return 'REVIEW', 'CC 署名 —— 使用需完整署名'

    # GPL / AGPL / LGPL / 其它 copyleft 或自定义
    if strict:
        return 'BLOCK', f'{spdx} —— strict 模式不放行非宽松许可'
    return 'REVIEW', f'{spdx} —— 可出片，但画面别整段搬 README/图片/logo'


def main() -> int:
    strict = '--strict' in sys.argv
    allow_path = DEFAULT_ALLOW
    if '--allow-file' in sys.argv:
        allow_path = Path(sys.argv[sys.argv.index('--allow-file') + 1])
    allow = load_allow(allow_path)

    idx_path = BATCH / 'index.json'
    if not idx_path.exists():
        print(f'找不到 {idx_path}')
        return 2
    idx = json.loads(idx_path.read_text(encoding='utf-8'))
    cache = json.loads(CACHE.read_text(encoding='utf-8')) if CACHE.exists() else {}

    rows, blocks = [], []
    for it in idx:
        repo, d = it['repo'], it['dir']
        spdx, src = licence_for(BATCH / d, repo, cache)
        v, note = verdict(spdx, strict)
        if v == 'BLOCK' and repo.lower() in allow:
            v = 'ALLOWED'
            src += f' | 白名单: {allow[repo.lower()] or "(未写理由)"}'
        if note:
            src += f' | {note}'
        rows.append((v, repo, spdx, src, d))
        if v in ('BLOCK',):
            blocks.append(rows[-1])

    order = {'BLOCK': 0, 'REVIEW': 1, 'ALLOWED': 2, 'OK': 3}
    rows.sort(key=lambda r: (order.get(r[0], 9), r[1].lower()))
    for v, repo, spdx, src, d in rows:
        mark = {'OK': '✅', 'REVIEW': '⚠️ ', 'ALLOWED': '🟡', 'BLOCK': '❌'}[v]
        print(f'{mark} {v:<8} {repo:<42} {spdx:<14} {src}')

    n = {k: sum(1 for r in rows if r[0] == k) for k in order}
    print(f"\n合计 {len(rows)} 个工程：OK {n['OK']} / REVIEW {n['REVIEW']} / "
          f"ALLOWED {n['ALLOWED']} / BLOCK {n['BLOCK']}")

    if blocks:
        print('\n❌ 以下仓库不出片（无许可 / 许可未知 / 拉取失败）：')
        for _, repo, spdx, src, d in blocks:
            print(f'  - {repo}  [{spdx}] {src}')
        print(f'\n处理方式：拉许可缓存 `python tools/fetch-licenses.py`；'
              f'或确认无风险后写进白名单 {allow_path}（格式：owner/repo<TAB>理由）')
        return 1
    print('\n✅ 许可闸门通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
