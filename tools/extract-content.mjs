#!/usr/bin/env node
/**
 * extract-content.mjs — 把一个仓库的「可拍内容」抽成 content.json
 *
 *   node tools/extract-content.mjs <仓库目录> [-o content.json]
 *
 * 读 index.md / README.md / catalog.md，抽出：
 *   name / headline / tagline / chapters[] / features[] / repo
 * 不做模型调用，纯规则解析，换任何 VitePress 风格的知识站都能用。
 */
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join, basename } from 'node:path';

const dir = process.argv[2];
if (!dir) { console.error('用法: node extract-content.mjs <仓库目录> [-o 输出] [--strict]'); process.exit(2); }
const outIdx = process.argv.indexOf('-o');
const out = outIdx > 0 ? process.argv[outIdx + 1] : join(dir, 'content.json');
const STRICT = process.argv.includes('--strict');

const read = f => (existsSync(join(dir, f)) ? readFileSync(join(dir, f), 'utf8') : '');

/* ---------- license：从本地克隆的 LICENSE / COPYING 判定，供发布前闸门使用 ---------- */
const LIC_CANDIDATES = [
  'LICENSE', 'LICENSE.md', 'LICENSE.txt', 'LICENSE.rst', 'COPYING', 'COPYING.md',
  'LICENSE-MIT', 'LICENSE-APACHE', 'LICENCE', 'UNLICENSE',
];
// 拍片（引用/介绍/截图）可安全处理的许可；copyleft 与未知都要人工过一眼
const PERMISSIVE = new Set([
  'MIT', 'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'ISC', 'MPL-2.0',
  'Unlicense', 'CC0-1.0', '0BSD', 'BSL-1.0', 'Zlib',
]);

function classifyLicense(text) {
  const t = text;
  if (/GNU AFFERO GENERAL PUBLIC LICENSE/i.test(t)) return 'AGPL-3.0';
  if (/GNU LESSER GENERAL PUBLIC LICENSE/i.test(t)) return 'LGPL-3.0';
  if (/GNU GENERAL PUBLIC LICENSE/i.test(t)) return /Version 2/i.test(t) ? 'GPL-2.0' : 'GPL-3.0';
  if (/Apache License[\s,]*Version 2\.0/i.test(t)) return 'Apache-2.0';
  if (/Mozilla Public License/i.test(t)) return 'MPL-2.0';
  if (/Permission is hereby granted, free of charge/i.test(t)) return 'MIT';
  if (/Redistribution and use in source and binary forms/i.test(t)) {
    return /Neither the name|names of its contributors/i.test(t) ? 'BSD-3-Clause' : 'BSD-2-Clause';
  }
  if (/Permission to use, copy, modify, and\/?or distribute/i.test(t)) return 'ISC';
  if (/This is free and unencumbered software released into the public domain/i.test(t)) return 'Unlicense';
  if (/CC0 1\.0 Universal/i.test(t)) return 'CC0-1.0';
  if (/Boost Software License/i.test(t)) return 'BSL-1.0';
  return 'NOASSERTION';
}

function detectLicense(repoDir) {
  for (const name of LIC_CANDIDATES) {
    const p = join(repoDir, name);
    if (!existsSync(p)) continue;
    const text = readFileSync(p, 'utf8');
    const spdx = classifyLicense(text);
    return {
      spdx,
      file: name,
      permissive: PERMISSIVE.has(spdx),
      risk: PERMISSIVE.has(spdx) ? 'ok'
        : spdx === 'NOASSERTION' ? 'unknown-license-text'
        : spdx === 'NONE' ? 'no-license'
        : 'copyleft',
    };
  }
  // 没有许可文件 = 默认「保留所有权利」，最危险
  return { spdx: 'NONE', file: '', permissive: false, risk: 'no-license' };
}


/* ---------- frontmatter（只认 hero / features 这两种结构） ---------- */
function frontmatter(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  return m ? m[1] : '';
}
function heroBlock(fm) {
  const lines = fm.split(/\r?\n/);
  const start = lines.findIndex(l => /^hero:\s*$/.test(l));
  if (start < 0) return {};
  const body = [];
  for (let i = start + 1; i < lines.length; i++) {
    if (/^[^\s]/.test(lines[i])) break;      // 回到顶层键就停
    body.push(lines[i]);
  }
  const pick = k => {
    const m = body.map(l => l.match(new RegExp(`^\\s+${k}:\\s*(.+)$`))).find(Boolean);
    return m ? m[1].trim().replace(/^['"]|['"]$/g, '') : '';
  };
  return { name: pick('name'), text: pick('text'), tagline: pick('tagline') };
}
function featureList(fm) {
  const out = [];
  const lines = fm.split(/\r?\n/);
  const start = lines.findIndex(l => /^features:\s*$/.test(l));
  if (start < 0) return out;
  let cur = null;
  for (let i = start + 1; i < lines.length; i++) {
    const line = lines[i];
    if (/^[^\s]/.test(line)) break;                       // 顶层键 → features 结束
    const itemStart = line.match(/^\s{2}-\s+(\w+):\s*(.*)$/);
    if (itemStart) {
      if (cur) out.push(cur);
      cur = { icon: '', title: '', details: '' };
      if (itemStart[1] in cur) cur[itemStart[1]] = itemStart[2].trim();
      continue;
    }
    const kv = line.match(/^\s{4}(\w+):\s*(.*)$/);
    if (kv && cur && kv[1] in cur) cur[kv[1]] = kv[2].trim();
  }
  if (cur) out.push(cur);
  return out
    .filter(f => f.title)
    .map(f => ({
      icon: f.icon.replace(/^['"]|['"]$/g, ''),
      title: f.title.replace(/^['"]|['"]$/g, ''),
      details: f.details.replace(/^['"]|['"]$/g, ''),
    }));
}

/* ---------- 普通仓库兜底：README / package.json / pyproject.toml / go.mod ----------
 * VitePress 站点有 hero: frontmatter，普通开源仓库没有 —— 后者占绝大多数。
 * 没有这一层兜底，content.headline 永远是空字符串，视频卡片全程没有
 * 「这个项目到底干什么」的信息。
 */

/* 跳过 badge / 空行 / 引用块 / 分隔线 / 标题，取 README 里第一段真正的正文 */
function readmeFirstParagraph(md) {
  if (!md) return '';
  const lines = md.split(/\r?\n/);
  let inFence = false;
  const out = [];
  for (const raw of lines) {
    const line = raw.trim();
    if (/^(```|~~~)/.test(line)) { inFence = !inFence; continue; }
    if (inFence) continue;
    if (!line) { if (out.length) break; continue; }              // 段落结束
    if (/^#/.test(line)) { if (out.length) break; continue; }    // 跳过标题
    if (/^>\s?/.test(line)) continue;                            // 引用块
    if (/^[-*_]{3,}$/.test(line)) continue;                      // 分隔线
    if (/^\[!\[/.test(line)) continue;                           // badge 行
    if (/^!\[/.test(line) && /\]\(.+\)/.test(line) && out.length === 0 && line.length < 400) continue;
    if (/^<[^>]+>/.test(line) && out.length === 0) continue;     // HTML 居中/badge 块
    // 整行就是图片（可能带链接包装），跳过
    if (/^(\[)?!\[[^\]]*\]\([^)]+\)(\]\([^)]+\))?[\s\S]*$/.test(line) && !/[\u4e00-\u9fff]|[A-Za-z]{4,}/.test(line.replace(/!\[[^\]]*\]\([^)]+\)/g, ''))) continue;
    out.push(line);
  }
  let text = out.join(' ').replace(/\s+/g, ' ').trim();
  // 去掉行内 markdown：链接 [文字](url) → 文字，加粗/斜体标记，行内代码反引号
  text = text.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1');
  text = text.replace(/[*_]{1,3}([^*_]+)[*_]{1,3}/g, '$1');
  text = text.replace(/`([^`]+)`/g, '$1');
  text = text.replace(/<[^>]+>/g, '');
  // 太长就截到第一个句号/分号，没有则硬截
  if (text.length > 160) {
    const cut = text.slice(0, 160).search(/[。；;.!?！？]/);
    text = cut > 20 ? text.slice(0, cut + 1) : text.slice(0, 158) + '…';
  }
  return text.trim();
}

function readmeTitle(md) {
  if (!md) return '';
  const lines = md.split(/\r?\n/);
  let inFence = false;
  for (const raw of lines) {
    const line = raw.trim();
    if (/^(```|~~~)/.test(line)) { inFence = !inFence; continue; }
    if (inFence) continue;
    const m = line.match(/^#{1,2}\s+(.+)$/);
    if (!m) continue;
    let t = m[1].trim();
    // 去掉标题里裹的 badge / 链接 / 强调标记
    t = t.replace(/!?\[[^\]]*\]\([^)]*\)/g, '');
    t = t.replace(/<[^>]+>/g, '');
    t = t.replace(/[*_]{1,3}([^*_]+)[*_]{1,3}/g, '$1');
    t = t.replace(/\s+/g, ' ').trim();
    if (t) return t;
  }
  return '';
}

/* package.json / pyproject.toml / go.mod 里取项目名和一句话描述 */
function manifestMeta() {
  try {
    if (existsSync(join(dir, 'package.json'))) {
      const p = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'));
      const nm = (p.name || '').replace(/^@[^/]+\//, '');
      if (nm || p.description) return { name: nm, desc: p.description || '' };
    }
  } catch {}
  try {
    if (existsSync(join(dir, 'pyproject.toml'))) {
      const t = readFileSync(join(dir, 'pyproject.toml'), 'utf8');
      const nm = (t.match(/^name\s*=\s*["']([^"']+)["']/m) || [])[1] || '';
      const ds = (t.match(/^description\s*=\s*["']([^"']+)["']/m) || [])[1] || '';
      if (nm || ds) return { name: nm, desc: ds };
    }
  } catch {}
  try {
    if (existsSync(join(dir, 'go.mod'))) {
      const t = readFileSync(join(dir, 'go.mod'), 'utf8');
      const mod = (t.match(/^module\s+(\S+)/m) || [])[1] || '';
      if (mod) return { name: mod.split('/').pop(), desc: '' };
    }
  } catch {}
  return { name: '', desc: '' };
}

/* ---------- 目录：形如 | 01 | [Agent 是什么？](./docs/x.md) | 能学到什么 | ---------- */
function chapters(text) {
  const out = [];
  for (const line of text.split(/\r?\n/)) {
    const cells = line.split('|').map(s => s.trim());
    if (cells.length < 4) continue;
    const no = cells[1], link = cells[2];
    if (!/^\d{1,2}$/.test(no)) continue;
    const title = (link.match(/\[([^\]]+)\]/) || [])[1];
    if (!title) continue;
    out.push({ no, title, hint: cells[3] || '' });
  }
  return out;
}

/* ---------- 组装 ---------- */
const indexMd = read('index.md');
const catalogMd = read('catalog.md');
const readmeMd = read('README.md');
const fm = frontmatter(indexMd);
const hero = heroBlock(fm);
const features = featureList(fm);
const chs = chapters(catalogMd);

/* 仓库名：优先 package.json / git remote 目录名 */
let repo = basename(dir);
if (existsSync(join(dir, 'package.json'))) {
  try { const p = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8')); if (p.name) repo = p.name; } catch {}
}

/* 兜底链：VitePress hero → README 首标题/首段 → manifest → 空字符串（由 make-video.mjs 用 GitHub API desc 补） */
const readmeName = readmeTitle(readmeMd);
const readmeDesc = readmeFirstParagraph(readmeMd);
const mf = manifestMeta();

const content = {
  repo,
  license: detectLicense(dir),
  name: hero.name || readmeName || mf.name || repo,
  headline: hero.text || readmeDesc || mf.desc || '',
  tagline: hero.tagline || (hero.text ? '' : readmeDesc) || '',
  emoji: (hero.name || '').match(/^(\p{Extended_Pictographic})/u)?.[1] || '🧭',
  namePlain: (hero.name || repo).replace(/^\p{Extended_Pictographic}\s*/u, ''),
  chapters: chs.slice(0, 14),
  features: features.slice(0, 6),
  stats: {
    chapters: chs.length,
    features: features.length,
  },
};

writeFileSync(out, JSON.stringify(content, null, 2), 'utf8');
console.log(`content -> ${out}`);
console.log(`  站点: ${content.name}`);
console.log(`  标题: ${content.headline}`);
console.log(`  目录: ${content.chapters.length} 条，特性: ${content.features.length} 条`);

const lic = content.license;
console.log(`  许可: ${lic.spdx}${lic.file ? ` (${lic.file})` : ' (无许可文件)'}`);
if (!lic.permissive) {
  console.warn(`  ⚠️  许可风险: ${lic.risk} —— 该仓库出片前必须人工确认，`
    + `无 LICENSE 的仓库默认「保留所有权利」；画面里不要整段复制其 README/图片/logo。`);
  if (STRICT) {
    console.error('  --strict: 许可未通过，退出 3');
    process.exit(3);
  }
}
