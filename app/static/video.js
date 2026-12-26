// Makes the explanation into a short MP4 to share. It is made here, in the reader's own browser: the
// paper isn't sent anywhere again, and the voice is the sound the page already has.

const W = 720, H = 1280, FPS = 24, RATE = 48000;
const TOP = 96, BAND = 62, DESK = 750;  // the paper is between TOP and DESK, the words below. A scam letter has a red band under TOP
const COVER = 1.4, MOVE = 0.6, SWEEP = 0.5, GAP = 0.4, END = 2.8;  // seconds
const INK = "#17211c", SOFT = "#55625b", MARK = "#ffe14d", RED = "#b91f2a";
const UI = '"Anek Bangla", "Noto Sans Bengali", "Nirmala UI", "Kohinoor Bangla", sans-serif';

// ---------- can this browser do it? ----------

const SOUND = { codec: "mp4a.40.2", sampleRate: RATE, numberOfChannels: 1, bitrate: 96000 };

async function pictureCodec() {
  for (const codec of ["avc1.64001f", "avc1.4d001f", "avc1.42001f"]) {
    const config = { codec, width: W, height: H, framerate: FPS, bitrate: 700000, avc: { format: "avc" } };
    if ((await VideoEncoder.isConfigSupported(config).catch(() => ({}))).supported) return config;
  }
  return null;
}

export async function canMakeVideo() {
  if (!window.VideoEncoder || !window.AudioEncoder || !window.OfflineAudioContext) return false;
  return !!(await pictureCodec()) && !!(await AudioEncoder.isConfigSupported(SOUND).catch(() => ({}))).supported;
}

// ---------- drawing ----------

const clamp = (x, low = 0, high = 1) => Math.min(high, Math.max(low, x));
const ease = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
const mix = (a, b, x) => a + (b - a) * x;

// Amounts and dates get the marker, as on the paper.
const BIG = /[০-৯][০-৯,.]*(?:\s(?:হাজার|লাখ|কোটি))?\sটাকা|[০-৯]{1,2}\s(?:জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগস্ট|সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর)(?:\s[০-৯]{4})?|[০-৯]{1,2}\/[০-৯]{1,2}\/[০-৯]{2,4}/g;

function layOut(ctx, text, { width, height, big, small, weight }) {
  text = text.normalize("NFC").replace(/\s+/g, " ").trim();
  const strong = [...text.matchAll(new RegExp(BIG.source.normalize("NFC"), "g"))].map((m) => [m.index, m.index + m[0].length]);
  let at = 0;
  const words = text.split(" ").map((word) => {
    const from = at;
    at += word.length + 1;
    return { word, strong: strong.some(([a, b]) => from < b && from + word.length > a) };
  });
  for (let size = big; ; size -= 2) {
    ctx.font = `${weight} ${size}px ${UI}`;
    const space = ctx.measureText(" ").width;
    const lines = [[]];
    let x = 0;
    for (const w of words) {
      const wide = ctx.measureText(w.word).width;
      if (x && x + wide > width) { lines.push([]); x = 0; }
      lines.at(-1).push({ ...w, x, wide });
      x += wide + space;
    }
    if (size <= small || lines.length * size * 1.4 <= height) return { size, weight, lines, height: lines.length * size * 1.4 };
  }
}

function drawWords(ctx, block, x, y, color = INK) {
  ctx.font = `${block.weight} ${block.size}px ${UI}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  block.lines.forEach((line, n) => {
    const base = y + (n + 0.72) * block.size * 1.4;
    line.forEach((w, i) => {
      if (!w.strong) return;
      const next = line[i + 1]?.strong ? line[i + 1].x : w.x + w.wide + block.size * 0.08;
      ctx.fillStyle = MARK;
      ctx.fillRect(x + w.x - block.size * 0.08, base - block.size * 0.86, next - w.x + block.size * 0.08, block.size * 1.14);
    });
    ctx.fillStyle = color;
    for (const w of line) ctx.fillText(w.word, x + w.x, base);
  });
}

// Where to look: the middle of the view, in the page's own pixels, and how much to enlarge it.
function look(pages, places, top) {
  const page = places[0]?.page ?? pages.findIndex(Boolean);
  const img = pages[page];
  if (!img) return null;
  const w = img.naturalWidth, h = img.naturalHeight, tall = DESK - top;
  if (!places.length) return { page, x: w / 2, y: h / 2, zoom: Math.min((W - 150) / w, (tall - 60) / h), rects: [] };
  const rects = places.filter((p) => p.page === page).flatMap((p) => p.rects).map(([a, b, c, d]) => [a * w, b * h, c * w, d * h]);
  const [x0, y0, x1, y1] = [0, 1, 2, 3].map((i) => Math[i < 2 ? "min" : "max"](...rects.map((r) => r[i])));
  const zoom = clamp(Math.min((W - 70) / (x1 - x0), (tall * 0.7) / (y1 - y0)), (W / w) * 0.94, (W / w) * 1.8);
  // Keep the page in view, with a little of the desk at its edges.
  const inside = (at, half, size) => (size < 2 * half ? size / 2 : clamp(at, half - 24 / zoom, size - half + 24 / zoom));
  const y = (y1 - y0) * zoom > tall - 40 ? y0 + (tall / 2 - 40) / zoom : (y0 + y1) / 2;
  return { page, x: inside((x0 + x1) / 2, W / 2 / zoom, w), y: inside(y, tall / 2 / zoom, h), zoom, rects };
}

function drawPaper(ctx, pages, eye, { top, sweep = 0, tilt = 0, alpha = 1, ink = MARK }) {
  const img = pages[eye.page];
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(W / 2, (top + DESK) / 2);
  ctx.rotate(tilt);
  ctx.scale(eye.zoom, eye.zoom);
  ctx.translate(-eye.x, -eye.y);
  ctx.shadowColor = "#0007";
  ctx.shadowBlur = 34;
  ctx.shadowOffsetY = 12;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, img.naturalWidth, img.naturalHeight);
  ctx.shadowColor = "transparent";
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, 0, 0);
  ctx.globalCompositeOperation = "multiply";
  ctx.fillStyle = ink;
  ctx.beginPath();
  eye.rects.forEach(([a, b, c, d], i) => ctx.rect(a - 4, b - 2, (c - a + 8) * clamp(sweep * eye.rects.length - i), d - b + 4));
  ctx.fill();  // all at once, or it is darker where two lines touch
  ctx.restore();
}

function drawBrand(ctx, x, y, size, color) {
  ctx.font = `800 ${size}px ${UI}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  const wide = ctx.measureText("কাগজ").width;
  ctx.fillStyle = MARK;
  ctx.fillRect(x, y - size * 0.86, wide + size * 0.24, size * 1.16);
  ctx.fillStyle = INK;
  ctx.fillText("কাগজ", x + size * 0.12, y);
  ctx.fillStyle = color;
  ctx.fillText("বুঝি", x + wide + size * 0.46, y);
  return wide + size * 0.46 + ctx.measureText("বুঝি").width;
}

function drawLeaf(ctx, [month, day, weekday], x, y, scale) {
  ctx.save();
  ctx.translate(x + 85, y + 95);
  ctx.scale(scale, scale);
  ctx.translate(-85, -95);
  ctx.shadowColor = "#0005";
  ctx.shadowBlur = 20;
  ctx.shadowOffsetY = 6;
  ctx.fillStyle = "#fff";
  ctx.beginPath();
  ctx.roundRect(0, 0, 170, 190, 16);
  ctx.fill();
  ctx.shadowColor = "transparent";
  ctx.clip();
  ctx.fillStyle = RED;
  ctx.fillRect(0, 0, 170, 50);
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  ctx.fillStyle = "#fff";
  ctx.font = `700 27px ${UI}`;
  ctx.fillText(month, 85, 35);
  ctx.fillStyle = INK;
  ctx.font = `800 86px ${UI}`;
  ctx.fillText(day, 85, 132);
  ctx.fillStyle = SOFT;
  ctx.font = `500 24px ${UI}`;
  ctx.fillText(weekday, 85, 172);
  ctx.restore();
}

// ---------- the film: a cover, one scene for each sentence, and an end ----------

function director(ctx, { scenes, pages, scam, title, sender, total }) {
  const desk = scam ? "#5c1218" : "#123c32", ink = scam ? "#ff9d9d" : MARK, top = scam ? TOP + BAND : TOP;
  const cover = look(pages, [], top);
  const eyes = scenes.map((s) => look(pages, s.places, top) ?? cover);
  const words = scenes.map((s) => layOut(ctx, s.caption || s.text, { width: W - 96, height: 330, big: 52, small: 30, weight: 600 }));
  const name = layOut(ctx, title, { width: W - 96, height: 240, big: 76, small: 40, weight: 800 });
  const from = layOut(ctx, sender || "", { width: W - 96, height: 110, big: 34, small: 26, weight: 500 });
  const end = scenes.at(-1).end;

  const panel = (label) => {
    ctx.fillStyle = "#fff";
    ctx.shadowColor = "#0006";  // or it can't be told from a white page
    ctx.shadowBlur = 30;
    ctx.beginPath();
    ctx.roundRect(0, DESK, W, H - DESK + 40, 34);
    ctx.fill();
    ctx.shadowColor = "transparent";
    if (!label) return;
    ctx.font = `700 30px ${UI}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = scam ? RED : SOFT;
    ctx.fillText(label, 48, DESK + 66);
  };

  const bar = (n, part) => {
    const shade = ctx.createLinearGradient(0, 0, 0, TOP + 40);
    shade.addColorStop(0.55, desk);
    shade.addColorStop(1, desk + "00");
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, W, TOP + 40);
    const wide = (W - 56 - (scenes.length - 1) * 6) / scenes.length;
    scenes.forEach((_, i) => {
      ctx.fillStyle = "#ffffff45";
      ctx.fillRect(28 + i * (wide + 6), 20, wide, 6);
      ctx.fillStyle = "#fff";
      ctx.fillRect(28 + i * (wide + 6), 20, wide * (i < n ? 1 : i === n ? part : 0), 6);
    });
    drawBrand(ctx, 28, 76, 34, "#fff");
    if (!scam) return;
    // A scam letter must never look like a real one, not even in the small picture a chat app shows.
    ctx.fillStyle = RED;
    ctx.fillRect(0, TOP + 4, W, BAND);
    ctx.fillStyle = "#fff";
    ctx.font = `700 34px ${UI}`;
    ctx.textAlign = "center";
    ctx.fillText("সাবধান! এটা প্রতারণা হতে পারে", W / 2, TOP + 47);
  };

  const wipe = () => {
    ctx.globalAlpha = 1;
    ctx.fillStyle = desk;
    ctx.fillRect(0, 0, W, H);
  };

  function draw(t) {
    wipe();
    const n = scenes.findLastIndex((s) => t >= s.start);
    if (n < 0) {
      if (cover) drawPaper(ctx, pages, cover, { top, tilt: -0.045 });
      panel();
      const y = DESK + 70 + (H - DESK - 130 - name.height - from.height) / 2;
      drawWords(ctx, name, 48, y);
      drawWords(ctx, from, 48, y + name.height + 8, SOFT);
      return bar(-1, 0);
    }
    if (t >= end) {
      const show = ease((t - end) / 0.4);
      ctx.globalAlpha = show;
      ctx.font = `800 84px ${UI}`;
      drawBrand(ctx, (W - 395) / 2, 500, 84, "#fff");
      ctx.textAlign = "center";
      ctx.fillStyle = "#fff";
      ctx.font = `600 38px ${UI}`;
      ctx.fillText(scam ? "টাকা পাঠাবেন না, পিন কাউকে দেবেন না।" : "কাগজের সঙ্গে মিলিয়ে নিন।", W / 2, 620);
      ctx.font = `400 29px ${UI}`;
      ctx.fillStyle = "#ffffffc0";
      ctx.fillText("এটা আইন, চিকিৎসা বা টাকাপয়সার পরামর্শ নয়।", W / 2, 686);
      ctx.fillText("লেখা ও কণ্ঠ এআই দিয়ে তৈরি: Sarvam AI", W / 2, 1180);
      return;
    }
    const s = scenes[n], on = t - s.start, eye = eyes[n], was = n ? eyes[n - 1] : cover;
    if (eye) {
      const go = ease(on / MOVE), sweep = ease((on - MOVE * 0.7) / SWEEP);
      if (was.page === eye.page) {
        const now = { ...eye, x: mix(was.x, eye.x, go), y: mix(was.y, eye.y, go), zoom: Math.exp(mix(Math.log(was.zoom), Math.log(eye.zoom), go)) };
        drawPaper(ctx, pages, now, { top, sweep, ink, tilt: n ? 0 : mix(-0.045, 0, go) });
      } else {
        drawPaper(ctx, pages, was, { top, ink });
        drawPaper(ctx, pages, eye, { top, sweep, ink, alpha: go });
      }
    }
    panel(s.label);
    const show = ease(on / 0.3);
    ctx.globalAlpha = show;
    drawWords(ctx, words[n], 48, DESK + 96 + Math.max(0, (330 - words[n].height) * 0.35) + (1 - show) * 24);
    ctx.globalAlpha = 1;
    bar(n, Math.floor(on * 4) / 4 / (s.end - s.start));
    if (s.leaf) drawLeaf(ctx, s.leaf, W - 48 - 170, DESK - 104, 0.7 + 0.3 * ease((on - 0.25) / 0.25));
  }

  // Frames with the same key look the same, so they needn't be drawn again.
  const key = (t, i) => {
    const n = scenes.findLastIndex((s) => t >= s.start);
    if (n < 0) return "cover";
    if (t >= end) return t - end < 0.4 ? i : "end";
    const on = t - scenes[n].start;
    return on < MOVE + SWEEP ? i : `${n}:${Math.floor(on * 4)}`;
  };
  return { draw, key, frames: Math.ceil(total * FPS), cuts: new Set(scenes.map((s) => Math.ceil(s.start * FPS))) };
}

// ---------- the MP4 file ----------

const u16 = (n) => [(n >>> 8) & 255, n & 255];
const u32 = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const letters = (s) => [...s].map((c) => c.charCodeAt(0));
const zeros = (n) => new Uint8Array(n);

function join(parts) {
  const all = parts.map((p) => (p instanceof Uint8Array ? p : Uint8Array.from(p.flat(Infinity))));
  const out = zeros(all.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of all) { out.set(p, at); at += p.length; }
  return out;
}

function box(name, ...parts) {
  const inside = join(parts);
  return join([u32(inside.length + 8), letters(name), inside]);
}

const MATRIX = [0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000].map(u32);
const bytesOf = (d) => (ArrayBuffer.isView(d) ? new Uint8Array(d.buffer, d.byteOffset, d.byteLength) : new Uint8Array(d));

// [5, 5, 5, 3] -> [[3, 5], [1, 3]]: how many times, and what
function runs(list) {
  const out = [];
  for (const x of list) out.at(-1)?.[1] === x ? out.at(-1)[0]++ : out.push([1, x]);
  return out;
}

function picture(config) {
  const c = config.colorSpace || {};
  const code = (names, x) => names[x] ?? 2;
  const colors = box("colr", letters("nclx"), u16(code({ bt709: 1, bt470bg: 5, smpte170m: 6 }, c.primaries)),
    u16(code({ bt709: 1, smpte170m: 6, "iec61966-2-1": 13 }, c.transfer)), u16(code({ rgb: 0, bt709: 1, bt470bg: 5, smpte170m: 6 }, c.matrix)), [c.fullRange ? 128 : 0]);
  return box("avc1", zeros(6), u16(1), zeros(16), u16(W), u16(H), u32(0x480000), u32(0x480000), u32(0), u16(1), zeros(32), u16(24), u16(0xffff),
    box("avcC", bytesOf(config.description)), colors);
}

function sound(config) {
  const about = bytesOf(config.description);
  const tag = (n, ...inside) => { const b = join(inside); return join([[n, b.length], b]); };
  const decoder = tag(4, [0x40, 0x15, 0, 0, 0], u32(SOUND.bitrate), u32(SOUND.bitrate), tag(5, about));
  return box("mp4a", zeros(6), u16(1), zeros(8), u16(1), u16(16), u32(0), u32(RATE * 65536),
    box("esds", u32(0), tag(3, u16(0), [0], decoder, tag(6, [2]))));
}

function mp4(video, audio) {
  video = { ...video, id: 1, scale: FPS * 1000, step: 1000, name: "vide", entry: picture(video.config) };
  audio = { ...audio, id: 2, scale: RATE, step: 1024, name: "soun", entry: sound(audio.config) };
  const tracks = [video, audio];
  // A second of pictures, a second of sound, and so on: then it can play while it is still loading.
  const pieces = [];
  for (const t of tracks) Object.assign(t, { done: 0, pieces: [] });
  for (let s = 1; tracks.some((t) => t.done < t.samples.length); s++) {
    for (const t of tracks) {
      const to = Math.min(t.samples.length, Math.ceil((s * t.scale) / t.step));
      if (to === t.done) continue;
      const piece = { samples: t.samples.slice(t.done, to) };
      t.pieces.push(piece);
      pieces.push(piece);
      t.done = to;
    }
  }
  const length = (t, scale) => Math.round((t.samples.length * t.step * scale) / t.scale);
  const longest = Math.max(...tracks.map((t) => length(t, 1000)));

  const track = (t) => {
    const keys = t.samples.flatMap((x, i) => (x.key ? [i + 1] : []));
    const sizes = runs(t.pieces.map((p) => p.samples.length));
    let first = 1;
    const groups = sizes.map(([times, count]) => { const row = [u32(first), u32(count), u32(1)]; first += times; return row; });
    return box("trak",
      box("tkhd", u32(3), zeros(8), u32(t.id), u32(0), u32(length(t, 1000)), zeros(12), u16(t.id === 2 ? 256 : 0), zeros(2), MATRIX, u32(t.id === 1 ? W * 65536 : 0), u32(t.id === 1 ? H * 65536 : 0)),
      box("mdia",
        box("mdhd", u32(0), zeros(8), u32(t.scale), u32(length(t, t.scale)), u16(0x08ae), zeros(2)),  // "ben"
        box("hdlr", u32(0), u32(0), letters(t.name), zeros(12), letters("Kagoj Bujhi"), [0]),
        box("minf", t.id === 1 ? box("vmhd", u32(1), zeros(8)) : box("smhd", u32(0), zeros(4)),
          box("dinf", box("dref", u32(0), u32(1), box("url ", u32(1)))),
          box("stbl", box("stsd", u32(0), u32(1), t.entry), box("stts", u32(0), u32(1), u32(t.samples.length), u32(t.step)),
            t.id === 1 ? box("stss", u32(0), u32(keys.length), keys.map(u32)) : [],
            box("stsc", u32(0), u32(groups.length), groups), box("stsz", u32(0), u32(0), u32(t.samples.length), t.samples.map((x) => u32(x.data.length))),
            box("stco", u32(0), u32(t.pieces.length), t.pieces.map((p) => u32(p.at || 0)))))));
  };
  const kind = box("ftyp", letters("isom"), u32(512), letters("isomiso2avc1mp41"));
  const index = () => box("moov", box("mvhd", u32(0), zeros(8), u32(1000), u32(longest), u32(0x10000), u16(256), zeros(10), MATRIX, zeros(24), u32(3)), ...tracks.map(track));
  // The index comes first and says where each piece is, so make it once to learn its own length.
  let at = kind.length + index().length + 8;
  for (const p of pieces) { p.at = at; at += p.samples.reduce((n, x) => n + x.data.length, 0); }
  const head = index();
  const data = pieces.flatMap((p) => p.samples.map((x) => x.data));
  return new Blob([kind, head, join([u32(at - kind.length - head.length), letters("mdat")]), ...data], { type: "video/mp4" });
}

// ---------- making it ----------

const pause = () => new Promise((done) => setTimeout(done));

// Each clip has its own silence at both ends, up to half a second. Without it the pauses are even.
function trim(buffer) {
  const data = buffer.getChannelData(0), loud = (x) => Math.abs(x) > 0.008;
  const first = data.findIndex(loud);
  if (first < 0) return { buffer, from: 0, length: buffer.duration };
  const from = Math.max(0, first / RATE - 0.08);
  return { buffer, from, length: Math.min(buffer.duration, data.findLastIndex(loud) / RATE + 0.15) - from };
}

function encoder(Kind, config) {
  const got = { samples: [], config: null, error: null };
  const machine = new Kind({
    output: (chunk, about) => {
      if (about?.decoderConfig) got.config = about.decoderConfig;
      const data = zeros(chunk.byteLength);
      chunk.copyTo(data);
      got.samples.push({ data, key: chunk.type === "key" });
    },
    error: (e) => { got.error = e; },
  });
  machine.configure(config);
  return { machine, got };
}

/** parts: [{text, caption, label, places, leaf}], voice: text -> address of its sound, pages: the pictures on the desk.
 *  Gives a Blob, or null if stopped() became true. */
export async function makeVideo({ parts, voice, pages, scam, title, sender, report, stopped }) {
  const config = await pictureCodec();
  await Promise.all([400, 500, 600, 700, 800].map((w) => document.fonts.load(`${w} 40px "Anek Bangla"`, "কাগজ").catch(() => {})));
  const decoder = new OfflineAudioContext(1, 1, RATE);
  const sounds = [];
  for (const part of parts) {
    const bytes = await (await fetch(await voice(part.text))).arrayBuffer();
    sounds.push(trim(await decoder.decodeAudioData(bytes)));
    if (stopped()) return null;
    report((0.4 * sounds.length) / parts.length);
  }

  let at = COVER;
  const scenes = parts.map((part, i) => {
    const start = at, speak = at + 0.3;
    at = speak + Math.max(sounds[i].length, MOVE + SWEEP) + GAP;
    return { ...part, start, speak, end: at };
  });
  const total = at + END;

  const mixer = new OfflineAudioContext(1, Math.ceil(total * RATE), RATE);
  scenes.forEach((s, i) => {
    const player = mixer.createBufferSource();
    player.buffer = sounds[i].buffer;
    player.connect(mixer.destination);
    player.start(s.speak, sounds[i].from, sounds[i].length);
  });
  const wave = (await mixer.startRendering()).getChannelData(0);
  const audio = encoder(AudioEncoder, SOUND);
  for (let i = 0; i < wave.length; i += 9600) {
    const piece = wave.slice(i, i + 9600);
    const data = new AudioData({ format: "f32-planar", sampleRate: RATE, numberOfFrames: piece.length, numberOfChannels: 1, timestamp: Math.round((i / RATE) * 1e6), data: piece });
    audio.machine.encode(data);
    data.close();
  }
  await audio.machine.flush();

  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const film = director(canvas.getContext("2d", { alpha: false }), { scenes, pages, scam, title, sender, total });
  const video = encoder(VideoEncoder, config);
  let frame = null, last = null;
  try {
    for (let i = 0; i < film.frames; i++) {
      const t = i / FPS, key = film.key(t, i), when = { timestamp: Math.round(t * 1e6), duration: Math.round(1e6 / FPS) };
      if (key !== last) film.draw(t);
      const next = new VideoFrame(key !== last ? canvas : frame, when);
      frame?.close();
      frame = next;
      last = key;
      video.machine.encode(frame, { keyFrame: i % (FPS * 5) === 0 || film.cuts.has(i) });
      while (video.machine.encodeQueueSize > 8 && !video.got.error) await pause();
      if (video.got.error || stopped()) break;
      if (i % 12 === 0) {
        report(0.4 + (0.6 * i) / film.frames);
        await pause();
      }
    }
    if (stopped()) return null;
    if (video.got.error) throw video.got.error;
    await video.machine.flush();
  } finally {
    frame?.close();
    for (const { machine } of [audio, video]) if (machine.state !== "closed") machine.close();
  }
  if (audio.got.error) throw audio.got.error;
  return mp4(video.got, audio.got);
}
