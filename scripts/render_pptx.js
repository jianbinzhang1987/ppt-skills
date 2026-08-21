#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const os = require('os');

function loadPptxGenJS() {
  const candidates = [];
  try {
    return require('pptxgenjs');
  } catch (_) {}

  if (process.env.PPTXGENJS_PATH) candidates.push(process.env.PPTXGENJS_PATH);
  candidates.push('/usr/local/lib/node_modules/pptxgenjs');
  candidates.push('/opt/homebrew/lib/node_modules/pptxgenjs');

  const runtimeRoot = path.join(os.homedir(), '.cache', 'codex-runtimes');
  if (fs.existsSync(runtimeRoot)) {
    for (const entry of fs.readdirSync(runtimeRoot).sort()) {
      candidates.push(path.join(runtimeRoot, entry, 'dependencies', 'node', 'node_modules', 'pptxgenjs'));
    }
  }

  for (const candidate of candidates) {
    try {
      if (candidate && fs.existsSync(candidate)) return require(candidate);
    } catch (_) {}
  }

  const error = new Error(
    'pptxgenjs is unavailable. Install it in the project, expose it globally, or set PPTXGENJS_PATH to an existing module directory.'
  );
  error.code = 'PPTXGENJS_UNAVAILABLE';
  throw error;
}

const pptxgen = loadPptxGenJS();
const enumProbe = new pptxgen();
const ShapeType = pptxgen.ShapeType || enumProbe.ShapeType;
const ChartType = pptxgen.ChartType || enumProbe.ChartType;

const SLIDE_W = 13.333;
const SLIDE_H = 7.5;

function loadJson(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

function color(value, fallback = '1B1D21') {
  if (!value) return fallback;
  return String(value).replace(/^#/, '').toUpperCase();
}

function nbox(box) {
  return {
    x: box.x * SLIDE_W,
    y: box.y * SLIDE_H,
    w: box.w * SLIDE_W,
    h: box.h * SLIDE_H,
  };
}

function mapLocal(local, parent) {
  return {
    x: parent.x + local.x * parent.w,
    y: parent.y + local.y * parent.h,
    w: local.w * parent.w,
    h: local.h * parent.h,
  };
}

function textFit(fontSize, min = 10, max = 44) {
  return Math.max(min, Math.min(max, fontSize));
}

function addText(slide, text, box, opts = {}) {
  if (!text || !box) return;
  slide.addText(String(text), {
    ...nbox(box),
    margin: 0,
    breakLine: false,
    valign: opts.valign || 'mid',
    align: opts.align || 'left',
    fontFace: opts.fontFace,
    fontSize: opts.fontSize || 16,
    bold: !!opts.bold,
    color: opts.color,
    isTextBox: true,
    paraSpaceAfterPt: opts.paraSpaceAfterPt || 0,
  });
}

function addRect(slide, box, opts = {}) {
  slide.addShape(ShapeType.rect, {
    ...nbox(box),
    rectRadius: opts.radius || 0,
    fill: { color: opts.fill || 'FFFFFF', transparency: opts.transparency ?? 100 },
    line: { color: opts.line || 'D6DCE3', width: opts.lineWidth || 1 },
  });
}

function lineCenter(box) {
  const b = nbox(box);
  return { x: b.x + b.w / 2, y: b.y + b.h / 2 };
}

function addLine(slide, fromBox, toBox, opts = {}) {
  const a = lineCenter(fromBox);
  const b = lineCenter(toBox);
  slide.addShape(ShapeType.line, {
    x: a.x,
    y: a.y,
    w: b.x - a.x,
    h: b.y - a.y,
    line: {
      color: opts.color || '9AA4AF',
      width: opts.width || 1.2,
      beginArrowType: opts.beginArrowType || 'none',
      endArrowType: opts.endArrowType || 'triangle',
    },
  });
}

function resultForSlide(deck, slideId, requestType) {
  const requests = new Map((deck.resolution_requests || []).map(r => [r.id, r]));
  for (const result of deck.resolution_results || []) {
    if (result.slide_id !== slideId || result.status !== 'resolved') continue;
    const request = requests.get(result.request_id);
    if (!request) continue;
    if (!requestType || request.request_type === requestType) return result;
  }
  return null;
}

function fontSystem(brand) {
  const type = brand?.tokens?.typography || {};
  return {
    display: type.display?.family || type.title?.family || 'Arial',
    title: type.title?.family || type.display?.family || 'Arial',
    body: type.body?.family || 'Arial',
    caption: type.caption?.family || type.body?.family || 'Arial',
  };
}

function palette(brand) {
  const c = brand?.tokens?.colors || {};
  return {
    background: color(c.surface || c.background, 'FFFFFF'),
    primary: color(c.brand_primary || c.primary, '265F9E'),
    accent: color(c.brand_accent || c.accent, '4F8FCB'),
    text: color(c.text_primary, '17191C'),
    muted: color(c.text_secondary, '69717A'),
    line: color(c.line, 'D6DCE3'),
    positive: color(c.positive, '317A58'),
    warning: color(c.warning, 'B87333'),
  };
}

function addClaim(slide, slideData, regions, fonts, colors) {
  const claim = slideData.claim?.text;
  if (!claim) return;
  const region = regions.headline || regions.primary;
  if (!region) return;
  const isStage = slideData.expression?.id === 'stage-statement';
  addText(slide, claim, region, {
    fontFace: isStage ? fonts.display : fonts.title,
    fontSize: isStage ? 30 : 22,
    bold: true,
    color: colors.text,
    valign: 'mid',
    align: isStage ? 'center' : 'left',
  });
}

function renderMessage(slide, slideData, contract, regions, fonts, colors) {
  const content = contract.content || {};
  if (contract.expression_id === 'stage-statement') return;

  if (content.purpose) {
    const targetName = Object.entries(contract.region_bindings || {})
      .find(([, binding]) => binding.content === 'purpose')?.[0];
    const target = targetName && regions[targetName];
    if (target) {
      const lines = Object.values(content.purpose).filter(Boolean).join('\n');
      addText(slide, lines, target, {
        fontFace: fonts.body,
        fontSize: 15,
        color: colors.muted,
        valign: 'top',
      });
    }
  }

  const decision = content.decision;
  if (decision && regions.primary) {
    const p = regions.primary;
    const questionBox = { x: p.x, y: p.y, w: p.w, h: Math.min(0.18, p.h * 0.28) };
    addText(slide, decision.question, questionBox, {
      fontFace: fonts.title,
      fontSize: 17,
      bold: true,
      color: colors.text,
      valign: 'top',
    });
    const asks = decision.asks || [];
    const baseY = questionBox.y + questionBox.h + 0.02;
    const remaining = Math.max(0.05, p.y + p.h - baseY);
    const rowH = remaining / Math.max(1, asks.length);
    asks.forEach((ask, index) => {
      const row = { x: p.x, y: baseY + index * rowH, w: p.w, h: rowH * 0.86 };
      addRect(slide, row, { fill: colors.primary, transparency: 94, line: colors.line });
      addText(slide, `${String(index + 1).padStart(2, '0')}  ${ask.label}`, {
        x: row.x + 0.018, y: row.y + 0.006, w: row.w - 0.036, h: row.h - 0.012,
      }, {
        fontFace: fonts.body,
        fontSize: 14,
        bold: false,
        color: colors.text,
      });
    });
  }

  if (content.actions && regions.secondary) {
    const box = regions.secondary;
    const rowH = box.h / Math.max(1, content.actions.length);
    content.actions.forEach((action, index) => {
      const row = { x: box.x, y: box.y + index * rowH, w: box.w, h: rowH * 0.9 };
      addText(slide, `${action.text}\n${(action.owners || []).join(', ')} · ${action.status}`, row, {
        fontFace: fonts.body,
        fontSize: 12,
        color: colors.muted,
        valign: 'top',
      });
    });
  }
}

function chartType(contract) {
  switch (contract.chart_kind) {
    case 'line':
    case 'scenario_lines':
      return ChartType.line;
    case 'scatter_interval':
      return ChartType.scatter;
    case 'waterfall':
      return ChartType.bar;
    case 'benchmark_bar':
    default:
      return ChartType.bar;
  }
}

function renderChart(slide, slideData, contract, regions, deck, fonts, colors) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: chart has no primary region`);
  const result = resultForSlide(deck, slideData.slide_id, 'chart_series');
  if (!result) throw new Error(`${slideData.slide_id}: render-ready chart has no resolved chart_series Result`);
  const series = result.payload?.series || [];
  if (!series.length) throw new Error(`${slideData.slide_id}: chart result has no series`);

  const data = series.map(s => ({
    name: s.label,
    labels: s.points.map(p => String(p.x)),
    values: s.points.map(p => Number(p.y)),
  }));
  const box = nbox(primary);
  slide.addChart(chartType(contract), data, {
    ...box,
    showTitle: false,
    showLegend: series.length > 1,
    legendPos: 'b',
    showValue: false,
    showCatName: false,
    catAxisLabelFontFace: fonts.caption,
    catAxisLabelFontSize: 10,
    valAxisLabelFontFace: fonts.caption,
    valAxisLabelFontSize: 10,
    showCatName: false,
    chartColors: [colors.primary, colors.accent, colors.positive, colors.warning],
    showValue: contract.chart_kind === 'benchmark_bar',
    showCategoryName: false,
    showSerName: false,
    border: { color: colors.line, pt: 0.5 },
    showLegendKey: false,
    showPercent: false,
  });
}

function renderMetric(slide, slideData, contract, regions, deck, fonts, colors) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: metric has no primary region`);
  let value = contract.value;
  if (!value) {
    const result = resultForSlide(deck, slideData.slide_id, 'metric_value');
    if (!result) throw new Error(`${slideData.slide_id}: render-ready metric has no resolved metric_value Result`);
    value = { value: result.payload.value, unit: result.payload.unit || '' };
  }
  const local = contract.layout?.value_box || { x: 0.12, y: 0.12, w: 0.76, h: 0.34 };
  const box = mapLocal(local, primary);
  addText(slide, `${value.value}${value.unit ? ` ${value.unit}` : ''}`, box, {
    fontFace: fonts.display,
    fontSize: 40,
    bold: true,
    color: colors.primary,
    align: 'center',
    valign: 'mid',
  });

  const benchmark = contract.benchmark || resultForSlide(deck, slideData.slide_id, 'metric_value')?.payload?.benchmark;
  if (benchmark?.label && contract.layout?.support_box) {
    addText(slide, benchmark.label, mapLocal(contract.layout.support_box, primary), {
      fontFace: fonts.caption,
      fontSize: 13,
      color: colors.muted,
      align: 'center',
    });
  }
}

function renderAsset(slide, slideData, contract, regions, deck) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: asset has no primary region`);
  const result = resultForSlide(deck, slideData.slide_id, 'asset_binding');
  if (!result) throw new Error(`${slideData.slide_id}: render-ready asset has no resolved asset_binding Result`);
  const assetPath = result.payload?.path;
  if (!assetPath || !fs.existsSync(assetPath)) {
    throw new Error(`${slideData.slide_id}: resolved asset path does not exist: ${assetPath}`);
  }
  slide.addImage({ path: assetPath, ...nbox(primary) });
}

function renderDiagram(slide, slideData, contract, regions, fonts, colors) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: diagram has no primary region`);
  const nodes = contract.graph?.nodes || [];
  const nodeById = new Map(nodes.map(node => [node.id, node]));

  for (const edge of contract.graph?.edges || []) {
    const a = nodeById.get(edge.from);
    const b = nodeById.get(edge.to);
    if (!a || !b) continue;
    addLine(slide, mapLocal(a.box, primary), mapLocal(b.box, primary), { color: colors.line });
  }
  for (const node of nodes) {
    const box = mapLocal(node.box, primary);
    addRect(slide, box, { fill: colors.primary, transparency: 93, line: colors.primary, lineWidth: 1.1 });
    addText(slide, node.label || node.id, {
      x: box.x + 0.008, y: box.y + 0.006, w: box.w - 0.016, h: box.h - 0.012,
    }, {
      fontFace: fonts.body,
      fontSize: 11,
      color: colors.text,
      align: 'center',
      valign: 'mid',
    });
  }
}

function renderTimeline(slide, slideData, contract, regions, fonts, colors) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: timeline has no primary region`);
  const p = nbox(primary);
  const y = p.y + p.h * 0.55;
  slide.addShape(ShapeType.line, {
    x: p.x + 0.25, y, w: p.w - 0.5, h: 0,
    line: { color: colors.primary, width: 1.6 },
  });
  for (const item of contract.items || []) {
    const box = mapLocal(item.box, primary);
    addRect(slide, box, { fill: colors.primary, transparency: 94, line: colors.primary });
    addText(slide, item.label, {
      x: box.x + 0.006, y: box.y + 0.004, w: box.w - 0.012, h: box.h - 0.008,
    }, {
      fontFace: fonts.body,
      fontSize: 10.5,
      color: colors.text,
      align: 'center',
      valign: 'mid',
    });
  }
}

function renderMatrix(slide, slideData, contract, regions, fonts, colors) {
  const strategy = contract.layout?.strategy;
  if (strategy === 'table_grid') {
    const primary = regions.primary;
    if (!primary) throw new Error(`${slideData.slide_id}: matrix grid has no primary region`);
    const comparison = contract.comparison;
    const headers = [''].concat((comparison.dimensions || []).map(d => d.label));
    const rows = [headers];
    for (const item of comparison.items || []) {
      const values = comparison.dimensions.map(d => {
        const value = item.values?.[d.id];
        if (value && typeof value === 'object') return value.label ?? value.value ?? '';
        return value ?? '';
      });
      rows.push([item.label].concat(values));
    }
    slide.addTable(rows, {
      ...nbox(primary),
      border: { type: 'solid', color: colors.line, pt: 0.75 },
      fill: colors.background,
      color: colors.text,
      fontFace: fonts.body,
      fontSize: 10,
      margin: 0.04,
      rowH: 0.45,
      bold: false,
      autoFit: false,
    });
    return;
  }

  if (strategy === 'split_comparison') {
    const itemMap = contract.layout?.split?.item_region_map || {};
    const items = new Map((contract.comparison?.items || []).map(item => [item.id, item]));
    for (const [itemId, regionName] of Object.entries(itemMap)) {
      const region = regions[regionName];
      const item = items.get(itemId);
      if (!region || !item) continue;
      addRect(slide, region, { fill: colors.primary, transparency: 96, line: colors.line });
      const values = Object.values(item.values || {}).map(v => {
        if (v && typeof v === 'object') return v.label ?? v.value ?? '';
        return v;
      }).filter(v => v !== '' && v != null);
      addText(slide, `${item.label}\n${values.join('\n')}`, {
        x: region.x + 0.015, y: region.y + 0.012, w: region.w - 0.03, h: region.h - 0.024,
      }, {
        fontFace: fonts.body,
        fontSize: 12,
        color: colors.text,
        valign: 'top',
      });
    }
    return;
  }

  if (strategy === 'risk_scatter') {
    const primary = regions.primary;
    if (!primary) throw new Error(`${slideData.slide_id}: risk matrix has no primary region`);
    addRect(slide, primary, { fill: colors.warning, transparency: 97, line: colors.line });
    const p = nbox(primary);
    for (const item of contract.risk?.items || []) {
      const x = p.x + (item.position?.x ?? 0.5) * p.w;
      const y = p.y + (item.position?.y ?? 0.5) * p.h;
      slide.addShape(ShapeType.ellipse, {
        x: x - 0.08, y: y - 0.08, w: 0.16, h: 0.16,
        fill: { color: colors.warning },
        line: { color: colors.warning },
      });
      slide.addText(item.label, {
        x: x + 0.1, y: y - 0.08, w: 1.6, h: 0.24,
        fontFace: fonts.caption, fontSize: 9, color: colors.text, margin: 0,
      });
    }
  }
}

function renderFramework(slide, slideData, contract, regions, fonts, colors) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: framework has no primary region`);
  const boxes = contract.local_layout?.item_boxes || [];
  (contract.items || []).forEach((item, index) => {
    const local = boxes[index];
    if (!local) return;
    const box = mapLocal(local, primary);
    addRect(slide, box, { fill: colors.primary, transparency: 95, line: colors.line });
    addText(slide, item.label, {
      x: box.x + 0.01, y: box.y + 0.008, w: box.w - 0.02, h: item.description ? box.h * 0.35 : box.h - 0.016,
    }, {
      fontFace: fonts.title,
      fontSize: 12,
      bold: true,
      color: colors.text,
      align: 'center',
    });
    if (item.description) {
      addText(slide, item.description, {
        x: box.x + 0.012, y: box.y + box.h * 0.4, w: box.w - 0.024, h: box.h * 0.55,
      }, {
        fontFace: fonts.body,
        fontSize: 10.5,
        color: colors.muted,
        valign: 'top',
      });
    }
  });
}

function renderDocument(slide, slideData, contract, regions, deck, fonts, colors) {
  const primary = regions.primary;
  if (!primary) throw new Error(`${slideData.slide_id}: document has no primary region`);
  const result = resultForSlide(deck, slideData.slide_id, 'document_content');
  const entries = result?.payload?.entries || contract.entries || [];
  const lines = entries.map(entry => {
    if (entry.mode === 'summary') return `${entry.text}\n${entry.source_ref}${entry.locator ? ` · ${entry.locator}` : ''}`;
    return `${entry.source_ref}${entry.locator ? ` · ${entry.locator}` : ''}`;
  });
  addText(slide, lines.join('\n\n'), primary, {
    fontFace: fonts.body,
    fontSize: 11,
    color: colors.text,
    valign: 'top',
  });
}

function renderSlide(pptx, slideData, deck, brand) {
  const slide = pptx.addSlide();
  const colors = palette(brand);
  const fonts = fontSystem(brand);
  slide.background = { color: colors.background };

  const regions = slideData.region_layout.regions;
  addClaim(slide, slideData, regions, fonts, colors);

  const internal = slideData.internal_contract;
  const compiler = internal.compiler;
  const contract = internal.contract;

  switch (compiler) {
    case 'message': renderMessage(slide, slideData, contract, regions, fonts, colors); break;
    case 'chart': renderChart(slide, slideData, contract, regions, deck, fonts, colors); break;
    case 'metric': renderMetric(slide, slideData, contract, regions, deck, fonts, colors); break;
    case 'asset': renderAsset(slide, slideData, contract, regions, deck); break;
    case 'diagram': renderDiagram(slide, slideData, contract, regions, fonts, colors); break;
    case 'timeline': renderTimeline(slide, slideData, contract, regions, fonts, colors); break;
    case 'matrix': renderMatrix(slide, slideData, contract, regions, fonts, colors); break;
    case 'framework': renderFramework(slide, slideData, contract, regions, fonts, colors); break;
    case 'document': renderDocument(slide, slideData, contract, regions, deck, fonts, colors); break;
    default:
      throw new Error(`${slideData.slide_id}: unsupported internal compiler=${compiler}`);
  }

  // Page number is structural, not presentation content.
  slide.addText(String(slideData.order).padStart(2, '0'), {
    x: 12.75, y: 7.13, w: 0.35, h: 0.16,
    margin: 0,
    fontFace: fonts.caption,
    fontSize: 8,
    color: colors.muted,
    align: 'right',
  });
  return slide;
}

async function main() {
  const [compiledPath, brandPath, outputPath] = process.argv.slice(2);
  if (!compiledPath || !brandPath || !outputPath) {
    console.error('Usage: render_pptx.js <compiled-deck.json> <brand-pack.json> <output.pptx>');
    process.exit(2);
  }

  const deck = loadJson(compiledPath);
  const brand = loadJson(brandPath);
  if (deck.build_status !== 'render_ready') {
    throw new Error(`Native PPTX renderer requires build_status=render_ready; got=${deck.build_status}`);
  }
  for (const slide of deck.slides || []) {
    if (!['not_required', 'verified'].includes(slide.promotion_status)) {
      throw new Error(`${slide.slide_id}: promotion_status=${slide.promotion_status} is not renderable`);
    }
  }

  const pptx = new pptxgen();
  pptx.layout = 'LAYOUT_WIDE';
  pptx.author = 'ppt-skills Presentation Design Compiler';
  pptx.subject = deck.deck_id;
  pptx.title = deck.deck_id;
  pptx.company = 'ppt-skills';
  pptx.lang = 'zh-CN';
  pptx.theme = {
    headFontFace: fontSystem(brand).title,
    bodyFontFace: fontSystem(brand).body,
    lang: 'zh-CN',
  };

  for (const slideData of deck.slides || []) {
    renderSlide(pptx, slideData, deck, brand);
  }

  fs.mkdirSync(path.dirname(path.resolve(outputPath)), { recursive: true });
  await pptx.writeFile({ fileName: path.resolve(outputPath) });
}

main().catch(error => {
  console.error(error && error.stack ? error.stack : String(error));
  process.exit(1);
});
