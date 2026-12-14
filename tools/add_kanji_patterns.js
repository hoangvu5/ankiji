/* Adds every kanji in KanjiVG that app/static/_kanjicanvas.js does not know yet.
   Get kanjivg-<date>.xml.gz from https://github.com/KanjiVG/kanjivg/releases, unpack it, then:
   node tools/add_kanji_patterns.js path/to/kanjivg.xml
   Existing patterns stay as they are. commonKanji marks where the added ones start: the card grades
   common kanji against the common ones only, because rare lookalikes make them harder to recognise.
   Run it on the original file (first 2,213 kanji), not on one that already has additions.
   Patterns derive from KanjiVG (CC BY-SA 3.0). */
"use strict";
const fs = require("fs");
const path = require("path");

const LIB = path.join(__dirname, "..", "app", "static", "_kanjicanvas.js");
const KANJI = /^[㐀-䶿一-鿿\uf900-\ufaff々〆\u{20000}-\u{3ffff}]$/u;
const STEP = 2;      // sampling distance, close to what a finger on the pad produces
const FEATURE = 20;  // must match extractFeatures() in the card template

function loadLib(src) {
  const win = {};
  new Function("window", "document", "var KanjiCanvas;" +
    "Object.defineProperty(window, 'KanjiCanvas', { set: function (v) { KanjiCanvas = v; }, get: function () { return KanjiCanvas; } });" +
    src)(win, { addEventListener() {} });
  return win.KanjiCanvas;
}

/* KanjiVG strokes only use M, C and S (absolute and relative). */
function strokePoints(d) {
  const tokens = d.match(/[a-zA-Z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/g);
  let i = 0, cmd = "", x = 0, y = 0, cx = 0, cy = 0;
  const out = [];
  const num = () => {
    const n = Number(tokens[i++]);
    if (!Number.isFinite(n)) throw new Error("Bad path: " + d);
    return n;
  };
  while (i < tokens.length) {
    if (/[a-zA-Z]/.test(tokens[i])) cmd = tokens[i++];
    const ox = cmd === cmd.toLowerCase() ? x : 0, oy = cmd === cmd.toLowerCase() ? y : 0;
    const kind = cmd.toUpperCase();
    if (kind === "M") {
      x = ox + num(); y = oy + num(); cx = x; cy = y;
      out.push([x, y]);
    } else if (kind === "C" || kind === "S") {
      const x1 = kind === "C" ? ox + num() : 2 * x - cx, y1 = kind === "C" ? oy + num() : 2 * y - cy;
      const x2 = ox + num(), y2 = oy + num(), x3 = ox + num(), y3 = oy + num();
      for (let k = 1; k <= 100; k++) {
        const t = k / 100, u = 1 - t;
        out.push([u * u * u * x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3,
                  u * u * u * y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3]);
      }
      x = x3; y = y3; cx = x2; cy = y2;
    } else throw new Error("Unsupported path command " + cmd + ": " + d);
  }
  const scaled = out.map(p => [p[0] * 256 / 109, p[1] * 256 / 109]);
  const kept = [scaled[0]];
  for (const p of scaled) {
    const last = kept[kept.length - 1];
    if (Math.hypot(p[0] - last[0], p[1] - last[1]) >= STEP) kept.push(p);
  }
  kept.push(scaled[scaled.length - 1]);
  return kept;
}

function readKanjiVG(xml) {
  const all = new Map();
  for (const m of xml.matchAll(/<kanji id="kvg:kanji_([0-9a-f]+)">([\s\S]*?)<\/kanji>/g)) {
    const ch = String.fromCodePoint(parseInt(m[1], 16));
    if (!KANJI.test(ch)) continue;
    const strokes = [...m[2].matchAll(/<path [^>]*\bd="([^"]+)"/g)].map(p => strokePoints(p[1]));
    if (strokes.length) all.set(ch, strokes);
  }
  return all;
}

function features(KC, strokes) {
  KC.recordedPattern_build = strokes;
  return KC.extractFeatures(KC.momentNormalize("build"), FEATURE);
}

function main() {
  const src = fs.readFileSync(LIB, "utf8");
  const KC = loadLib(src);
  if (KC.commonKanji) throw new Error("This file already has added kanji, start from the original one.");
  const known = new Set(KC.refPatterns.map(p => p[0]));
  const added = [];
  for (const [ch, strokes] of readKanjiVG(fs.readFileSync(process.argv[2], "utf8"))) {
    if (known.has(ch)) continue;
    const f = features(KC, strokes).map(s => s.map(p => p.map(Math.round)));
    if (f.flat(2).some(n => !Number.isFinite(n))) throw new Error("Bad pattern for " + ch);
    added.push([ch, f.length, f]);
  }
  if (added.length) {
    fs.writeFileSync(LIB, src.trimEnd() + "\nKanjiCanvas.commonKanji=KanjiCanvas.refPatterns.length;" +
      "\nKanjiCanvas.refPatterns.push(" + JSON.stringify(added).slice(1, -1) + ");\n");
  }
  console.log("Known before: " + known.size + ", added: " + added.length);
}

if (require.main === module) main();
module.exports = { loadLib, readKanjiVG, features };
