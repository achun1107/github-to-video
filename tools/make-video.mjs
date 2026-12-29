#!/usr/bin/env node
/**
 * make-video.mjs — 一条命令：仓库 → 内容 → 渲染 → 混音
 *
 *   node tools/make-video.mjs --repo https://github.com/webkubor/xiaobai-kanban \
 *        --out ./video-xiaobai --jobs 3
 *
 *   node tools/make-video.mjs --repo ../_read/xiaobai-kanban --no-render   # 只抽内容
 *
 * 做的事：
 *   1. 仓库是 URL 就浅克隆到 <out>/_repos/<name>（已存在则 fetch）
 *   2. extract-content.mjs 抽 name/headline/chapters → content.json → content.js
 *   3. engine/render.py 渲画面（raw.mp4）
 *   4. engine/render.py --events + engine/audio.py --wav-only 出配乐
 *   5. tools/mix.py 混上 audio/vo*.mp3（若存在）
 *
 * 不自动做的事：文案创意（字幕 SUBS、标题、卡片内容）。那些是导演工作，
 * 改 film.js 即可——本脚本只保证「数据 + 流水线」自动。
 */
import { execFileSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, readFileSync, symlinkSync, writeFileSync, copyFileSync } from 'node:fs';
import { join, basename, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '..');

function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : def;
}
const has = name => process.argv.includes(name);

const repoArg = arg('--repo');
if (!repoArg) {
  console.error('用法: node tools/make-video.mjs --repo <url|目录> [--out <工程目录>] [--jobs N] [--no-render]');
  process.exit(2);
}
const outDir = resolve(arg('--out', ROOT));
const jobs = arg('--jobs', '3');
const noRender = has('--no-render');
const PY = process.env.PYTHON || 'python';

const run = (cmd, args, opts = {}) => {
  console.log(`\n$ ${cmd} ${args.join(' ')}`);
  execFileSync(cmd, args, { stdio: 'inherit', cwd: opts.cwd || outDir, ...opts });
};

/* 系统代理 → git 参数。
 * 国内环境 github.com 直连常被重置，但系统代理（Clash 等）是通的。
 * git 默认不读 Windows 系统代理，只认 http.proxy 配置或环境变量，
 * 所以这里探出来显式传给 git，否则 clone 必挂。
 * 优先级：GIT_PROXY 环境变量 > HTTPS_PROXY/HTTP_PROXY > Windows 注册表代理。 */
function gitProxyArgs() {
  const fromEnv = process.env.GIT_PROXY || process.env.https_proxy || process.env.HTTPS_PROXY
    || process.env.http_proxy || process.env.HTTP_PROXY;
  let proxy = fromEnv || '';
  if (!proxy && process.platform === 'win32') {
    try {
      const out = execFileSync('reg', [
        'query', 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings',
        '/v', 'ProxyServer',
      ], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], windowsHide: true });
      const m = out.match(/ProxyServer\s+REG_SZ\s+(\S+)/);
      if (m) {
        let v = m[1];
        // 注册表可能是 "http=host:port;https=host:port" 或单个 "host:port"
        const hp = v.split(';').find(s => s.startsWith('https='));
        if (hp) v = hp.slice(6);
        if (v && !/^\w+:\/\//.test(v)) v = 'http://' + v;
        proxy = v;
      }
    } catch { /* 没有系统代理，正常直连 */ }
  }
  if (!proxy) return [];
  console.log(`  系统代理 → ${proxy}`);
  return ['-c', `http.proxy=${proxy}`, '-c', `https.proxy=${proxy}`];
}

const GIT_PROXY = gitProxyArgs();
const SRC_ROOT = ROOT;   // 仓库根，子进程 cwd 用

/* 1 · 仓库就位 */
let repoDir;
if (/^https?:\/\//.test(repoArg) || repoArg.startsWith('git@')) {
  const name = basename(repoArg).replace(/\.git$/, '');
  repoDir = join(outDir, '_repos', name);
  mkdirSync(dirname(repoDir), { recursive: true });
  if (existsSync(join(repoDir, '.git'))) {
    try { run('git', [...GIT_PROXY, '-C', repoDir, 'fetch', '--depth', '1', 'origin'], { cwd: outDir }); }
    catch { console.warn('fetch 失败，用本地已有副本继续'); }
  } else {
    run('git', [...GIT_PROXY, '-c', 'credential.helper=', 'clone', '--depth', '1', repoArg, repoDir], { cwd: outDir });
  }
} else {
  repoDir = resolve(repoArg);
  if (!existsSync(repoDir)) { console.error(`仓库目录不存在: ${repoDir}`); process.exit(2); }
}

/* 2 · 抽内容 */
run(process.execPath, [join(HERE, 'extract-content.mjs'), repoDir, '-o', join(outDir, 'content.json')]);

const content = JSON.parse(readFileSync(join(outDir, 'content.json'), 'utf8'));
const meta = await repoMeta(repoArg, content);
meta.hook = pickHook(meta);
/* 抽取兜底的最后一环：README / manifest 都没抽出 headline 时，
 * 用 GitHub API 的 description 补上，否则卡片上「这个项目干什么」是空的。 */
if (!content.headline && meta.desc) content.headline = meta.desc;
if (!content.tagline && meta.desc) content.tagline = meta.desc;
content.url = meta.url;
content.topics = meta.topics;
content.pushed = meta.pushed;
writeFileSync(join(outDir, 'content.js'),
  'window.CONTENT = ' + JSON.stringify(content, null, 2) + ';\n', 'utf8');
console.log(`content.js → ${join(outDir, 'content.js')}`);
console.log(`  站点 ${content.name} / 标题 ${content.headline} / 目录 ${content.chapters.length} 条`);

/* 2.5 · 版式参数：recipe.json → recipe.js（cangjie 蒸馏出的参考片常量）
 *      recipe.mjs 自己会兜底：工程缺 recipe.json 就回落仓库根 / 内置默认值 */
run(process.execPath, [join(HERE, 'recipe.mjs'), outDir]);

/* 2.6 · film.js：单条路径没有就按 18s 批量模板（film-batch.js）生成一份。
 *      数据优先取 GitHub API（stars / forks / created / topics），本地目录则回落 content.json。
 *      另外把引擎（vk.js / 字体）挂进工程：junction 软链，Windows 不需要管理员权限。 */
copyFileSync(join(ROOT, 'index.html'), join(outDir, 'index.html'));
if (outDir !== ROOT && !existsSync(join(outDir, 'engine'))) {
  try { symlinkSync(join(ROOT, 'engine'), join(outDir, 'engine'), 'junction'); }
  catch { copySyncDir(join(ROOT, 'engine'), join(outDir, 'engine')); }
}
mkdirSync(join(outDir, 'assets'), { recursive: true });
if (!existsSync(join(outDir, 'assets/repo.png')) && existsSync(join(ROOT, 'assets/repo.png'))) {
  copyFileSync(join(ROOT, 'assets/repo.png'), join(outDir, 'assets/repo.png'));
}
/* film.js 默认每次按最新 meta 重新生成（手改过的用 --keep-film 保留） */
if (!existsSync(join(outDir, 'film.js')) || !has('--keep-film')) {
  writeFileSync(join(outDir, 'film.js'), buildFilm(meta), 'utf8');
  console.log(`film.js（18s 模板）→ ${join(outDir, 'film.js')}`);
}
/* meta.json 始终落盘：下游（batch-tts3 --proj、gen-vo-subs）靠它拿 hook 和仓库数据。
 * 放在 --keep-film 分支外面，否则保留手改 film.js 时配音会读不到 hook。 */
writeFileSync(join(outDir, 'meta.json'), JSON.stringify(meta, null, 2), 'utf8');

/* 2.65 · 仓库页截图：真实 GitHub 页是证据卡的核心素材，缺了直接中止 */
if (!existsSync(join(outDir, 'assets/repo.png'))) {
  run(PY, [join(HERE, 'shot-github.py'), meta.url, '-o', join(outDir, 'assets/repo.png')]);
}

/* 2.7 · 配音 + 字幕：没有解说的片子发不出去（抖音前 3 秒没人声基本等于划走）。
 *      batch-tts3.py --proj 会读 meta.json 自动校准到 17 秒左右。
 *      生成后把 vo1.srt 转成 vo-subs.js，film-batch.js 靠 window.VO_SUBS 上字幕。 */
const voMp3 = join(outDir, 'audio/vo1.mp3');
const voSrt = join(outDir, 'audio/vo1.srt');
if (!existsSync(voMp3)) {
  try {
    run(PY, [join(HERE, 'batch-tts3.py'), '--proj', outDir], { cwd: SRC_ROOT });
  } catch (e) {
    console.error('\n[配音失败] 没有解说，这条片子不能发。');
    console.error('  常见原因：edge-tts 连不上（需要外网）、或 edge-tts 没装。');
    console.error('  单独排查：python tools/batch-tts3.py --proj ' + outDir);
    process.exit(3);
  }
} else {
  console.log(`\n配音已存在，跳过合成：${voMp3}`);
}
if (existsSync(voSrt)) {
  run(PY, [join(HERE, 'gen-vo-subs.py'), '--proj', outDir], { cwd: SRC_ROOT });
} else {
  console.warn('⚠️ 没有生成 vo1.srt，字幕会走兜底两句。');
}

if (noRender) { console.log('\n--no-render：内容/recipe/film 已更新，渲染跳过。'); process.exit(0); }

async function ghApi(full) {
  /* 先试 fetch（Node 的 fetch 不读系统代理），失败再用 curl 走代理，
   * 最后才试 curl 直连 —— 顺序不能反：有代理时直连大概率被重置。 */
  try {
    const r = await fetch(`https://api.github.com/repos/${full}`, { headers: { 'User-Agent': 'github-to-video' } });
    if (r.ok) return await r.json();
    console.warn(`GitHub API ${r.status}，数字卡用占位值继续`);
    return null;
  } catch { /* 落到 curl */ }

  const proxy = GIT_PROXY.length ? GIT_PROXY[1].replace(/^https?\.proxy=/, '') : '';
  const attempts = [];
  if (proxy) attempts.push(['-sS', '--ssl-no-revoke', '--max-time', '30', '-x', proxy,
    '-H', 'User-Agent: github-to-video', `https://api.github.com/repos/${full}`]);
  attempts.push(['-sS', '--noproxy', '*', '--ssl-no-revoke', '--max-time', '30',
    '-H', 'User-Agent: github-to-video', `https://api.github.com/repos/${full}`]);

  for (const args of attempts) {
    try {
      return JSON.parse(execFileSync('curl.exe', args,
        { encoding: 'utf8', timeout: 40000, windowsHide: true }));
    } catch { /* 试下一种 */ }
  }
  console.warn('GitHub API 请求失败（fetch + curl 都不通），数字卡用占位值继续');
  return null;
}

async function repoMeta(repoArg, content) {
  const m = {
    url: content.repo || '', owner: '', name: content.namePlain || content.name || 'repo',
    stars: 0, forks: 0, created: '', pushed: '', lang: '', desc: content.headline || content.tagline || '', topics: [],
  };
  if (/^https?:\/\/github\.com\//.test(repoArg)) {
    const full = repoArg.replace(/^https?:\/\/github\.com\//, '').replace(/\.git$/, '').replace(/\/+$/, '');
    [m.owner, m.name] = full.split('/');
    m.url = `https://github.com/${full}`;
    try {
      const j = await ghApi(full);
      if (j) {
        m.stars = j.stargazers_count || 0; m.forks = j.forks_count || 0;
        m.created = (j.created_at || '').slice(0, 10); m.pushed = (j.pushed_at || '').slice(0, 10);
        m.lang = j.language || ''; m.desc = clean(j.description || '', 90);
        m.topics = (j.topics || []).slice(0, 6); m.url = j.html_url || m.url;
      }
    } catch (e) { console.warn('GitHub API 解析失败，数字卡用占位值继续：', e.message); }
  } else {
    const parts = String(content.repo || m.name).split('/');
    if (parts.length === 2) { m.owner = parts[0]; m.name = parts[1]; }
  }
  if (!m.created) m.created = m.pushed || new Date().toISOString().slice(0, 10);
  if (!m.pushed) m.pushed = m.created;
  return m;
}

function clean(s, n) {
  return String(s || '').replace(/^[\s\p{P}\p{S}]*/u, '').replace(/[\r\n]+/g, ' ').trim().slice(0, n);
}
function copySyncDir(src, dst) {
  cpSync(src, dst, { recursive: true });
}
function human(n) {
  if (n >= 10000) return (n / 10000).toFixed(1) + 'w';
  if (n >= 1000) return (n / 1000).toFixed(1) + 'k';
  return String(n);
}
function pickHook(m) {
  const topics = m.topics.join(' ').toLowerCase();
  // 副标题里的时长必须和卡片上的 AGE_TEXT 同源，否则同一支片子里
  // 标题说「一个月」、卡片说「两个月」，观众一眼看出是模板套的。
  const p = ageParts(m.created);
  const span = !p ? '' : (p.days < 30 ? `${p.days} 天`
    : (p.days < 365 ? `${p.months} 个月` : `${p.years} 年`));
  const ramp = span ? `上线 ${span} 就冲到前面这个数` : '上线就冲到前面这个数';
  if (/(ai|llm|agent|gpt)/.test(topics)) return ['AI 界最疯的那个项目来了', ramp];
  if (/(cli|tool|terminal)/.test(topics)) return ['命令行界最好用的那个来了', '装一次，一辈子省事'];
  if (/(web|frontend|ui|design)/.test(topics)) return ['前端界最会做界面的那个来了', '上手就能抄的界面库'];
  if (/(android|ios|mobile)/.test(topics)) return ['手机界最省的优化工具来了', '一台旧手机直接复活'];
  const domain = { Python: '脚本', TypeScript: '前端', JavaScript: '前端', Rust: '系统', C: '底层', 'C++': '底层', Swift: 'iOS', Kotlin: '安卓', Go: '后端' }[m.lang] || '开源';
  return [`${domain}界最狠的那一个来了`, ramp];
}
function jsq(text) {
  return String(text || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, ' ');
}
function buildFilm(m) {
  const [hook, sub] = pickHook(m);
  const tmpl = readFileSync(join(HERE, 'film-batch.js'), 'utf8');
  return tmpl
    .replace('__HOOK__', jsq(hook))
    .replace('__SUB__', jsq(sub))
    .replace('__STAR__', human(m.stars))
    .replace('__FORKS__', human(m.forks))
    .replace('__NAME__', jsq(m.name))
    .replace('__OWNER__', jsq(m.owner))
    .replace('__LANG__', jsq(m.lang || 'Multi'))
    .replace('__CREATED__', m.created)
    .replace('__DESC__', jsq(m.desc))
    .replace('__TOPICS__', JSON.stringify(m.topics))
    .replace('__AGE__', ageText(m.created))
    .replace('__AGE_HOT__', ageHot(m.created))
    .replace('__DAYS__', '0');
}

function ageParts(created) {
  const d = new Date(created);
  if (Number.isNaN(d.getTime())) return null;
  const days = Math.max(0, Math.round((Date.now() - d.getTime()) / 86400000));
  if (days < 30) return { days, text: '上线才 ' + days + ' 天' };
  if (days < 365) return { days, months: Math.max(1, Math.round(days / 30)), text: '上线 ' + Math.max(1, Math.round(days / 30)) + ' 个月' };
  return { days, years: Math.max(1, Math.round(days / 365)), text: '上线 ' + Math.max(1, Math.round(days / 365)) + ' 年' };
}
function ageText(created) {
  const p = ageParts(created);
  return p ? p.text : '已上线';
}
function ageHot(created) {
  const p = ageParts(created);
  if (!p) return '攒出来的热度';
  if (p.days < 30) return '刚上线就攒出来的热度';
  if (p.days < 365) return '上线 ' + p.months + ' 个月攒出来的热度';
  return '上线 ' + p.years + ' 年攒下来的热度';
}

/* 2.7 · 字体兜底：engine/fonts 缺文件会卡死 READY，先 --check 不齐就调 get_fonts.py 下载 */
try {
  run(PY, [join(ROOT, 'engine/get_fonts.py'), '--check'], { cwd: ROOT });
} catch {
  console.log('字体不全，下载 engine/fonts/（约 40MB，SIL OFL 授权）…');
  run(PY, [join(ROOT, 'engine/get_fonts.py')], { cwd: ROOT });
}

/* 3 · 渲染画面（并行失败自动回落串行：多开 Chrome 在机器压力大时会挂） */
try {
  run(PY, [join(outDir, 'engine/render.py'), outDir, '--jobs', jobs]);
} catch (e) {
  if (Number(jobs) > 1) {
    console.warn(`\n并行渲染失败（${jobs} 路），回落串行重渲一次…`);
    run(PY, [join(outDir, 'engine/render.py'), outDir]);
  } else {
    throw e;
  }
}

/* 4 · 配乐 */
try {
  run(PY, [join(outDir, 'engine/render.py'), outDir, '--events']);
  run(PY, [join(outDir, 'engine/audio.py'), outDir, '--wav-only']);
} catch (e) {
  console.warn('配乐步骤失败（继续）：', e.message);
}

/* 5 · 混音 */
const hasVo = existsSync(join(outDir, 'audio/vo1.mp3')) || existsSync(join(outDir, 'audio/vo2.mp3'));
try {
  run(PY, [join(HERE, 'mix.py'), outDir, '--lufs', '-14', '--bg', '0.16', ...(hasVo ? [] : ['--no-vo'])]);
} catch (e) {
  console.warn('混音失败（保留无声版）：', e.message);
}

const finalMp4 = join(outDir, 'renders/final.mp4');
if (existsSync(finalMp4)) {
  console.log(`\n✓ 成片 → ${finalMp4}`);
} else {
  console.log(`\n完成画面 → ${join(outDir, 'renders/raw.mp4')}`);
}
