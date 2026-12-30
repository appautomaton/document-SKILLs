/**
 * Corrects the file that PptxGenJS 4.0.1 writes. Every repair here is for a fault of the library
 * itself. What a deck should look like is not decided here.
 *
 * Two skills carry an identical copy: documents/pptx/scripts and presentation/deck-design-ppt/masters.
 * Edit the one in documents, copy it to the other, and run pptxgenjs-repairs.test.js in both.
 *
 * It is written for fresh PptxGenJS exports only. A file saved by PowerPoint uses other part names
 * and may share parts on purpose. Running it twice changes nothing the second time.
 */
const JSZip = require('jszip');
const { createHash } = require('node:crypto');
const path = require('node:path');

const attribute = (tag, name) => tag.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1];
const relsOf = part => part.replace(/([^/]+)$/, '_rels/$1.rels');
const resolve = (part, target) => target.startsWith('/') ? target.slice(1) : path.posix.join(path.posix.dirname(part), target);

// ── Pictures, links and their relationships ──────────────────────────────────

// In Node, PptxGenJS cannot draw the PNG that goes beside an SVG. It writes a picture of a broken
// file instead (this is its hash), or a copy of the SVG named .png.
const BROKEN_PICTURE = '0db2447fffb75ae48f57c711c26783f619591d48b1713f997a7bc34626c95ff1';
const isSvg = bytes => /^\uFEFF?\s*(?:<\?[\s\S]*?\?>\s*|<!--[\s\S]*?-->\s*|<!DOCTYPE[^>[]*(?:\[[\s\S]*?\]\s*)?>\s*)*<(?:\w+:)?svg[\s>/]/i.test(bytes.toString('utf8', 0, 65536));
const svgExtension = id => '<a:extLst><a:ext uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}">' +
  `<asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main" r:embed="${id}"/></a:ext></a:extLst>`;

/**
 * Give every relationship of a slide its own Id. PptxGenJS numbers two of them wrongly:
 * a background image set after a chart or a link, and the link on an SVG picture.
 */
function separateIds(xml, rels) {
  const free = () => `rId${Math.max(...rels.map(r => +r.id.slice(3))) + 1}`;
  const shared = r => rels.some(other => other !== r && other.id === r.id);
  for (const r of rels) {
    if (!shared(r)) continue;
    const old = r.id;
    if (r.type === 'image' && /[^/]-image-\d+\.\w+$/.test(r.target)) {
      r.id = free();
      xml = xml.replace(/<p:bg>[\s\S]*?<\/p:bg>/, bg => bg.replace(`r:embed="${old}"`, `r:embed="${r.id}"`));
    } else if (r.type === 'hyperlink' || r.type === 'slide') {
      r.id = free();
      xml = xml.replace(/<a:hlink\w+\b[^>]*>/g, link => link.replace(`r:id="${old}"`, `r:id="${r.id}"`));
    }
  }
  return xml;
}

/**
 * Store an SVG picture the way PowerPoint has since March 2026: the SVG alone, without a PNG beside it.
 * PowerPoint for Windows 1611, for Mac 16.13 and later versions show it. A real PNG beside an SVG stays.
 */
async function repairPictures(zip, write, remove) {
  const renamed = new Map(), dropped = new Set();
  for (const part of zip.file(/^ppt\/(?:slides|slideLayouts|slideMasters)\/[^/]+\.xml$/)) {
    const relsFile = zip.file(relsOf(part.name));
    if (!relsFile) continue;
    const before = [await part.async('string'), await relsFile.async('string')];
    // The address of a link on a picture is the one text PptxGenJS does not escape.
    const source = before[1].replace(/&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[\da-f]+);)/gi, '&amp;');
    const rels = [...source.matchAll(/<Relationship\s[^>]*>/g)].map(([tag]) => ({
      tag, first: attribute(tag, 'Id'), id: attribute(tag, 'Id'), type: attribute(tag, 'Type').split('/').pop(), target: attribute(tag, 'Target'),
    }));
    let xml = separateIds(before[0], rels);

    for (const r of rels.filter(r => r.type === 'image')) {
      const bytes = await zip.file(resolve(part.name, r.target))?.async('nodebuffer');
      if (!bytes) continue;
      r.svg = isSvg(bytes);
      r.broken = createHash('sha256').update(bytes).digest('hex') === BROKEN_PICTURE;
    }
    const cut = new Set();
    xml = xml.replace(/<a:blip\b([^>]*?)(?:\/>|>([\s\S]*?)<\/a:blip>)/g, (blip, attributes, body = '') => {
      const id = attribute(attributes, 'r:embed'), picture = rels.find(r => r.id === id);
      if (!picture) return blip;
      const alone = attributes.replace(` r:embed="${id}"`, '');
      if (!body.includes('<asvg:svgBlip')) return picture.svg ? `<a:blip${alone}>${body}${svgExtension(id)}</a:blip>` : blip;
      if (!picture.svg && !picture.broken) return blip;
      cut.add(id);
      return `<a:blip${alone}>${body}</a:blip>`;
    });

    const kept = rels.filter(r => {
      if (!cut.has(r.id) || xml.includes(`"${r.id}"`)) return true;
      dropped.add(resolve(part.name, r.target));
      return false;
    });
    // An SVG given as data for a background is named .png. PptxGenJS declares the type for .svg in small letters only.
    for (const r of kept.filter(r => r.svg && !/\.svg$/.test(r.target))) {
      const name = r.target.replace(/\.\w*$/, '') + '.svg';
      renamed.set(resolve(part.name, r.target), resolve(part.name, name));
      r.target = name;
    }
    const after = [xml, source.replace(/(<Relationships[^>]*>)[\s\S]*(<\/Relationships>)/, (_, open, close) =>
      open + kept.map(r => r.tag.replace(` Id="${r.first}"`, ` Id="${r.id}"`).replace(/ Target="[^"]*"/, () => ` Target="${r.target}"`)).join('') + close)];
    if (after[0] !== before[0]) write(part.name, after[0]);
    if (after[1] !== before[1]) write(relsFile.name, after[1]);
  }

  for (const [from, to] of renamed) {
    write(to, await zip.file(from).async('nodebuffer'));
    remove(from);
  }
  if (!dropped.size) return;
  const used = new Set();
  for (const file of zip.file(/\.rels$/)) {
    const part = file.name.replace('_rels/', '').replace(/\.rels$/, '');
    for (const [, target] of (await file.async('string')).matchAll(/ Target="([^"]*)"/g)) used.add(resolve(part, target));
  }
  for (const name of dropped) if (!used.has(name)) remove(name);
}

// ── Chart data ───────────────────────────────────────────────────────────────

const column = n => (n > 26 ? column(Math.floor((n - 1) / 26)) : '') + String.fromCharCode(65 + (n - 1) % 26);
const number = letters => [...letters].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0);
const points = xml => [...xml.matchAll(/<c:pt idx="(\d+)">\s*<c:v>([^<]*)<\/c:v>/g)];

/**
 * Make the workbook behind a chart hold the numbers that the chart draws. PptxGenJS leaves the cell
 * of a zero empty, so "Edit Data" would show a gap, and with grouped categories it writes a gap as a
 * zero and puts the labels in the wrong cells. The names of the series follow the chart too. A size of zero in a bubble chart is lost in the chart
 * as well, so its cell stays empty. Such a bubble cannot be seen either way.
 */
function workbookLikeChart(sheet, strings, chart) {
  const cells = new Map();
  for (const [, , letters, first, cache] of chart.matchAll(/<c:(val|xVal|yVal|bubbleSize)>\s*<c:numRef>\s*<c:f>[^<]*?\$([A-Z]+)\$(\d+)[^<]*<\/c:f>([\s\S]*?)<\/c:numRef>/g)) {
    for (const [, i, value] of points(cache)) cells.set(letters + (+first + +i), value.trim());
  }
  sheet = sheet.replace(/<c r="([A-Z]+\d+)"><v>([^<]*)<\/v><\/c>/g, (cell, at, value) =>
    cells.has(at) && cells.get(at) !== value ? `<c r="${at}"><v>${cells.get(at)}</v></c>` : cell);

  // PptxGenJS turns the text "X-Axis" into "X-Values", so a name can be missing from the shared texts.
  const text = (at, value) => strings.includes(value) ? `<c r="${at}" t="s"><v>${strings.indexOf(value)}</v></c>` : `<c r="${at}" t="inlineStr"><is><t>${value}</t></is></c>`;
  const names = new Map([...chart.matchAll(/<c:tx>\s*<c:strRef>\s*<c:f>[^<]*?\$([A-Z]+)\$(\d+)<\/c:f>([\s\S]*?)<\/c:strRef>/g)].map(([, letters, r, cache]) => [letters + r, points(cache)[0]?.[2] ?? '']));
  sheet = sheet.replace(/<c r="([A-Z]+\d+)" t="s"><v>(\d+)<\/v><\/c>/g, (cell, at, i) => names.get(at) && names.get(at) !== strings[i] ? text(at, names.get(at)) : cell);

  const [, from, first, labels] = chart.match(/<c:multiLvlStrRef>\s*<c:f>[^<]*?\$([A-Z]+)\$(\d+)[^<]*<\/c:f>([\s\S]*?)<\/c:multiLvlStrRef>/) || [];
  if (labels) {
    // The chart lists the inner level first. In the sheet it is the last label column.
    const levels = [...labels.matchAll(/<c:lvl>([\s\S]*?)<\/c:lvl>/g)].map(([, level]) => new Map(points(level).map(([, i, name]) => [+i, name]))).reverse();
    sheet = sheet.replace(/(<row r="(\d+)"[^>]*>)([\s\S]*?)(<\/row>)/g, (row, open, r, body, close) => {
      const side = levels.map((level, k) => [column(number(from) + k) + r, +r < +first ? '' : level.get(r - first)]);
      const cells = +r < +first ? [...side, ...names] : side.filter(([, value]) => value);
      return open + cells.map(([at, value]) => text(at, value)).join('') + body.replace(/<c r="[A-Z]+\d+" t="(?:s"><v>\d+<\/v>|inlineStr"><is><t>[^<]*<\/t><\/is>)<\/c>/g, '') + close;
    });
  }
  // The stated size of the sheet leaves out columns of a chart with grouped categories.
  const used = [...sheet.matchAll(/<c r="([A-Z]+)(\d+)"/g)];
  const size = `A1:${column(Math.max(...used.map(([, letters]) => number(letters))))}${Math.max(...used.map(([, , r]) => +r))}`;
  return sheet.replace(/(<dimension ref=")[^"]*/, (_, open) => open + size);
}

// PptxGenJS adds a table that no sheet uses. Its range can be wrong, and a name such as "R&D" breaks its XML.
function dropUnusedTable(book, sheet) {
  if (!book.file('xl/tables/table1.xml') || sheet.includes('<tablePart')) return null;
  book.remove('xl/tables');
  return [
    ['[Content_Types].xml', xml => xml.replace(/\s*<Override PartName="\/xl\/tables\/[^>]*>/, '')],
    ['xl/worksheets/_rels/sheet1.xml.rels', xml => xml.replace(/<Relationship\s[^>]*\/relationships\/table"[^>]*>/, '')],
  ];
}

async function repairChartData(zip, write) {
  for (const part of zip.file(/^ppt\/charts\/chart\d+\.xml$/)) {
    const before = await part.async('string');
    // Infinity is not a number that a file can hold. It becomes a gap, as NaN already does.
    const chart = before.replace(/<c:numCache>[\s\S]*?<\/c:numCache>/g, numbers => numbers.replace(/<c:v>\s*(?:-?Infinity|NaN)\s*<\/c:v>/g, '<c:v></c:v>'));
    if (chart !== before) write(part.name, chart);
    const rels = await zip.file(relsOf(part.name))?.async('string');
    const target = rels?.match(/ Target="([^"]+\.xlsx)"/)?.[1];
    const file = target && zip.file(resolve(part.name, target));
    if (!file) continue;
    const book = await JSZip.loadAsync(await file.async('nodebuffer'));
    const sheet = await book.file('xl/worksheets/sheet1.xml').async('string');
    const strings = [...(await book.file('xl/sharedStrings.xml').async('string')).matchAll(/<si>\s*<t(?:\/>|[^>]*>([^<]*)<\/t>)\s*<\/si>/g)].map(([, text = '']) => text);
    const next = workbookLikeChart(sheet, strings, chart);
    const table = dropUnusedTable(book, sheet);
    if (next === sheet && !table) continue;
    book.file('xl/worksheets/sheet1.xml', next);
    for (const [name, change] of table || []) book.file(name, change(await book.file(name).async('string')));
    write(file.name, await book.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' }));
  }
}

// ── XML that breaks the schema ───────────────────────────────────────────────

/**
 * A paragraph states its properties once, at the start. PptxGenJS repeats them before every run.
 * It also writes a bullet size of 100%, the default, in a form that the schema rejects.
 */
function repairParagraphs(xml) {
  return xml.replace(/<a:buSzPct val="100000"\/>/g, '').replace(/<a:p>([\s\S]*?)<\/a:p>/g, (paragraph, body) => {
    const properties = body.match(/<a:pPr\b[^>]*?(?:\/>|>[\s\S]*?<\/a:pPr>)/g);
    if (!properties || (properties.length === 1 && body.startsWith(properties[0]))) return paragraph;
    return `<a:p>${properties[0]}${properties.reduce((rest, p) => rest.replace(p, ''), body)}</a:p>`;
  });
}

/**
 * Charts: a 2-D chart has two axes, and PptxGenJS names a third. A line chart has to state its grouping. Only bars
 * and bubbles have an inverted fill. Markers and single point colors come before the labels. A value axis has
 * no settings of a category axis.
 */
function repairChart(xml) {
  return xml.replace(/<c:(barChart|lineChart|areaChart|radarChart|scatterChart|bubbleChart)>([\s\S]*?)<\/c:\1>/g, (_, type, body) => {
    let axes = 0;
    body = body.replace(/<c:axId val="\d+"\/>/g, axis => ++axes <= 2 ? axis : '');
    if (type === 'lineChart' && !body.includes('<c:grouping ')) body = '<c:grouping val="standard"/>' + body;
    if (type !== 'barChart' && type !== 'bubbleChart') body = body.replace(/\s*<c:invertIfNegative [^>]*\/>/g, '');
    body = body.replace(/<c:ser>[\s\S]*?<\/c:ser>/g, series => {
      const labels = series.match(/<c:dLbls>[\s\S]*?<\/c:dLbls>/)?.[0];
      const early = labels && series.match(/<c:(marker|dPt)>[\s\S]*?<\/c:\1>/g);
      if (!early) return series;
      return early.reduce((rest, part) => rest.replace(part, ''), series).replace(labels, () => early.join('') + labels);
    });
    return `<c:${type}>${body}</c:${type}>`;
  }).replace(/<c:valAx>[\s\S]*?<\/c:valAx>/g, axis => axis.replace(/\s*<c:(?:auto|lblAlgn|lblOffset|noMultiLvlLbl|tickLblSkip|tickMarkSkip) val="[^"]*"\/>/g, ''));
}

/**
 * The list of notes masters stands before the list of slides. Every master has a theme of its own. PptxGenJS gives
 * the notes master the theme of the slide master, and PowerPoint then repairs the file when it opens.
 */
async function repairMasters(zip, write) {
  const name = 'ppt/presentation.xml', xml = await zip.file(name).async('string');
  const ordered = xml.replace(/(<p:sldIdLst>[\s\S]*?<\/p:sldIdLst>)(\s*)(<p:notesMasterIdLst>[\s\S]*?<\/p:notesMasterIdLst>)/, '$3$2$1');
  if (ordered !== xml) write(name, ordered);

  const notes = zip.file('ppt/notesMasters/_rels/notesMaster1.xml.rels'), slides = zip.file('ppt/slideMasters/_rels/slideMaster1.xml.rels');
  if (!notes || !slides) return;
  const rels = await notes.async('string'), [link, theme] = rels.match(/Target="\.\.\/theme\/(theme\d+\.xml)"/) || [];
  if (!link || !(await slides.async('string')).includes(link)) return;
  let n = 2;
  while (zip.file(`ppt/theme/theme${n}.xml`)) n++;
  write(`ppt/theme/theme${n}.xml`, await zip.file(`ppt/theme/${theme}`).async('nodebuffer'));
  write(notes.name, rels.replace(link, link.replace(theme, `theme${n}.xml`)));
  write('[Content_Types].xml', (await zip.file('[Content_Types].xml').async('string')).replace('</Types>',
    `<Override PartName="/ppt/theme/theme${n}.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/></Types>`));
}

async function repairSchema(zip, write) {
  for (const [parts, repair] of [
    [/^ppt\/(?:slides|slideLayouts|slideMasters|notesSlides|notesMasters)\/[^/]+\.xml$/, repairParagraphs],
    [/^ppt\/charts\/chart\d+\.xml$/, repairChart],
  ]) {
    for (const part of zip.file(parts)) {
      const xml = await part.async('string'), next = repair(xml);
      if (next !== xml) write(part.name, next);
    }
  }
  await repairMasters(zip, write);
}

/**
 * Repair an opened export. Returns whether anything changed, so that a caller can keep the original bytes.
 * @param {JSZip} zip
 */
async function repairExport(zip) {
  let changed = false;
  const write = (name, data) => { zip.file(name, data); changed = true; };
  const remove = name => { zip.remove(name); changed = true; };
  await repairPictures(zip, write, remove);
  await repairChartData(zip, write);
  await repairSchema(zip, write);
  return changed;
}

module.exports = { repairExport };
