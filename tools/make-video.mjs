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
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, symlinkSync, writeFileSync, copyFileSync } from 'node:fs';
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
    /* clone 失败不能甩一屏 node 栈：操作台会把这段栈原样显示给用户，看不出是网络问题。
     * 这里按退出场景归因，只打一行人话 + 两条可执行建议。
     * 环境变量 GIT_TERMINAL_PROMPT=0：禁止 git 弹交互式账号密码框（无头环境会直接卡死）。 */
    try {
      console.log(`\n$ git clone --depth 1 ${repoArg}`);
      execFileSync('git',
        [...GIT_PROXY, '-c', 'credential.helper=', 'clone', '--depth', '1', repoArg, repoDir],
        { cwd: outDir, env: { ...process.env, GIT_TERMINAL_PROMPT: '0' },
          stdio: ['ignore', 'inherit', 'pipe'] });
    } catch (e) {
      const errText = String((e && e.stderr) || '').trim();
      if (errText) console.error(errText);
      /* execFileSync 的 e.message 只有命令行，真正的 git 报错在 e.stderr。两段拼起来归因。 */
      const msg = String((e && e.stderr) || '') + '\n' + String((e && e.message) || e);
      const proxy = GIT_PROXY.length ? GIT_PROXY[1].replace(/^https?\.proxy=/, '') : '';
      let why;
      if (/407|Proxy Authentication|proxy.*auth/i.test(msg)) {
        why = `代理 ${proxy} 需要认证（HTTP 407）。请在代理软件里关闭「需要认证」，或换一个节点。`;
      } else if (/Could not resolve host|getaddrinfo|ENOTFOUND|EAI_AGAIN/i.test(msg)) {
        why = `域名解析失败：${proxy ? `代理 ${proxy} 不可用` : '当前没有配代理'}。检查代理软件是否开着，或设 GIT_PROXY 指向可用代理。`;
      } else if (/Connection refused|ECONNREFUSED|Failed to connect/i.test(msg)) {
        why = `连不上 ${proxy || 'github.com'}：${proxy ? '代理端口没在监听' : '直连被拒'}。换节点或开系统代理后重试。`;
      } else if (/Connection was reset|ECONNRESET|unexpected disconnect|RPC failed/i.test(msg)) {
        why = `连接被重置：典型的 github.com 直连被干扰。开系统代理，或设 GIT_PROXY=http://127.0.0.1:7897 再试。`;
      } else if (/timed out|ETIMEDOUT|Timeout/i.test(msg)) {
        why = `连接超时：网络不通或代理太慢。先点操作台的「网络自检」定位是哪一段断的。`;
      } else if (/Repository not found|not found/i.test(msg)) {
        why = `仓库不存在或是私有仓库：请确认地址，私有仓库需要先在本机 git 登录。`;
      } else if (/Authentication failed|could not read Username|Permission denied/i.test(msg)) {
        why = `认证失败：私有仓库需要登录。公网仓库请检查代理是否劫持了 github.com。`;
      } else {
        why = `clone 失败（exit ${e.status ?? '?'}）。先点操作台「网络自检」，或手动执行一次：\n`
          + `  git -c http.proxy=${proxy || 'http://127.0.0.1:7897'} clone --depth 1 ${repoArg}`;
      }
      console.error('\n[出片失败] 拉取仓库失败');
      console.error(`  原因：${why}`);
      const fatalLine = msg.split('\n').find(l => /fatal:|error:|remote:/.test(l)) || msg.split('\n')[0];
      console.error(`  原始错误：${fatalLine.trim()}`);
      console.error('  提示：也可以把仓库下载成 zip 解压后，用 --repo <本地目录> 出片。');
      process.exit(3);
    }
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
/* 热度档位：决定「数字要不要当主角」。构建期算好写进 meta.json，
 * 下游 film.js（版式）和 batch-tts3（配音文案）都按它分档，不要各算一遍。 */
meta.tier = tierOf(meta.stars);
/* 抽取兜底的最后一环：README / manifest 都没抽出 headline 时，
 * 用 GitHub API 的 description 补上，否则卡片上「这个项目干什么」是空的。 */
/* headline 太长（README 首段是英文长句）时，API description 更精炼，优先用它 */
const descFirst = String(meta.desc || '').split(/[。.!！?？\n]/)[0].trim();
if ((!content.headline || String(content.headline).length > 60) && descFirst) content.headline = descFirst;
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
/* 占位图必须和它的哨兵文件 repo.png.meta.json 一起落盘，否则下面 2.65 会因为
 * 「repo.png 已存在且没有哨兵」判定为「这张图是本工程自己截的」而跳过重截，
 * 结果每条片子的证据卡/封面都是仓库自带的那张示例图（A 项目带 B 项目截图）。
 * 哨兵存在 = 这张图是占位、必须重截；哨兵不存在 = 这张图确实是本工程截的。 */
if (!existsSync(join(outDir, 'assets/repo.png')) && existsSync(join(ROOT, 'assets/repo.png'))) {
  copyFileSync(join(ROOT, 'assets/repo.png'), join(outDir, 'assets/repo.png'));
  writeFileSync(join(outDir, 'assets/repo.png.meta.json'),
    JSON.stringify({ placeholder: true, source: 'repo-root-assets', at: new Date().toISOString() }), 'utf8');
}
/* film.js 默认每次按最新 meta 重新生成（手改过的用 --keep-film 保留） */
if (!existsSync(join(outDir, 'film.js')) || !has('--keep-film')) {
  writeFileSync(join(outDir, 'film.js'), buildFilm(meta), 'utf8');
  console.log(`film.js（18s 模板）→ ${join(outDir, 'film.js')}`);
}
/* meta.json 始终落盘：下游（batch-tts3 --proj、gen-vo-subs）靠它拿 hook 和仓库数据。
 * 放在 --keep-film 分支外面，否则保留手改 film.js 时配音会读不到 hook。 */
writeFileSync(join(outDir, 'meta.json'), JSON.stringify(meta, null, 2), 'utf8');

/* 2.65 · 仓库页截图：真实 GitHub 页是证据卡的核心素材，缺了直接中止。
 * 仓库根 assets/repo.png 只是示例，不能跨仓库复用；否则 A 项目可能带 B 项目截图。 */
if (!existsSync(join(outDir, 'assets/repo.png')) || existsSync(join(outDir, 'assets/repo.png.meta.json'))) {
  rmSync(join(outDir, 'assets/repo.png.meta.json'), { force: true });
  run(PY, [join(HERE, 'shot-github.py'), meta.url, '-o', join(outDir, 'assets/repo.png')]);
}

/* 2.7 · 配音 + 字幕：没有解说的片子发不出去（抖音前 3 秒没人声基本等于划走）。
 *      batch-tts3.py --proj 会读 meta.json 自动校准到 17 秒左右。
 *      生成后把 vo1.srt 转成 vo-subs.js，film-batch.js 靠 window.VO_SUBS 上字幕。 */
const voMp3 = join(outDir, 'audio/vo1.mp3');
const voSrt = join(outDir, 'audio/vo1.srt');
if (!existsSync(voMp3)) {
  /* edge-tts 偶发 NoAudioReceived，batch-tts3 内部已重试 3 次；这里再给 2 轮脚本级重试。
   * 实测同一文本抖动时连跑 4 次全过，多给两轮能救回大部分网络抖动。 */
  let voOk = false;
  for (let round = 1; round <= 3 && !voOk; round++) {
    try {
      run(PY, [join(HERE, 'batch-tts3.py'), '--proj', outDir], { cwd: SRC_ROOT });
      voOk = true;
    } catch (e) {
      if (round < 3) { console.warn(`\n[配音第 ${round} 轮失败，${5 * round}s 后重试]`); sleepSync(5000 * round); }
    }
  }
  if (!voOk) {
    console.error('\n[配音失败] 没有解说，这条片子不能发。');
    console.error('  常见原因：edge-tts 连不上（需要外网）、或 edge-tts 没装。');
    console.error('  截图和文案已经做好，不用从头跑，网络恢复后执行：');
    console.error(`    python tools/batch-tts3.py --proj ${outDir}`);
    console.error(`    python tools/gen-vo-subs.py --proj ${outDir}`);
    console.error(`    python engine/render.py ${outDir} --jobs 4`);
    console.error(`    python tools/mix.py ${outDir} --lufs -14 --bg 0.16`);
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
  const topics = (m.topics || []).join(' ').toLowerCase();
  /* 副标题里的时长必须和卡片上的 AGE_TEXT 同源，否则同一支片子里
   * 标题说「一个月」、卡片说「两个月」，观众一眼看出是模板套的。 */
  const p = ageParts(m.created);
  const span = !p ? '' : (p.days < 30 ? `${p.days} 天`
    : (p.days < 365 ? `${p.months} 个月` : `${p.years} 年`));
  const ramp = span ? `上线 ${span} 就冲到前面这个数` : '上线就冲到前面这个数';
  const stars = Number(m.stars) || 0;

  /* 钩子强度必须跟数据强度匹配。2 Star 的仓库挂「最疯的那个」，观众点进来
   * 看到数字第一反应是「被骗了」，算法也会按「标题夸大 + 内容不符」判低质。
   * 按 stars 分四档：强词只给头部，低星仓库改走「功能描述」角度。 */
  const niche = { Python: '脚本', TypeScript: '前端', JavaScript: '前端', Rust: '系统', C: '底层', 'C++': '底层', Swift: 'iOS', Kotlin: '安卓', Go: '后端' }[m.lang] || '开源';
  if (stars < 100) {
    /* 低星：不吹热度，吹功能。优先用仓库 description 的第一句（作者自己写的
     * 一句话介绍，比按语言套的「X 圈小工具」精准得多），没有就按语言给描述式钩子 */
    /* header() 是单行自适应字号：标题越长字越小，22 字会缩到 40px 失去冲击力。
     * 所以钩子限 16 字（84px × 16 ≈ 940 刚好满行），超长的 description 不硬塞。
     * 拉丁字母按 0.56 折算宽度，和 film-batch.js 的 vw() 同口径。 */
    const first = String(m.desc || '').split(/[。.!！?？\n]/)[0].trim();
    const vwOf = str => Array.from(str).reduce((n, ch) => n + (/[\u4e00-\u9fff]/.test(ch) ? 1 : 0.56), 0);
    if (first.length >= 6 && vwOf(first) <= 16) return [first, '刚上线，值得关注'];
    /* description 太长：取第一个逗号前的半句，还太长就退回语言兜底 */
    const half = first.split(/[，,、；;]/)[0].trim();
    if (half.length >= 6 && vwOf(half) <= 16) return [half, '刚上线，值得关注'];
    /* description 用不上：用 topics 映射一个功能词，比「X 圈小工具」更有信息量 */
    /* 按映射表的顺序匹配（越靠前越具体），而不是按 topics 原始顺序——
     * 否则一个「短视频 + ai-agent」双标签的仓库会被叫成「AI 工具」。 */
    const topicNouns = [['short-video', '短视频工具'], ['video', '视频工具'], ['game-engine', '游戏引擎'], ['game', '游戏'],
      ['web-framework', 'Web 框架'], ['ui-library', 'UI 库'], ['static-site', '静态站工具'], ['frontend', '前端工具'],
      ['cli', '命令行工具'], ['automation', '自动化工具'], ['devops', '运维工具'], ['testing', '测试工具'],
      ['security', '安全工具'], ['database', '数据库工具'], ['parser', '解析器'], ['docs', '文档工具'], ['blog', '博客工具'],
      ['ai-agent', 'AI 工具'], ['agent', 'AI 工具'], ['llm', '大模型工具'], ['bot', '机器人工具'], ['ai', 'AI 工具']];
    const tl = topics.split(/\s+/).filter(Boolean);
    const hit = topicNouns.find(([k]) => tl.includes(k));
    if (hit) return [`新出的一个${hit[1]}`, '刚上线，值得关注'];
    return [`${niche}圈新出的一个小工具`, '刚上线，值得关注'];
  }
  if (stars < 1000) {
    const mid = { Python: '脚本', TypeScript: '前端', JavaScript: '前端', Rust: '系统', C: '底层', 'C++': '底层', Swift: 'iOS', Kotlin: '安卓', Go: '后端' }[m.lang] || '开源';
    if (/(ai|llm|agent|gpt)/.test(topics)) return ['小众但好用的 AI 项目', '被低估的宝藏仓库'];
    if (/(cli|tool|terminal)/.test(topics)) return ['被低估的命令行神器', '用过的都说省事'];
    if (/(web|frontend|ui|design)/.test(topics)) return ['小众但好用的前端库', '被低估的宝藏项目'];
    if (/(android|ios|mobile)/.test(topics)) return ['被低估的手机端工具', '小众但真的好用'];
    return [`${mid}圈被低估的宝藏项目`, '小众但好用'];
  }
  if (stars < 10000) {
    const dom = { Python: '脚本', TypeScript: '前端', JavaScript: '前端', Rust: '系统', C: '底层', 'C++': '底层', Swift: 'iOS', Kotlin: '安卓', Go: '后端' }[m.lang] || '开源';
    if (/(ai|llm|agent|gpt)/.test(topics)) return ['AI 圈这个项目不简单', ramp];
    if (/(cli|tool|terminal)/.test(topics)) return ['命令行圈这个工具不简单', '装一次，一辈子省事'];
    if (/(web|frontend|ui|design)/.test(topics)) return ['前端圈这个库不简单', '上手就能抄的界面'];
    if (/(android|ios|mobile)/.test(topics)) return ['手机圈这个工具不简单', '一台旧手机直接复活'];
    return [`${dom}圈这个项目不简单`, ramp];
  }
  /* 10000+：头部项目，强词站得住 */
  if (/(ai|llm|agent|gpt)/.test(topics)) return ['AI 界最疯的那个项目来了', ramp];
  if (/(cli|tool|terminal)/.test(topics)) return ['命令行界最好用的那个来了', '装一次，一辈子省事'];
  if (/(web|frontend|ui|design)/.test(topics)) return ['前端界最会做界面的那个来了', '上手就能抄的界面库'];
  if (/(android|ios|mobile)/.test(topics)) return ['手机界最省的优化工具来了', '一台旧手机直接复活'];
  return [`${niche}界最狠的那一个来了`, ramp];
}
function sleepSync(ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) { /* 阻塞等待：脚本本身是顺序执行，不需要异步化 */ }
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
    .replace('__TIER__', jsq(tierOf(m.stars)))
    .replace('__STARS_NUM__', String(Number(m.stars) || 0))
    .replace('__DAYS__', '0');
}

/* 热度档位：>=1000 数字当主角；100-999 数字缩小、功能放大；<100 不展示具体数字。
 * 一个 2 Star 的项目把「2」放到 78px 大字，等于告诉观众「这项目没人要」。 */
function tierOf(stars) {
  const n = Number(stars) || 0;
  if (n >= 1000) return 'high';
  if (n >= 100) return 'mid';
  return 'low';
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
