# -*- coding: utf-8 -*-
"""把一批仓库的许可证拉下来，缓存到 video-batch/licenses.json（可续跑）。

  python tools/fetch-licenses.py                 # 补齐缓存里缺的
  python tools/fetch-licenses.py --limit 20      # 只处理前 20 个（省配额）
  python tools/fetch-licenses.py --refresh       # 全部重拉

认证：读环境变量 GITHUB_TOKEN（不要写进代码/配置/日志）。
未认证时 GitHub 限流 60 次/小时，脚本会自动等待并在缓存里续跑。
失败不抛异常，只记录 'ERROR:*'，由 check-license.py 决定是否放行。
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BATCH = ROOT.parent / 'video-batch'
INDEX = BATCH / 'index.json'
CACHE = BATCH / 'licenses.json'
UA = 'github-to-video-license-fetcher/1.0'


def load_cache() -> dict:
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text(encoding='utf-8'))
        except Exception:
            return {}
    return {}


def save_cache(data: dict) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')


def fetch_one(repo: str, token: str | None) -> dict:
    url = f'https://api.github.com/repos/{repo}'
    req = urllib.request.Request(url, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': UA,
        **({'Authorization': f'Bearer {token}'} if token else {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.loads(r.read().decode('utf-8'))
            lic = body.get('license') or {}
            return {
                'spdx': (lic.get('spdx_id') or 'NOASSERTION'),
                'name': lic.get('name') or '',
                'html_url': body.get('html_url', ''),
                'archived': bool(body.get('archived')),
                'pushed_at': body.get('pushed_at') or '',
                'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
            }
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {'spdx': 'NONE', 'name': '', 'note': 'repo 不存在或已私有',
                    'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
        if e.code in (403, 429):
            reset = e.headers.get('X-RateLimit-Reset')
            return {'spdx': 'ERROR:RATE_LIMIT', 'reset': reset,
                    'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
        return {'spdx': f'ERROR:HTTP_{e.code}', 'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
    except Exception as e:  # 网络问题
        return {'spdx': f'ERROR:{type(e).__name__}', 'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%S')}


def main() -> int:
    idx = json.loads(INDEX.read_text(encoding='utf-8'))
    repos = [it['repo'] for it in idx]
    cache = load_cache()
    token = os.environ.get('GITHUB_TOKEN')
    refresh = '--refresh' in sys.argv
    limit = None
    if '--limit' in sys.argv:
        limit = int(sys.argv[sys.argv.index('--limit') + 1])

    todo = [r for r in repos if refresh or r not in cache or str(cache[r].get('spdx', '')).startswith('ERROR')]
    if limit:
        todo = todo[:limit]

    print(f'共 {len(repos)} 个仓库，缓存命中 {len(repos) - len(todo)}，本次拉取 {len(todo)}'
          + ('' if token else '（未认证，60 次/小时）'))

    done = 0
    for i, repo in enumerate(todo, 1):
        info = fetch_one(repo, token)
        cache[repo] = info
        save_cache(cache)
        done += 1
        if str(info.get('spdx', '')) == 'ERROR:RATE_LIMIT':
            print(f'  [{i}/{len(todo)}] {repo}: 配额用尽，稍后重跑可续（缓存已保存）')
            break
        if str(info.get('spdx', '')).startswith('ERROR'):
            # 单条网络/接口异常不中断，继续下一个；失败项下次会自动重试
            print(f'  [{i}/{len(todo)}] {repo}: {info["spdx"]} —— 跳过，继续')
            time.sleep(2.0)
            continue
        print(f'  [{i}/{len(todo)}] {repo}: {info["spdx"]}')
        time.sleep(0.5)

    ok = sum(1 for v in cache.values() if not str(v.get('spdx', '')).startswith('ERROR'))
    print(f'\n缓存 {CACHE}：{ok} 条有效 / {len(cache)} 条')
    return 0


if __name__ == '__main__':
    sys.exit(main())
