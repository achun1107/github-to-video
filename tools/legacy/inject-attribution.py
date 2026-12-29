# -*- coding: utf-8 -*-
"""在不改动文案正文的前提下，给已有发布件补配乐署名行（幂等）。

比重新生成更安全：交付文案常被人工润色过，重跑 batch-copy 会把润色覆盖掉。
这个脚本只做"追加一行"，且已有署名的不重复加。

  python tools/inject-attribution.py "..\00-交付-100条视频\手机发布包" --kind synth
  python tools/inject-attribution.py "..\00-交付-100条视频\文案"        --auto
  python tools/inject-attribution.py <目录> --auto --dry-run

--kind synth|real  统一按指定类型注入
--auto             逐文件按同目录/工程名推断（找不到工程则按 unknown 处理，会提示）
--dry-run          只看会改哪些文件
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bgm_attribution import (  # noqa: E402
    REAL_ATTRIBUTION, SYNTH_ATTRIBUTION, UNKNOWN_ATTRIBUTION,
    kind_of_project, line_for,
)

AGGREGATE_KW = ('全部文案', '发布包-', '清单')
MARKERS = ('Creative Commons', 'incompetech', SYNTH_ATTRIBUTION[:8], UNKNOWN_ATTRIBUTION[:8])


def has_attribution(text: str) -> bool:
    return any(m in text for m in MARKERS)


def inject(path: Path, kind: str) -> bool:
    text = path.read_text(encoding='utf-8')
    if has_attribution(text):
        return False
    line = line_for(kind)
    if path.suffix.lower() == '.md':
        # md 里插在正文段之后、下一个二级标题之前更像原结构；简单起见追加到文件尾
        new = text.rstrip() + f'\n\n{line}\n'
    else:
        new = text.rstrip() + f'\n{line}\n'
    path.write_text(new, encoding='utf-8')
    return True


def main() -> int:
    args = [a for a in sys.argv[1:]]
    if not args:
        print(__doc__)
        return 2
    root = Path(args[0])
    kind_arg = None
    if '--kind' in args:
        kind_arg = args[args.index('--kind') + 1]
    auto = '--auto' in args
    dry = '--dry-run' in args

    if not root.exists():
        print(f'目录不存在: {root}')
        return 2

    # 推断工程目录：<repo>/../video-batch
    project_root = None
    for cand in (Path(__file__).resolve().parent.parent.parent / 'video-batch',):
        if cand.exists():
            project_root = cand
    dirs = [d for d in project_root.iterdir() if d.is_dir()] if project_root else []

    changed, skipped, unknown = [], 0, []
    for f in sorted(root.rglob('*')):
        if not f.is_file() or f.suffix.lower() not in ('.md', '.txt'):
            continue
        if any(k in f.name for k in AGGREGATE_KW):
            skipped += 1          # 合集不逐条注入，避免结构被打乱
            continue
        kind = kind_arg
        if not kind and auto:
            slug = re.sub(r'^\d{3}-', '', f.stem).lower()
            kind = 'unknown'
            for d in dirs:
                dn = d.name.lower()
                # 文案文件名可能只有仓库名（001-cleanyourtv.md），工程目录带 owner（gathin23-cleanyourtv）
                if dn in slug or slug in dn:
                    kind = kind_of_project(d)
                    break
        kind = kind or 'unknown'
        if dry:
            changed.append(f'{f.name} -> {kind}')
            if kind == 'unknown':
                unknown.append(f.name)
            continue
        if inject(f, kind):
            changed.append(f'{f.name} -> {kind}')
            if kind == 'unknown':
                unknown.append(f.name)

    print(f'{"(dry-run) " if dry else ""}处理 {len(changed)} 个文件，跳过合集 {skipped} 个')
    for c in changed[:10]:
        print('  + ' + c)
    if len(changed) > 10:
        print(f'  ... 还有 {len(changed) - 10} 个')
    if unknown:
        print(f'⚠️  {len(unknown)} 个文件按 unknown 处理（配乐来源未识别），已注入"需人工核对"提示：')
        for u in unknown[:5]:
            print('  ? ' + u)
    return 0


if __name__ == '__main__':
    sys.exit(main())
