# -*- coding: utf-8 -*-
"""批量配音 v3：精确落在 16–18 秒（约 125–140 字 @ 7.8 字/秒）。

  python tools/batch-tts3.py [--limit 100] [--workers 4]

v2 的文案约 180 字 → 21–24 秒，超了。v3 砍到 4 句、约 130 字，
并用实测时长做一次自动微调（超长则提速，偏短则降速），保证每条都贴着 18 秒。
"""
import json, re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
ROOT = SRC.parent / 'video-batch'
TARGET = 17.0          # 目标时长（片子 18s，留 1s 余量）
ACCEPT = (15.5, 18.2)


def human(n):
    if n >= 10000:
        return f'{n / 10000:.1f}w'
    if n >= 1000:
        return f'{n / 1000:.1f}k'
    return str(n)


def spoken(h):
    """把 human() 的「5.0k / 5.0w」转成适合念的「五千 / 五万」；整数倍不带小数点"""
    m = re.fullmatch(r'(\d+(?:\.\d+)?)([kw])', h or '')
    if not m:
        return h
    n = float(m.group(1))
    unit = 1000 if m.group(2) == 'k' else 10000
    total = n * unit
    if abs(total - round(total)) < 1e-6:
        total = int(round(total))
        return f'{total // 10000} 万' if total >= 10000 and total % 10000 == 0 else str(total)
    return f'{n} 万' if unit == 10000 else f'{n} 千'


def tier_of(stars):
    """热度档位，与 make-video.mjs 的 tierOf() 同口径"""
    if stars >= 1000:
        return 'high'
    if stars >= 100:
        return 'mid'
    return 'low'


def d_from_proj(proj):
    """单工程模式：读 make-video.mjs 落的 meta.json（缺则回落 content.json）"""
    mp = proj / 'meta.json'
    if mp.exists():
        m = json.loads(mp.read_text(encoding='utf-8'))
        stars = int(m.get('stars', 0) or 0)
        return {
            'starHuman': human(stars), 'forkHuman': human(m.get('forks', 0)),
            'created': m.get('created', ''), 'lang': m.get('lang', ''),
            'name': m.get('name', proj.name), 'topics': m.get('topics', []),
            'stars': stars, 'tier': m.get('tier') or tier_of(stars),
        }, m.get('hook', ['开源界最狠的那一个来了', '上线一个月就冲到前面这个数'])
    d = json.loads((proj / 'content.json').read_text(encoding='utf-8'))
    return ({'starHuman': '-', 'forkHuman': '-', 'created': '', 'lang': '',
             'name': d.get('name', proj.name), 'topics': [], 'stars': 0, 'tier': 'low'},
            ['开源界最狠的那一个来了', ''])


def script_for(d, hook, sub):
    star = spoken(d['starHuman'])
    name = d['name'].replace('-', ' ')
    month = str(int(d['created'][5:7]))
    day = str(int(d['created'][8:10]))
    lang = d['lang'] or '多种语言'
    forks = spoken(d['forkHuman'])

    tier = d.get('tier') or tier_of(d.get('stars', 0) or 0)
    # 低星项目不念「2 个 Star、0 个 Fork」：念出来等于告诉观众没人要。
    # 改念上线时间 + 一句定性，把听众注意力留在功能上。
    if tier == 'low':
        facts = f'{name}，{month} 月 {day} 号刚上线，是个新项目。'
    elif tier == 'mid':
        facts = f'{name}，GitHub 上 {star} 个 Star，{month} 月 {day} 号上线，小众但有人在用。'
    else:
        facts = f'{name}，GitHub 上 {star} 个 Star，{forks} 个 Fork，{month} 月 {day} 号上线。'
    parts = [
        f'{hook}。{sub}。',
        facts,
        f'它是 {lang} 写的，不是概念，是 clone 下来就能跑的仓库。',
        f'现在完全开源、本地就能部署，代码随便改。仓库名 {name}，GitHub 搜得到。',
    ]
    return ''.join(parts)


def synth(text, mp3, srt, rate, tries=3):
    """edge-tts 服务端会偶发 NoAudioReceived（同一文本重跑即过），
    不重试的话一条片子就白做了。"""
    last = None
    for i in range(tries):
        r = subprocess.run([sys.executable, '-m', 'edge_tts', '-t', text,
                            '-v', 'zh-CN-YunxiNeural', f'--rate={rate}', '--pitch=+5Hz',
                            '--write-media', str(mp3), '--write-subtitles', str(srt)],
                           capture_output=True)
        if r.returncode == 0:
            return
        last = r
        time.sleep(1.5 * (i + 1))
    err = (last.stderr or b'').decode('utf-8', 'replace')[-300:] if last else ''
    raise RuntimeError(f'edge_tts 连续 {tries} 次失败：{err}')


def adur(p):
    o = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'default=nw=1:nk=1', str(p)], capture_output=True, text=True)
    try:
        return float(o.stdout.strip())
    except ValueError:
        return 0.0


def do(it):
    proj = ROOT / it['dir']
    d = json.loads((proj / 'content.json').read_text(encoding='utf-8'))
    text = script_for(d, it['hook'], it.get('sub', ''))
    mp3 = proj / 'audio/vo1.mp3'
    srt = proj / 'audio/vo1.srt'
    try:
        rate = '+30%'
        synth(text, mp3, srt, rate)
        dur = adur(mp3)
        # 自动微调一次：偏长就提速，偏短就降速（幅度有限，避免语速失真）
        if dur > ACCEPT[1]:
            delta = int((dur / TARGET - 1) * 100) + 2
            rate = f'+{min(60, 30 + delta)}%'
            synth(text, mp3, srt, rate)
            dur = adur(mp3)
        elif dur < ACCEPT[0]:
            rate = '+18%'
            synth(text, mp3, srt, rate)
            dur = adur(mp3)
        return it['repo'], len(text), round(dur, 2), rate
    except Exception as e:
        return it['repo'], 0, f'FAIL:{type(e).__name__}', ''


def synth_one(proj):
    d, hook = d_from_proj(proj)
    text = script_for(d, hook[0], hook[1])
    mp3, srt = proj / 'audio/vo1.mp3', proj / 'audio/vo1.srt'
    mp3.parent.mkdir(exist_ok=True)
    rate = '+30%'
    synth(text, mp3, srt, rate)
    dur = adur(mp3)
    if dur > ACCEPT[1]:
        delta = int((dur / TARGET - 1) * 100) + 2
        rate = f'+{min(60, 30 + delta)}%'
        synth(text, mp3, srt, rate)
        dur = adur(mp3)
    elif dur < ACCEPT[0]:
        rate = '+18%'
        synth(text, mp3, srt, rate)
        dur = adur(mp3)
    return len(text), round(dur, 2), rate


def main():
    if '--proj' in sys.argv:
        n, dur, rate = synth_one(Path(sys.argv[sys.argv.index('--proj') + 1]).resolve())
        print(f'配音完成：{n} 字 {dur}s（{rate}）→ audio/vo1.mp3')
        if not (ACCEPT[0] <= dur <= ACCEPT[1]):
            print(f'  ⚠️ 时长超出 {ACCEPT}，检查文案长度')
        return
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else 100
    workers = int(sys.argv[sys.argv.index('--workers') + 1]) if '--workers' in sys.argv else 4
    idx = json.loads((ROOT / 'index.json').read_text(encoding='utf-8'))[:limit]
    res = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(do, idx), 1):
            res.append(r)
            if i % 20 == 0:
                print(f'  ...{i}/{len(idx)}', flush=True)

    good = [r for r in res if isinstance(r[2], float)]
    bad = [r for r in good if not (ACCEPT[0] <= r[2] <= ACCEPT[1])]
    err = [r for r in res if not isinstance(r[2], float)]
    if good:
        print(f'\n完成 {len(good)} 条；时长 {min(r[2] for r in good):.1f}–'
              f'{max(r[2] for r in good):.1f}s，均值 {sum(r[2] for r in good)/len(good):.2f}s')
    print(f'不合规 {len(bad)} 条，失败 {len(err)} 条')
    for b in bad[:6]:
        print(f'   {b[0]:<36} {b[2]}s  {b[3]}')


if __name__ == '__main__':
    main()
