# -*- coding: utf-8 -*-
"""清理工程中间产物：磁盘占用的真正大头不是成片，是克隆的仓库和混音中间件。

  python tools/cleanup.py --root D:\\DSH\\achun            # 只看能省多少（默认 dry-run）
  python tools/cleanup.py --root D:\\DSH\\achun --apply    # 真删
  python tools/cleanup.py --root D:\\DSH\\achun --apply --deep   # 连 raw.mp4/score.wav 一起删
  python tools/cleanup.py --proj D:\\DSH\\achun\\gtv-ops3 --apply

分三级，默认只动最安全的一级：
  一级（--apply）：删 _repos/（浅克隆的仓库，随时能重新 clone）。
  二级（--apply --deep）：再删 renders/raw.mp4 + audio/score.wav。
      注意：这两个是重混音（mix.py / remix-fast.py / make-blanktrack.py）的输入，
      删了就不能再改电平重出一版，只能重新渲染。发布前确认不再改再 --deep。
  永远不删：renders/final.mp4、final-blank.mp4、publish/、assets/、meta.json、
      content.json、film.js、recipe.js、audio/vo*.mp3 + vo*.srt（配音是花钱/花时间生成的）。

engine/ 是指向仓库根的 junction，不算工程体积，也不会被删。
"""
import argparse
import json
import sys
from pathlib import Path

KEEP = {
    "renders/final.mp4", "renders/final-blank.mp4",
    "meta.json", "content.json", "content.js", "film.js", "recipe.js", "index.html",
}
DEEP = ["renders/raw.mp4", "audio/score.wav"]


def dir_size(p: Path) -> int:
    total = 0
    try:
        for f in p.rglob("*"):
            try:
                if f.is_file() and not f.is_symlink():
                    total += f.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


def scan(proj: Path):
    """返回 (一级可删列表, 二级可删列表)。engine 是 junction，跳过。"""
    lvl1, lvl2 = [], []
    repos = proj / "_repos"
    if repos.is_dir() and not repos.is_symlink():
        lvl1.append((repos, dir_size(repos)))
    for rel in DEEP:
        f = proj / rel
        if f.is_file() and not f.is_symlink():
            try:
                lvl2.append((f, f.stat().st_size))
            except OSError:
                pass
    return lvl1, lvl2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", help="工程根目录（扫其下一级子目录）")
    ap.add_argument("--proj", help="只处理这一个工程目录")
    ap.add_argument("--apply", action="store_true", help="真删（默认只报告）")
    ap.add_argument("--deep", action="store_true", help="连 raw.mp4 / score.wav 一起删")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    if args.proj:
        projects = [Path(args.proj).expanduser().resolve()]
    elif args.root:
        root = Path(args.root).expanduser().resolve()
        if not root.is_dir():
            sys.exit(f"目录不存在：{root}")
        projects = [d for d in sorted(root.iterdir())
                    if d.is_dir() and (d / "content.json").exists()]
    else:
        sys.exit("需要 --root 或 --proj")

    rows, save1, save2 = [], 0, 0
    for p in projects:
        if not p.is_dir():
            continue
        lvl1, lvl2 = scan(p)
        s1 = sum(sz for _, sz in lvl1)
        s2 = sum(sz for _, sz in lvl2)
        save1 += s1
        save2 += s2
        rows.append({"proj": str(p), "lvl1": s1, "lvl2": s2,
                     "items": [str(x[0]) for x in lvl1] + [str(x[0]) for x in lvl2]})
        if args.apply:
            for target, _ in lvl1:
                _rm(target)
            if args.deep:
                for target, _ in lvl2:
                    _rm(target)

    if args.json:
        print(json.dumps({"projects": rows, "save_lvl1": save1, "save_lvl2": save2,
                          "applied": args.apply, "deep": args.deep},
                         ensure_ascii=False, indent=2))
        return

    print(f"工程数 {len(rows)}")
    for r in rows:
        if r["lvl1"] or r["lvl2"]:
            print(f"  {Path(r['proj']).name:28s} 一级 {r['lvl1']/1e6:7.1f} MB  "
                  f"二级 {r['lvl2']/1e6:6.1f} MB")
    print(f"\n一级可省 {_mb(save1)}（_repos 浅克隆，可随时重新 clone）")
    print(f"二级可省 {_mb(save2)}（raw.mp4 + score.wav，删了就不能重混音）")
    if not args.apply:
        print("\n这是 dry-run。确认后加 --apply 执行；要连二级一起删加 --deep。")
    else:
        print(f"\n已删除{'一+二级' if args.deep else '一级'}，共省 {_mb(save1 + (save2 if args.deep else 0))}")


def _mb(n: int) -> str:
    return f"{n/1e6:.1f} MB" if n < 1e9 else f"{n/1e9:.2f} GB"


def _rm(target: Path):
    """只删工程目录内的路径，且绝不动 engine/ junction。"""
    try:
        resolved = target.resolve()
    except OSError:
        return
    if "engine" in resolved.parts:
        return
    if target.is_symlink():
        return
    try:
        if target.is_dir():
            for f in sorted(target.rglob("*"), reverse=True):
                if f.is_file() or f.is_symlink():
                    f.unlink(missing_ok=True)
            for d in sorted((x for x in target.rglob("*") if x.is_dir()), reverse=True):
                d.rmdir()
            target.rmdir()
        elif target.is_file():
            target.unlink(missing_ok=True)
    except OSError as e:
        print(f"  [跳过] {target}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
