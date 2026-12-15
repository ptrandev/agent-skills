#!/usr/bin/env node
/* Compiles the PointsGPT app stylesheet for a mockup built from pointsgpt-skeleton.html.
 *
 *   node pointsgpt-css.mjs --site <pointsgpt>/site/web <target.html> [<commit>]
 *
 * It compiles <site>/app/globals.css with the site's own Tailwind (@tailwindcss/postcss), and adds
 * the target file as one more @source. The output then holds every utility the app uses and
 * every class the mockup uses. It needs `npm ci` in <site>, and no build.
 *
 * The CSS is then rewritten so that it works inside the mockup frame instead of the window:
 *
 * 1. Removes the @layer wrappers. The shell's unlayered reset would beat every layered utility.
 * 2. Moves the html and body base rules onto .frame, so the walkthrough page keeps its own look.
 * 3. Turns every width and height @media query into "@container pg", the frame's container name.
 * 4. Turns vh, dvh, svh, lvh into cqh and vw, dvw into cqw, in declaration values only.
 * 5. Points the PointsGPT Sans @font-face at the font file that pointsgpt.app serves.
 *
 * The CSS replaces everything between the two PG-CSS markers in the target.
 */
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const args = process.argv.slice(2);
if (args[0] !== '--site' || !args[1] || !args[2]) {
  console.error('usage: node pointsgpt-css.mjs --site <pointsgpt>/site/web <target.html> [<commit>]');
  process.exit(2);
}
const site = resolve(args[1]);
const target = resolve(args[2]);
const commit = args[3] || execFileSync('git', ['-C', site, 'rev-parse', '--short', 'HEAD'], { encoding: 'utf8' }).trim();

const html = readFileSync(target, 'utf8');
const start = html.indexOf('/* PG-CSS:start');
const end = html.indexOf('/* PG-CSS:end */');
if (start < 0 || end < 0) throw new Error('PG-CSS markers not found in ' + target);

// Tailwind scans the target without its current CSS and its data URIs, which hold no classes.
const scratch = mkdtempSync(join(tmpdir(), 'pg-css-'));
const scan = join(scratch, 'mockup.html');
writeFileSync(scan, (html.slice(0, start) + html.slice(end)).replace(/data:[a-z/+]+;base64,[A-Za-z0-9+/=]+/g, ''));

const require = createRequire(join(site, 'package.json'));
const postcss = require('postcss');
const tailwind = require('@tailwindcss/postcss');
const from = join(site, 'app/globals.css');
const input = readFileSync(from, 'utf8') + `\n@source ${JSON.stringify(scan)};\n`;
const result = await postcss([tailwind({ base: site, optimize: { minify: true } })]).process(input, { from });
rmSync(scratch, { recursive: true, force: true });

/* A small CSS reader: splits a block into statements, rules and declarations, and skips strings
   and comments so that a brace inside a string never counts. */
function parse(src) {
  let i = 0;
  function readUntil(stops) {
    let out = '';
    while (i < src.length) {
      const c = src[i];
      if (c === '"' || c === "'") {
        const q = c; out += c; i++;
        while (i < src.length && src[i] !== q) { if (src[i] === '\\') out += src[i++]; out += src[i++]; }
        out += src[i++] || '';
        continue;
      }
      if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); i = e < 0 ? src.length : e + 2; continue; }
      if (c === '\\') { out += c + (src[i + 1] || ''); i += 2; continue; }
      if (stops.includes(c)) return out;
      out += c; i++;
    }
    return out;
  }
  function block() {
    const items = [];
    while (i < src.length) {
      const text = readUntil('{};');
      const c = src[i];
      if (c === '}') { if (text.trim()) items.push({ decl: text.trim() }); i++; return items; }
      if (c === ';') { i++; items.push(text.trim().startsWith('@') ? { stmt: text.trim() } : { decl: text.trim() }); continue; }
      if (c === '{') { i++; items.push({ prelude: text.trim(), body: block() }); continue; }
      if (text.trim()) items.push({ decl: text.trim() });
    }
    return items;
  }
  return block();
}

const SIZE = /\((?:(?:min|max)-)?(?:width|height)\b[^)]*\)/;
function prelude(p) {
  if (p.startsWith('@media') && SIZE.test(p) && !/,/.test(p)) {
    return '@container pg ' + p.slice(6).trim().replace(/^not all and /, 'not ');
  }
  const sel = p.replace(/\s+/g, '');
  if (sel === 'html,:host' || sel === 'body') return '.frame';
  return p;
}
function decl(d) {
  return d
    .replace(/(\d*\.?\d+)[dsl]?vh\b/g, '$1cqh')
    .replace(/(\d*\.?\d+)d?vw\b/g, '$1cqw')
    .replace(/^src:\s*url\((["']?)\/fonts\/InterVariable\.woff2\1\)/, 'src:url(https://pointsgpt.app/fonts/InterVariable.woff2)');
}
function emit(items) {
  let out = '';
  for (const it of items) {
    if (it.stmt) { if (!it.stmt.startsWith('@layer')) out += it.stmt + ';'; continue; }
    if (it.decl !== undefined) { out += decl(it.decl) + ';'; continue; }
    if (it.prelude.startsWith('@layer')) { out += emit(it.body); continue; }
    out += prelude(it.prelude) + '{' + emit(it.body) + '}';
  }
  return out;
}

const css = emit(parse(result.css)).replace(/;}/g, '}');
const leftover = css.match(/(?<!\\)@media\s*\([^{]*\b(?:width|height)\b[^{]*\{/g);
if (leftover) throw new Error('size @media left over: ' + leftover.join(' | '));
if (!css.includes('pointsgpt.app/fonts/InterVariable.woff2')) throw new Error('the @font-face was not rewritten');

const head = `/* PG-CSS:start. Generated by pointsgpt-css.mjs from PointsGPT ${commit}, site/web/app/globals.css
   plus this file's classes. Do not edit by hand. */\n`;
writeFileSync(target, html.slice(0, start) + head + css + '\n' + html.slice(end));
console.log(`wrote ${css.length} bytes of CSS from PointsGPT ${commit} into ${target}`);
