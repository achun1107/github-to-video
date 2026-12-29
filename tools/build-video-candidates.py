# -*- coding: utf-8 -*-
"""把视频里那 10 个 GitHub 周榜仓库，核对成 candidates.json 可用的结构。

  python tools/build-video-candidates.py

输入：下面 REPOS 里的「仓库名 → GitHub 搜索关键词」映射（人工从视频画面抄录）。
输出：data/candidates-video.json，结构和 harvest.py 的 candidates.json 一致，
可以直接喂给 batch-build.py / make-video.mjs。

为什么人工映射而不是自动从视频 OCR：录屏里的字有压缩伪影，OCR 出的仓库名
可能有 1-2 个字符错（比如 skills / Anthropic 插件这种模糊条目），错一个字符
就会 clone 失败或抓错仓库。人工核对一遍，结果可靠得多。
"""
import json
import time
import sys
import urllib.parse
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
OUT = SRC / 'data' / 'candidates-video.json'

# 视频里出现的 10 行，按画面顺序。value 是 GitHub Search 查询（in:name 限定仓库名）。
REPOS = [
    # 视频里写的是「REA · 26.9 万★ · 逆向任何 App」。搜索 "rea in:name reverse"
    # 会命中的一个 2.7k★ 旧书单，不是这个；实际的 REA 是 morluto/rea（51.5万★，
    # "Reverse engineer anything, Reimagine everything"），锁定 owner+repo 直取。
    ('REA', 'repo:morluto/rea'),
    ('skills', 'skills in:name claude stars:>10000'),
    ('diagram-design', 'diagram-design in:name'),
    ('OpenMontage', 'OpenMontage in:name'),
    ('claude-mem', 'claude-mem in:name'),
    ('free-claude-code', 'free-claude-code in:name'),
    # 视频里的「Anthropic 插件」对应 anthropics 官方插件目录（5.1万★），不是第三方 fork。
    ('Anthropic 插件', 'repo:anthropics/claude-plugins-official'),
    ('AirLLM', 'airllm in:name'),
    ('text-to-cad', 'text-to-cad in:name'),
    ('OpenSRE', 'opensre in:name'),
]


def search(q):
    url = ('https://api.github.com/search/repositories?q=' + urllib.parse.quote(q, safe=':')
           + '&sort=stars&order=desc&per_page=1')
    req = urllib.request.Request(url, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'github-to-video',
    })
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 403 and attempt < 2:
                wait = 22 * (attempt + 1)
                print(f'         rate-limited, wait {wait}s')
                time.sleep(wait)
                continue
            raise
    raise RuntimeError(f'unreachable: {q}')


def main():
    rows = []
    for label, q in REPOS:
        try:
            d = search(q)
            if not d.get('items'):
                print(f'[miss] {label}: 0 results for {q!r}')
                continue
            r = d['items'][0]
            rows.append({
                'full_name': r['full_name'],
                'url': r['html_url'],
                'stars': r['stargazers_count'],
                'forks': r['forks_count'],
                'created': r['created_at'][:10],
                'pushed': r['pushed_at'][:10],
                'lang': r.get('language') or '',
                'desc': (r.get('description') or '').strip(),
                'topics': r.get('topics', []),
                'dims': ['video-ranked'],
                'score': r['stargazers_count'],
                'matched_by': label,
            })
            print(f'[ok]   {label:18s} -> {r["full_name"]:42s} {r["stargazers_count"]:>9,} stars')
        except Exception as e:
            print(f'[err]  {label}: {e}')
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\n{len(rows)} / {len(REPOS)} 写入 {OUT}')
    return 0 if len(rows) == len(REPOS) else 1


if __name__ == '__main__':
    sys.exit(main())
