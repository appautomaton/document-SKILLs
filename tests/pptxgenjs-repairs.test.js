#!/usr/bin/env node
/**
 * Checks pptxgenjs-repairs.js against the installed PptxGenJS. The same file is in the documents and
 * presentation repositories.
 *
 *   node pptxgenjs-repairs.test.js <folder that holds pptxgenjs-repairs.js>
 *
 * Every fault has to be present in the export as PptxGenJS writes it, and gone after the repair. When a new
 * version no longer has a fault, the first half fails: remove that repair in both skills.
 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');

const folder = path.resolve(process.argv[2] || '.');
const load = createRequire(path.join(folder, 'x.js'));
const JSZip = load('jszip'), PptxGenJS = load('pptxgenjs'), { repairExport } = load('./pptxgenjs-repairs.js');

const SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><path d="M0 20C10 0 30 0 40 20" fill="#123A63"/></svg>';
const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';
const svgData = `image/svg+xml;base64,${Buffer.from(SVG).toString('base64')}`, pngData = `image/png;base64,${PNG}`;
const box = (x, y = 1) => ({ x, y, w: 1, h: 0.5 });

function build(dir) {
  const file = path.join(dir, 'a drawing.svg'), photo = path.join(dir, 'photo.png');
  fs.writeFileSync(file, SVG);
  fs.writeFileSync(photo, Buffer.from(PNG, 'base64'));
  const pptx = new PptxGenJS(), { charts } = pptx, labels = ['a', 'b', 'c', 'd'], values = [4, 0, null, -7];
  const chart = (slide, type, data, options) => slide.addChart(type, data, { x: 1, y: 2, w: 4, h: 2, ...options });
  pptx.defineSlideMaster({ title: 'With art', background: { path: file }, objects: [{ image: { ...box(0), path: file } }] });

  // 1: pictures from a file and from data, some with links, beside ordinary ones
  const pictures = pptx.addSlide({ masterName: 'With art' });
  pictures.addText([{ text: 'link', options: { hyperlink: { url: 'https://example.org/text' } } }], box(0, 0));
  pictures.addImage({ ...box(1), path: file, hyperlink: { slide: 2 } });
  pictures.addImage({ ...box(2), data: svgData, hyperlink: { url: 'https://example.org/?a=1&b=2' }, transparency: 30 });
  pictures.addImage({ ...box(3), path: file });
  pictures.addImage({ ...box(4), data: pngData, hyperlink: { url: 'https://example.org/photo?a=1&b=2' } });
  pictures.addImage({ ...box(5), path: photo });
  pictures.addImage({ ...box(6), path: photo });
  chart(pictures, charts.BAR, [{ name: 'A', labels, values }]);
  // 2 and 3: a background set after a chart, as a photo and as an SVG
  for (const background of [{ path: photo }, { data: svgData }]) {
    const slide = pptx.addSlide();
    chart(slide, charts.LINE, [{ name: 'A', labels, values }, { name: 'B', labels, values: [0, NaN, Infinity, 2] }]);
    slide.background = background;
  }
  // 4: every other way a chart keeps its numbers
  const data = pptx.addSlide(), x = { name: 'X', values: [1, 0, 3, 4] };
  chart(data, charts.SCATTER, [x, { name: 'Y', values }]);
  chart(data, charts.BUBBLE, [x, { name: 'R & D', values, sizes: [1, 2, null, 3] }]);
  chart(data, [{ type: charts.BAR, data: [{ name: 'A', labels, values }], options: {} }, { type: charts.LINE, data: [{ name: 'B', labels, values: [0, 1, null, 2] }], options: {} }], {});
  chart(data, charts.PIE, [{ name: 'X-Axis', labels, values: [4, 0, 1, 2] }]);
  const groups = [['m', 'n', 'm & o', 'n'], ['G & H', '', 'H', '']];
  chart(data, charts.BAR, [{ name: 'T', labels: groups, values }, { name: 'U', labels: groups, values: [0, 1, null, 2] }]);
  const years = [['A & B', 'June', 'March', 'June'], ['N', '', 'S', ''], ['Year 1', '', '', 'Year 2']];
  chart(data, charts.BAR, [{ name: 'Y & Z', labels: years, values: [1, 0, null, -2.15] }, { name: 'X-Axis', labels: years, values: [0, 1e-9, null, 2] }]);
  // 5: text and charts whose XML breaks the schema
  const text = pptx.addSlide();
  text.addText([{ text: 'bold ', options: { bold: true, bullet: true } }, { text: 'plain', options: { bullet: true } }], box(1));
  chart(text, charts.RADAR, [{ name: 'A', labels, values }], { showValue: true });
  return pptx.write({ outputType: 'nodebuffer' });
}

/** What a reader of the file would find. */
async function facts(zip) {
  const slides = {}, sheets = {};
  const text = name => zip.file(name).async('string');
  for (const { name } of zip.file(/^ppt\/(?:slides\/slide|slideLayouts\/slideLayout)\d+\.xml$/)) {
    const xml = await text(name), rels = await text(name.replace(/([^/]+)$/, '_rels/$1.rels'));
    const list = [...rels.matchAll(/<Relationship\s[^>]*>/g)].map(([tag]) => Object.fromEntries([...tag.matchAll(/(\w+)="([^"]*)"/g)].map(([, k, v]) => [k, v])));
    const at = async (id, type) => {
      const target = list.filter(r => r.Id === id && r.Type.endsWith(type));
      if (type !== '/image' || !target[0]) return target.map(r => r.Target).join();
      const part = path.posix.join(path.posix.dirname(name), target[0].Target), bytes = await zip.file(part)?.async('nodebuffer');
      const kind = !bytes ? 'missing' : bytes.toString() === SVG ? 'svg' : bytes.equals(Buffer.from(PNG, 'base64')) ? 'png' : 'broken';
      return kind + (part.endsWith('.' + kind) ? '' : ` in ${path.posix.extname(part)}`);
    };
    const picture = async part => ({
      raster: await at(part.match(/<a:blip\b[^>]*r:embed="(\w+)"/)?.[1], '/image'), vector: await at(part.match(/svgBlip\b[^>]*r:embed="(\w+)"/)?.[1], '/image'),
      link: await at(part.match(/<a:hlinkClick\b[^>]*r:id="(\w+)"/)?.[1], /ppaction/.test(part) ? '/slide' : '/hyperlink'),
    });
    slides[name.split('/').pop()] = {
      ids: new Set(list.map(r => r.Id)).size === list.length,
      escaped: !/&(?!amp;)/.test(rels),
      background: xml.includes('<p:bg>') && xml.includes('<a:blipFill') ? await picture(xml.match(/<p:bg>[\s\S]*?<\/p:bg>/)[0]) : null,
      pictures: await Promise.all((xml.match(/<p:pic>[\s\S]*?<\/p:pic>/g) || []).map(picture)),
      charts: await Promise.all([...xml.matchAll(/<c:chart\b[^>]*r:id="(\w+)"/g)].map(([, id]) => at(id, '/chart'))),
    };
  }
  for (const { name } of zip.file(/^ppt\/charts\/chart\d+\.xml$/)) {
    const target = (await text(name.replace('charts/', 'charts/_rels/') + '.rels')).match(/embeddings\/[^"]+/)[0];
    const book = await JSZip.loadAsync(await zip.file('ppt/' + target).async('nodebuffer'));
    const strings = [...(await book.file('xl/sharedStrings.xml').async('string')).matchAll(/<si>([\s\S]*?)<\/si>/g)].map(([, s]) => s.replace(/<[^>]*>/g, ''));
    const rows = [...(await book.file('xl/worksheets/sheet1.xml').async('string')).matchAll(/<row [^>]*>([\s\S]*?)<\/row>/g)];
    sheets[name.match(/\d+/)[0]] = rows.map(([, row]) => [...row.matchAll(/<c r="([A-Z]+)\d+"( t="s"| t="inlineStr")?>(?:<v>|<is><t>)([^<]*)(?:<\/v>|<\/t><\/is>)<\/c>/g)].map(([, column, kind, v]) => column + ':' + (kind === ' t="s"' ? strings[v] : v)).join(' '));
    sheets[name.match(/\d+/)[0]].size = (await book.file('xl/worksheets/sheet1.xml').async('string')).match(/<dimension ref="([^"]*)/)[1];
    sheets[name.match(/\d+/)[0]].cache = await text(name);
    sheets[name.match(/\d+/)[0]].table = /tables?\b/.test(Object.keys(book.files).join() + await book.file('[Content_Types].xml').async('string') + await book.file('xl/worksheets/_rels/sheet1.xml.rels').async('string'));
  }
  const blocks = Object.values(sheets).flatMap(s => s.cache.match(/<c:(\w+Chart)>[\s\S]*?<\/c:\1>/g)), cartesian = blocks.filter(b => !b.startsWith('<c:pie')), all = Object.values(sheets).map(s => s.cache).join('');
  const themes = await Promise.all(['notes', 'slide'].map(async m => (await text(`ppt/${m}Masters/_rels/${m}Master1.xml.rels`)).match(/theme\d+\.xml/)[0]));
  const slideText = (await Promise.all(zip.file(/^ppt\/(?:slides|notesSlides)\/[^/]+\.xml$/).map(f => f.async('string')))).join('');
  const schema = {
    paragraphs: slideText.split('</a:p>').every(p => p.split('<a:pPr').length < 3) && !slideText.includes('<a:buSzPct val="100000"/>'),
    masters: /<p:notesMasterIdLst>[\s\S]*<p:sldIdLst>/.test(await text('ppt/presentation.xml')), themes: themes[0] !== themes[1] && !!zip.file('ppt/theme/' + themes[0]),
    axes: cartesian.every(b => b.split('<c:axId').length === 3), grouping: blocks.filter(b => b.startsWith('<c:line')).every(b => b.includes('<c:grouping')),
    inverted: !blocks.some(b => !/^<c:(bar|bubble)/.test(b) && b.includes('<c:invertIfNegative')), values: !/<c:valAx>(?:(?!<\/c:valAx>)[\s\S])*<c:(?:auto|lblAlgn|noMultiLvlLbl) /.test(all),
    order: !(all.match(/<c:ser>[\s\S]*?<\/c:ser>/g) || []).some(x => /<c:dLbls>[\s\S]*<c:(?:marker|dPt)>/.test(x)),
  };
  const media = Object.keys(zip.files).filter(n => /^ppt\/media\/./.test(n)), used = new Set();
  for (const { name } of zip.file(/\.rels$/)) for (const [, m] of (await text(name)).matchAll(/media\/([^"]+)/g)) used.add('ppt/media/' + m);
  return { schema, slides, sheets, spare: media.filter(n => !used.has(n)), missing: [...used].filter(n => !zip.file(n)) };
}

const svgOnly = { raster: '', vector: 'svg', link: '' }, pngOnly = { raster: 'png', vector: '', link: '' };
const slide = n => f => f.slides[`slide${n}.xml`], layout = f => Object.values(f.slides).find(s => s.background && s.pictures.length === 1 && !s.charts.length);
const EXPECTED = [
  ['an SVG from a file has no false PNG', f => slide(1)(f).pictures[2], svgOnly],
  ['an SVG from data with a web link keeps both', f => slide(1)(f).pictures[1], { ...svgOnly, link: 'https://example.org/?a=1&amp;b=2' }],
  ['an SVG with a link to a slide keeps both', f => slide(1)(f).pictures[0], { ...svgOnly, link: 'slide2.xml' }],
  ['no two relationships share an Id', f => Object.values(f.slides).every(s => s.ids), true],
  ['the address of a picture link is escaped', f => slide(1)(f).escaped, true],
  ['a photo behind a chart is found', f => [slide(2)(f).ids, slide(2)(f).background], [true, pngOnly]],
  ['an SVG background is stored as an SVG', f => slide(3)(f).background, svgOnly],
  ['pictures of a layout are repaired too', f => [layout(f).background, layout(f).pictures], [svgOnly, [svgOnly]]],
  ['the workbook has the zeros of a chart, and its gaps', f => f.sheets[1].slice(1), ['A:a B:4', 'A:b B:0', 'A:c B:', 'A:d B:-7']],
  ['Infinity is a gap in the workbook and in the chart', f => [f.sheets[2].slice(1), /Infinity|NaN/.test(f.sheets[2].cache)], [['A:a B:4 C:0', 'A:b B:0 C:', 'A:c B: C:', 'A:d B:-7 C:2'], false]],
  ['a bubble at zero keeps its position', f => f.sheets[5].slice(1), ['A:1 B:4 C:1', 'A:0 B:0 C:2', 'A:3 B: C:', 'A:4 B:-7 C:3']],
  ['no workbook carries a table that nothing uses', f => Object.values(f.sheets).some(s => s.table), false],
  ['combined charts keep their zeros', f => f.sheets[6].slice(1), ['A:a B:4 C:0', 'A:b B:0 C:1', 'A:c B: C:', 'A:d B:-7 C:2']],
  ['a pie keeps its zero', f => f.sheets[7].slice(1), ['A:a B:4', 'A:b B:0', 'A:c B:1', 'A:d B:2']],
  ['a series called X-Axis keeps its name', f => f.sheets[7][0], 'A: B:X-Axis'],
  ['grouped categories stand in their own columns', f => [f.sheets[8], f.sheets[8].size], [['A: B: C:T D:U', 'A:G &amp; H B:m C:4 D:0', 'B:n C:0 D:1', 'A:H B:m &amp; o C: D:', 'B:n C:-7 D:2'], 'A1:D5']],
  ['three levels of categories, with the series names over their numbers', f => [f.sheets[9], f.sheets[9].size],
    [['A: B: C: D:Y &amp; Z E:X-Axis', 'A:Year 1 B:N C:A &amp; B D:1 E:0', 'C:June D:0 E:1e-9', 'B:S C:March D: E:', 'A:Year 2 C:June D:-2.15 E:2'], 'A1:E5']],
  ['a paragraph states its properties once', f => f.schema.paragraphs, true],
  ['the notes master stands before the slides', f => f.schema.masters, true],
  ['the notes master has its own theme', f => f.schema.themes, true],
  ['a 2-D chart has two axes', f => f.schema.axes, true],
  ['a line chart states its grouping', f => f.schema.grouping, true],
  ['only bars and bubbles have an inverted fill', f => f.schema.inverted, true],
  ['a value axis has no settings of a category axis', f => f.schema.values, true],
  ['markers and point colors come before labels', f => f.schema.order, true],
];
// True before and after.
const KEPT = [
  ['ordinary pictures and their links', f => slide(1)(f).pictures.slice(3).map(p => ({ ...p, link: p.link.replace('&amp;', '&') })), [{ ...pngOnly, link: 'https://example.org/photo?a=1&b=2' }, pngOnly, pngOnly]],
  ['charts on their slides', f => [1, 2, 3, 4].map(n => slide(n)(f).charts.length), [1, 1, 1, 6]],
  ['the numbers of a scatter chart', f => f.sheets[4].slice(1), ['A:1 B:4', 'A:0 B:0', 'A:3 B:', 'A:4 B:-7']],
  ['no media part is missing or left over', f => [f.spare, f.missing], [[], []]],
];

const same = (a, b) => { try { assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), b); return true; } catch { return false; } };

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pptxgenjs-repairs-'));
  let failed = 0;
  const check = (name, ok, detail) => { if (!ok) failed++; console.log(`  ${ok ? 'ok  ' : 'FAIL'} ${name}${ok ? '' : `\n       ${detail}`}`); };
  try {
    const stock = await build(dir), before = await facts(await JSZip.loadAsync(stock));
    const zip = await JSZip.loadAsync(stock), changed = await repairExport(zip);
    const repaired = await zip.generateAsync({ type: 'nodebuffer' }), after = await facts(await JSZip.loadAsync(repaired));
    for (const [name, look, want] of EXPECTED) {
      check(name, !same(look(before), want) && same(look(after), want),
        same(look(before), want) ? 'PptxGenJS no longer has this fault. Remove the repair in both skills.' : `got ${JSON.stringify(look(after))}`);
    }
    for (const [name, look, want] of KEPT) check(`unchanged: ${name}`, same(look(before), want) && same(look(after), want), `before ${JSON.stringify(look(before))}, after ${JSON.stringify(look(after))}`);

    const again = await JSZip.loadAsync(repaired);
    check('a second pass changes nothing', changed && !(await repairExport(again)), 'it reported a change');

    // Someone may add a real PNG for old viewers. It has to survive.
    const mixed = await JSZip.loadAsync(stock), rels = await mixed.file('ppt/slides/_rels/slide1.xml.rels').async('string');
    const third = (await mixed.file('ppt/slides/slide1.xml').async('string')).match(/<p:pic>[\s\S]*?<\/p:pic>/g)[2].match(/<a:blip r:embed="(\w+)"/)[1];
    mixed.file('ppt/' + rels.match(new RegExp(`Id="${third}"[^>]*Target="\\.\\./([^"]+)"`))[1], Buffer.from(PNG, 'base64'));
    await repairExport(mixed);
    check('a real PNG beside an SVG stays', same(slide(1)(await facts(mixed)).pictures[2], { ...svgOnly, raster: 'png' }), 'it was removed');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  console.log(failed ? `${failed} failed` : 'all repairs hold');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
