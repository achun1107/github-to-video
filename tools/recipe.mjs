#!/usr/bin/env node
/**
 * recipe.mjs — recipe.json → recipe.js
 *
 *   node tools/recipe.mjs [工程目录]
 *
 * recipe.json 是 cangjie 蒸馏产物（skill/）落地成的版式常量：
 * 卡框、标题、说明条、底色网格、关键词、切镜表。film.js 只读 window.RECIPE。
 */
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const root = resolve(process.argv[2] || join(HERE, '..'));

/* 兜底版式常量：与 recipe.json（cangjie 蒸馏包）同源。
 * 查找顺序：<工程>/recipe.json → 仓库根 recipe.json → 内置默认值。 */
const DEFAULT_RECIPE = {
  hook: { y1: 296, y2: 423, size1: 84, size2: 56, maxWidth: 940 },
  card: { x: 68, y: 515, w: 943, h: 1075, r: 44, border: 5, borderColor: '#F79450' },
  chip: { y: 1520, size: 56, padX: 32, maxWidth: 880, radius: 14, bg: 'rgba(18,18,22,0.80)', keyColor: '#E8613C', text: '#FFFFFF' },
  bg: { color: '#0D0D0D', plus: { gap: 96, arm: 9, alpha: 0.075, accent: 0.16 } },
  colors: {
    card: '#F4EEE0', card2: '#FBF6EC', ink: '#26262B', ink2: '#4A4A52',
    mute: '#8A8A93', line: '#D9D0C2', stroke: '#E8613C', green: '#5BE06A',
    gold: '#D9A24B', white: '#FFFFFF',
  },
  contentShiftY: 0,
  keywords: [],
};

let recipe, source;
const local = join(root, 'recipe.json');
if (existsSync(local)) {
  recipe = JSON.parse(readFileSync(local, 'utf8')); source = local;
} else if (existsSync(join(HERE, '..', 'recipe.json'))) {
  recipe = JSON.parse(readFileSync(join(HERE, '..', 'recipe.json'), 'utf8'));
  source = join(HERE, '..', 'recipe.json');
} else {
  recipe = DEFAULT_RECIPE; source = '内置默认值';
}

const need = ['hook', 'card', 'chip', 'bg'];
const missing = need.filter(k => !recipe[k]);
if (missing.length) {
  console.error('recipe.json 缺字段:', missing.join(', '));
  process.exit(1);
}

writeFileSync(
  join(root, 'recipe.js'),
  '/* 自动生成，勿手改：node tools/recipe.mjs（读 recipe.json，来自 cangjie 蒸馏包 skill/） */\n' +
  'window.RECIPE = ' + JSON.stringify(recipe, null, 2) + ';\n',
  'utf8'
);
console.log('recipe.js ←', source, '|', recipe.hook.line1 || '', '| 卡', recipe.card.w + '×' + recipe.card.h, '| 说明条 y', recipe.chip.y);
