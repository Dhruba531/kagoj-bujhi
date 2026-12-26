"use strict";
const $ = (id) => document.getElementById(id);
const SAMPLES = [["bank_notice_en", "ব্যাংকের চিঠি"], ["electricity_bill_bn", "বিদ্যুৎ বিল"], ["scam_letter_bn", "সন্দেহজনক চিঠি"]];
const NET = "ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।";
const OOPS = "একটা সমস্যা হয়েছে। আবার চেষ্টা করুন।";
const HINT = "যেকোনো লেখায় চাপ দিন। সেটা শুনবেন, আর কাগজের কোথায় আছে দেখবেন।";
const SCAM_ADVICE = "টাকা পাঠাবেন না। পিন বা ওটিপি কাউকে দেবেন না। আগে পরিচিত কাউকে কাগজটা দেখান।";
const PHONE_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/></svg>';
const wide = matchMedia("(min-width: 1000px)");

let paper = null;    // what /api/read returned; it lives only here, in this tab
let isScam = false;
let suspicious = [];  // the lines behind the scam warnings
let isSample = false;
let story = [];      // what the big button reads: [{text, node, sources}]
let current = 0;     // goes up with each new paper, so late replies are ignored
let last = null;     // for the retry button

// ---------- helpers ----------

const bn = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);
const en = (s) => s.replace(/[০-৯]/g, (d) => "০১২৩৪৫৬৭৮৯".indexOf(d));

function el(tag, cls, ...inside) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.append(...inside.filter((x) => x != null));
  return node;
}

function show(name) {
  document.body.dataset.screen = name;
  scrollTo(0, 0);
  document.querySelector("main").scrollTop = 0;
  $("desk").scrollTo(0, 0);
}

// The browser's own error messages are in English. The reader gets one in Bangla.
const inBangla = (e) => (/[\u0980-\u09FF]/.test(e.message) ? e.message : OOPS);

async function api(path, body) {
  const isForm = body instanceof FormData;
  let info;
  try {
    const res = await fetch("api/" + path, {
      method: "POST",
      signal: AbortSignal.timeout?.(path === "read" ? 240000 : 90000),  // or a dead connection would block the question box for good
      headers: { ...(isSample && { "X-Sample": "1" }), ...(!isForm && { "Content-Type": "application/json" }) },
      body: isForm ? body : JSON.stringify(body),
    });
    if (res.ok) return await (path === "speak" ? res.blob() : res.json());
    info = await res.json().catch(() => ({}));
  } catch {
    throw new Error(NET);
  }
  throw Object.assign(new Error(info.message || OOPS), { code: info.code });
}

// ---------- the paper on the desk ----------

function clearPaper() {
  for (const img of $("paper").querySelectorAll("img")) URL.revokeObjectURL(img.src);
  $("paper").replaceChildren();
}

async function load(src) {
  const img = new Image();
  img.src = src;
  await img.decode();
  return img;
}

const toBlob = (canvas) => new Promise((done, no) =>
  canvas.toBlob((b) => (b ? done(b) : no(new Error())), "image/jpeg", 0.88));

// Show the page the right way up, with private numbers blurred out for good.
async function drawPage(src, info, hidden) {
  const img = await load(src);
  const canvas = el("canvas");
  const side = info.turn % 180 !== 0;
  canvas.width = side ? img.naturalHeight : img.naturalWidth;
  canvas.height = side ? img.naturalWidth : img.naturalHeight;
  const ctx = canvas.getContext("2d");
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate((info.turn * Math.PI) / 180);
  ctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  for (const [x0, y0, x1, y1] of hidden) {
    ctx.fillStyle = "#2b2f2d";
    ctx.fillRect(x0 * canvas.width, y0 * canvas.height, (x1 - x0) * canvas.width, (y1 - y0) * canvas.height);
  }
  return URL.createObjectURL(await toBlob(canvas));
}

async function layPaper(photo) {
  const mine = current;
  const { pages: infos, hidden: secrets } = paper;
  const pages = await Promise.all(infos.map(async (info, n) => {
    const src = info.image || (n === 0 ? photo : null);
    const hidden = secrets.filter((h) => h.page === n).flatMap((h) => h.rects);
    const img = src && await drawPage(src, info, hidden).then(load).catch(() => null);
    if (!img) return el("div", "page", el("div", "ink"));  // the explanation doesn't need the picture
    // Sarvam's positions only fit if it saw the page in the same shape.
    info.fits = Math.abs(img.naturalWidth / img.naturalHeight / info.shape - 1) < 0.03;
    img.alt = `কাগজের ${bn(n + 1)} নম্বর পাতা`;
    return el("div", "page", img, el("div", "ink"));
  }));
  if (mine !== current) {  // another paper may be on the desk by now
    for (const page of pages) URL.revokeObjectURL(page.querySelector("img")?.src);
    return;
  }
  clearPaper();
  $("paper").append(...pages);
}

// Places on the page for these source lines: [{page, rects}]
const places = (sources) => sources.map((s) => paper.places[s.n - 1]).filter((p) => p && paper.pages[p.page]?.fits);

function mark(sources, cls = "") {
  if (!cls) $("paper").querySelectorAll("i:not(.bad)").forEach((i) => i.remove());
  const marks = places(sources).flatMap((p) => p.rects.map(([x0, y0, x1, y1]) => {
    const i = el("i", cls);
    i.style.cssText = `left:${x0 * 100 - 0.4}%;top:${y0 * 100 - 0.05}%;width:${(x1 - x0) * 100 + 0.8}%;height:${(y1 - y0) * 100 + 0.1}%`;
    $("paper").children[p.page].querySelector(".ink").append(i);
    return i;
  }));
  if (!marks.length) return;
  // Bring the marked lines to the middle of the desk, without moving the rest of the page.
  const desk = $("desk"), box = desk.getBoundingClientRect();
  const all = marks.filter((m) => m.parentNode === marks[0].parentNode).map((m) => [m.offsetLeft, m.offsetTop, m.offsetLeft + m.offsetWidth, m.offsetTop + m.offsetHeight]);
  const page = marks[0].parentNode.getBoundingClientRect();
  const left = Math.min(...all.map((m) => m[0])) + page.left - box.left + desk.scrollLeft;
  const right = Math.max(...all.map((m) => m[2])) + page.left - box.left + desk.scrollLeft;
  const top = Math.min(...all.map((m) => m[1])) + page.top - box.top + desk.scrollTop;
  const bottom = Math.max(...all.map((m) => m[3])) + page.top - box.top + desk.scrollTop;
  desk.scrollTo({
    // If the lines are wider than the window, show where they start.
    left: right - left > box.width - 24 ? left - 12 : (left + right - box.width) / 2,
    top: (top + bottom - box.height) / 2, behavior: "smooth",
  });
}

// ---------- sound: one player, one sentence at a time ----------

const audio = $("audio");
const voices = new Map();  // text -> promise of its sound
let turn = 0;
let finish = null;

function voice(text) {
  if (!voices.has(text)) {
    const sound = api("speak", { text }).then((b) => URL.createObjectURL(b));
    sound.catch(() => voices.delete(text));
    voices.set(text, sound);
  }
  return voices.get(text);
}

function stopSound() {
  turn++;
  audio.pause();
  finish?.();
  setPlay(false);
  document.querySelectorAll(".now").forEach((n) => n.classList.remove("now"));
}

function setPlay(on, waiting) {
  $("play").classList.toggle("on", on);
  $("play").querySelector("span").textContent = waiting ? "একটু অপেক্ষা করুন…" : on ? "থামান" : "পুরোটা শুনুন";
}

async function read(parts, whole = false) {
  stopRecording(true);
  stopSound();
  $("video").querySelector("video")?.pause();
  const mine = turn;
  if (whole) setPlay(true, true);
  try {
    for (const [i, part] of parts.entries()) {
      const url = voice(part.text);
      if (parts[i + 1]) url.then(() => mine === turn && voice(parts[i + 1].text).catch(() => {}), () => {});
      const src = await url;
      if (mine !== turn) return;  // checked first, or a slow sound would cut off the one playing now
      audio.src = src;
      if (part.node) {
        document.querySelectorAll(".now").forEach((n) => n.classList.remove("now"));
        part.node.classList.add("now");
        if (wide.matches) part.node.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
      if (part.sources?.length) mark(part.sources);
      const ended = new Promise((done) => { finish = done; audio.onended = done; audio.onerror = done; });
      await audio.play();
      toast(HINT);
      if (whole) setPlay(true);
      await ended;
      if (mine !== turn) return;
    }
    stopSound();
  } catch (e) {
    if (mine !== turn) return;
    stopSound();
    // Some browsers block sound until a tap. The button is right there, so say nothing.
    if (e.name !== "NotAllowedError") toast("আওয়াজ চালানো গেল না। একটু পরে আবার চাপুন।");
  }
}

function toast(text) {
  document.querySelector(".hint").textContent = text;
}

// Playing a silent clip inside the first tap lets later sounds start by themselves.
function unlockSound() {
  if (audio.src) return;
  audio.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";
  audio.play().catch(() => {});
}

// ---------- reading a paper ----------

// Phone photos are 5 to 10 MB. Shrinking them here saves mobile data and removes location data.
async function shrink(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await load(url);
    const scale = Math.min(1, 2400 / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = el("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return await toBlob(canvas);
  } catch {
    throw Object.assign(new Error("এই ফাইলটা খোলা গেল না। ছবি (JPG, PNG) বা PDF দিন।"), { code: "bad_file" });
  } finally {
    URL.revokeObjectURL(url);
  }
}

function step(n) {
  $("step1").className = "step " + (n === 1 ? "on" : "done");
  $("step2").className = "step " + (n === 2 ? "on" : "");
}

// Closes the paper that is open. Whatever was still on its way for it (an answer, a sound, a recording) is dropped.
function leave() {
  current++;
  setAsking(false);
  stopRecording(true);
  stopSound();
  for (const sound of voices.values()) sound.then(URL.revokeObjectURL, () => {});
  voices.clear();
  clearVideo();
  paper = null;
  $("typed").value = "";
  document.body.classList.remove("is-scam");
  clearPaper();
}

function goHome() {
  leave();
  show("home");
}

// The phone's Back button closes the paper. Without this it left the app.
addEventListener("popstate", goHome);

async function openPaper(getFile, sample = false) {
  leave();
  const mine = current;
  last = () => openPaper(getFile, sample);
  isSample = sample;
  if (!history.state?.paper) history.pushState({ paper: true }, "");
  step(1);
  show("working");
  try {
    const file = await getFile();
    if (mine !== current) return;
    const isPdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name || "");
    const small = isPdf || sample ? file : await shrink(file);
    if (mine !== current) return;
    let photo = null;
    if (isPdf) {
      $("paper").append(el("div", "page pdf", "PDF"));
    } else {
      photo = URL.createObjectURL(small);
      const img = el("img");
      img.src = photo;
      img.alt = "আপনার কাগজের ছবি";
      $("paper").append(el("div", "page", img));
    }
    const form = new FormData();
    form.append("file", small, "paper");
    const got = await api("read", form);
    if (mine !== current) return;
    paper = got;
    step(2);
    const waiting = api("explain", { lines: paper.lines, unsure: paper.unsure });
    waiting.catch(() => {});
    await layPaper(photo);
    const card = await waiting;
    if (mine !== current) return;
    show("result");
    render(card);
    read(story, true);
  } catch (e) {
    if (mine !== current) return;
    problem(inBangla(e), NEW_FILE.includes(e.code));
  }
}

// Trying the same bad photo again would fail again, and cost credits again.
const NEW_FILE = ["unreadable", "bad_file", "locked", "too_long", "too_big"];
function problem(text, needsNew) {
  $("problem-text").textContent = text;
  $("retry").textContent = needsNew ? "আরেকটা ছবি বা PDF দিন" : "আবার চেষ্টা করুন";
  $("retry").onclick = needsNew ? $("again").onclick : () => { unlockSound(); last(); };
  show("problem");
}

// ---------- showing the result ----------

const MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"];
const DAYS = ["রবিবার", "সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার"];
const dateText = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${bn(d)} ${MONTHS[m - 1]} ${bn(y)}`; };

// Does the sentence say this day? As "২৫ জানুয়ারি", "২৫, ২৬ ও ২৭ জানুয়ারি" or "২৫/০১/২০২৭".
function saysDay(text, iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new RegExp(`(?:^|\\D)0?${d}(?:\\s*(?:,|-|–|ও|এবং|আর|থেকে)\\s*\\d{1,2})*\\D{0,6}(?:${MONTHS[m - 1].normalize("NFC")}|0?${m}\\D${y})`).test(en(text).normalize("NFC"));
}

function daysLeft(iso) {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Dhaka" });
  return Math.round((Date.parse(iso) - Date.parse(today)) / 864e5);
}

// The piece of the photo a line came from, for phones, where the paper is out of sight.
function photoPiece(place) {
  const img = $("paper").children[place.page].querySelector("img");
  const edge = (i, pick) => pick(...place.rects.map((r) => r[i]));
  const x = Math.max(0, edge(0, Math.min) - 0.015) * img.naturalWidth, y = Math.max(0, edge(1, Math.min) - 0.006) * img.naturalHeight;
  const canvas = el("canvas");
  canvas.width = Math.min(1, edge(2, Math.max) + 0.015) * img.naturalWidth - x;
  canvas.height = Math.min(1, edge(3, Math.max) + 0.006) * img.naturalHeight - y;
  canvas.getContext("2d").drawImage(img, -x, -y);
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "কাগজের এই অংশ");
  return canvas;
}

// The amounts of money in a sentence: "মোট ৩,০১৭ টাকা" -> ["3017"]
const taka = (text) => [...en(text).matchAll(/(\d[\d,]*)\s*(?:\([^)]*\)\s*)?টাকা|টাকা\s*(\d[\d,]*)/g)].map((m) => (m[1] || m[2]).replaceAll(",", ""));

// The money must be heard, even if the summary doesn't mention it. If there is a total, that is enough.
function unsaidMoney(amounts, story) {
  const said = new Set(story.flatMap((s) => taka(s.text)));
  const free = /কোনো\s(?:টাকা|ফি|খরচ)/;
  const heard = (a) => {
    const all = taka(a.text).map(Number);
    return all.length ? said.has(String(Math.max(...all))) : !free.test(a.text) || story.some((s) => free.test(s.text));
  };
  const total = amounts.find((a) => /মোট|প্রাপ্য|প্রদেয়|বাকি/.test(a.text.normalize("NFC")) && !/দেরি|বিলম্ব|জরিমানা|মাশুল|তারিখের পর/.test(a.text));
  if (total) return heard(total) ? [] : [total];
  return amounts.some(heard) ? [] : amounts.slice(0, 4);
}

// A long PDF is explained only up to a point. Someone who can't read must hear that too.
const cutNote = () => `কাগজটা অনেক লম্বা। ${bn(paper.cut)} নম্বর পাতা থেকে সবটা আমি পড়িনি। ওই পাতাগুলো আলাদা করে দিন, বা কাউকে দেখান।`;

const NOT_SURE = " এই তথ্যটা নিয়ে আমি নিশ্চিত নই। কাগজের সঙ্গে মিলিয়ে নিন।";

// One thing the app says. A tap reads it aloud, marks it on the paper and shows the original words.
function item(it, say = it.text) {
  const button = el("button", "say", it.text);
  button.type = "button";
  const node = el("div", "item", button, it.check ? el("span", "check", "নিশ্চিত নই, কাগজের সঙ্গে মিলিয়ে নিন") : null);
  const proof = el("div", "proof");
  for (const s of it.sources) {
    const q = el("q", "", s.text);
    q.dataset.line = s.n;
    proof.append(q);
  }
  if (it.sources.length) node.append(proof);

  const open = () => {
    if (!wide.matches && !proof.querySelector("canvas")) proof.prepend(...places(it.sources).map(photoPiece));
    node.classList.add("open");
    if (!it.as_is) translate(proof);  // medicine lines stay exactly as written
  };
  if (it.check || (it.as_is && it.sources.length)) { node.classList.add("keep"); open(); }
  button.onclick = () => {
    if (node.classList.contains("now") && node.classList.contains("open")) return stopSound();
    $("result").querySelectorAll(".open:not(.keep)").forEach((n) => n.classList.remove("open"));
    open();
    mark(it.sources);
    // Someone who can't read won't see the "not sure" label, so say it too.
    read([{ text: (isScam && !it.safe ? "চিঠিতে লেখা আছে: " + say : say) + (it.check ? NOT_SURE : ""), node, sources: it.sources }]);
  };
  return node;
}

function mainDate(deadlines) {
  const dated = deadlines.filter((d) => d.date_iso).sort((a, b) => a.date_iso.localeCompare(b.date_iso));
  const ends = dated.filter((d) => !/শুরু/.test(d.text));
  return ends.find((d) => daysLeft(d.date_iso) >= 0) || ends.at(-1) || dated.find((d) => daysLeft(d.date_iso) >= 0) || dated.at(-1);
}

function calendar(it) {
  const [, m, d] = it.date_iso.split("-").map(Number);
  const day = new Date(it.date_iso + "T00:00Z").getUTCDay();
  const left = daysLeft(it.date_iso);
  const leaf = el("div", "leaf", el("b", "", MONTHS[m - 1]), el("strong", "", bn(d)), el("span", "", DAYS[day]));
  const node = item(it, `${dateText(it.date_iso)}। ${it.text}`);
  node.append(el("div", "left", left > 0 ? `আর ${bn(left)} দিন বাকি` : left === 0 ? "আজই!" : `${bn(-left)} দিন আগে পার হয়ে গেছে`));
  if (left >= 0 && (day === 5 || day === 6)) node.append(el("div", "shut", `${DAYS[day]} অফিস বন্ধ থাকতে পারে। আগে গেলে ভালো।`));
  return el("div", "date", leaf, node);
}

// No lookbehind here: it would stop the whole page from loading on iPhones before iOS 16.4.
const phoneIn = (text) => en(text).match(/(?:^|[^\d])(?!\d{1,2}-\d{1,2}-\d{4}(?!\d))((?:\+?880[- ]|(?:\+?88[- ]?)?0)(?:1[3-9](?:[- ]?\d){8}(?!\d)|\d{1,4}[- ]?\d(?:-?\d){5,8}))/)?.[1].replace(/[- ]/g, "");

function list(title, items, { ordered, dates, call } = {}) {
  if (!items.length) return [];
  const rows = items.map((it) => {
    const row = el("li", "", dates && it.date_iso ? el("span", "small-date", dateText(it.date_iso)) : null, it.node || item(it));
    const phone = call && !it.check && phoneIn(it.text);
    if (phone) {
      const link = el("a", "call");
      link.href = "tel:" + phone;
      link.innerHTML = PHONE_ICON;
      link.append("কল করুন");
      row.append(link);
    }
    return row;
  });
  return [el("h2", "", title), el(ordered ? "ol" : "ul", "", ...rows)];
}

function render(card) {
  $("chat").replaceChildren();
  toast(HINT);
  $("topic").textContent = card.topic;
  $("sender").textContent = card.sender[0]?.text || "";
  isScam = card.scam_flags.length > 0;  // then no to-do list and no call button: they'd serve the scammer
  document.body.classList.toggle("is-scam", isScam);
  suspicious = [...new Set(card.scam_flags.flatMap((f) => f.sources.map((s) => s.n)))];

  const keep = (items) => items.map((it) => { it.node = item(it); return it; });
  const sure = (items, label) => items.filter((i) => !i.check).map((i) => ({ text: i.text, node: i.node, sources: i.sources, label }));
  for (const f of card.scam_flags) f.safe = true;
  keep(card.scam_flags); keep(card.summary); keep(card.actions); keep(card.amounts);
  $("scam").replaceChildren(...(isScam ? [el("div", "warn", el("h1", "", "সাবধান! এটা প্রতারণা হতে পারে"),
    el("p", "advice", SCAM_ADVICE), ...card.scam_flags.map((f) => f.node))] : []));

  // Dates found by the program that the model left out.
  const others = card.other_dates.map((d) => ({ ...d, text: "কাগজে এই তারিখটাও আছে" }));
  const summary = el("div", "", ...card.summary.map((s) => s.node));
  summary.id = "summary";
  const main = isScam ? null : mainDate(card.deadlines);
  const body = [];
  const medicines = card.medicines;
  if (medicines) {
    medicines.safe = true;
    medicines.node = item(medicines);
  }
  if (isScam) {
    body.push(el("h2", "", "চিঠিতে যা লেখা আছে"), summary,
      ...list("যা করতে বলেছে। যাচাই না করে করবেন না", card.actions),
      ...list("চিঠিতে লেখা সময়", card.deadlines), ...list("চিঠিতে লেখা টাকা", card.amounts), ...list("চিঠিতে দেওয়া যোগাযোগ", card.contacts));
    if (medicines) body.push(el("h2", "", "ওষুধের কথা"), medicines.node);
  } else {
    if (main) body.push(main.leaf = calendar(main));
    body.push(summary);
    if (medicines) body.push(el("h2", "", "ওষুধের কথা"), medicines.node);
    body.push(...list("কী করতে হবে", card.actions, { ordered: true }));
    if (!medicines && !card.actions.length && !card.deadlines.length && !others.length)
      body.push(el("p", "calm", "এই কাগজে আপনার করার মতো কোনো কাজ বা শেষ তারিখ পাইনি।"));
    body.push(...list("অন্য তারিখ", [...card.deadlines.filter((d) => d !== main), ...others], { dates: true }),
      ...list("টাকার হিসাব", card.amounts), ...list("যোগাযোগ", card.contacts, { call: true }));
  }
  const unclear = [...card.unclear];
  if (paper.partial) unclear.unshift("কাগজের কিছু অংশ পড়া যায়নি।");
  if (paper.cut) unclear.unshift(cutNote());
  if (unclear.length) body.push(el("div", "unclear", el("b", "", "যা ঠিকমতো পড়া যায়নি"), ...unclear.map((t) => el("div", "", t))));
  $("body").replaceChildren(...body);

  // For a likely scam, read only the warning. Reading the letter too would tell the listener to pay.
  // A number that didn't match the paper is never read out; it stays on screen, marked.
  if (isScam) {
    story = [{ text: "সাবধান! এই কাগজটা প্রতারণা হতে পারে।" }, ...sure(card.scam_flags, "কেন সন্দেহ হচ্ছে").slice(0, 2), { text: SCAM_ADVICE, label: "কী করবেন" }];
    mark(card.scam_flags.flatMap((f) => f.sources), "bad");
  } else {
    story = sure(card.summary, "কী লেখা আছে");
    const todo = sure(card.actions).slice(0, 5);
    todo.forEach((s, i) => { s.label = `কী করতে হবে: ${bn(i + 1)}`; });
    // The last date must be heard, even if the summary doesn't mention it.
    if (main && !main.check) {
      const [, m, d] = main.date_iso.split("-").map(Number);
      const saying = [...story, ...todo].filter((s) => saysDay(s.text, main.date_iso));
      if (!saying.length) {
        saying.push({ text: `${main.text}: ${dateText(main.date_iso)}।`, node: main.leaf.querySelector(".item"), sources: main.sources, label: "তারিখ" });
        story.push(saying[0]);
      }
      const weekday = DAYS[new Date(main.date_iso + "T00:00Z").getUTCDay()];
      for (const s of saying) s.leaf = [MONTHS[m - 1], bn(d), weekday];
    }
    for (const a of unsaidMoney(sure(card.amounts, "টাকার হিসাব"), [...story, ...todo])) story.push({ ...a, text: `টাকার হিসাব: ${a.text}`, caption: a.text });
    if (medicines) story.push({ text: medicines.text, node: medicines.node, sources: medicines.sources, label: "ওষুধের কথা" });
    if (todo.length) story.push({ text: "আপনাকে যা করতে হবে।" }, ...todo);
    // A day still to come that nothing above mentions. (Days gone by are only on the screen.)
    const unsaid = others.filter((d) => daysLeft(d.date_iso) >= 0 && !story.some((s) => saysDay(s.text, d.date_iso))).slice(0, 2);
    if (unsaid.length) story.push({ text: `কাগজে আরও তারিখ আছে: ${unsaid.map((d) => dateText(d.date_iso)).join(", ")}। সেগুলোও দেখে নিন।`, sources: unsaid.flatMap((d) => d.sources), label: "আরও তারিখ" });
    if ([...card.summary, ...card.actions].some((i) => i.check)) story.push({ text: "কিছু সংখ্যা নিয়ে আমি নিশ্চিত নই। সেগুলো কাগজের সঙ্গে মিলিয়ে নিন।", label: "মিলিয়ে নিন" });
    if (paper.cut) story.push({ text: cutNote(), label: "বাকি পাতা" });
  }

  const chips = isScam ? ["কেন সন্দেহ হচ্ছে?", "কে পাঠিয়েছে?"]
    : [card.amounts.length && "মোট কত টাকা দিতে হবে?", card.actions.length && "সাথে কী কী নিতে হবে?", card.deadlines.length && "সময়মতো না করলে কী হবে?", "এটা কে পাঠিয়েছে?"].filter(Boolean).slice(0, 3);
  $("chips").replaceChildren(...chips.map((text) => {
    const chip = el("button", "", text);
    chip.type = "button";
    chip.onclick = () => { unlockSound(); isScam && text === "কেন সন্দেহ হচ্ছে?" ? read(story, true) : ask(async () => text); };
    return chip;
  }));
}

// ---------- a video of the explanation, to share ----------

const FILM = "ভিডিও বানান";
const sayFilm = (text, busy = false) => {
  $("film").querySelector("span").textContent = text;
  $("film").disabled = busy;
};

function clearVideo() {
  for (const v of $("video").querySelectorAll("video")) { v.pause(); URL.revokeObjectURL(v.src); }
  $("video").replaceChildren();
  sayFilm(FILM);
}

// Some browsers can't make one. Then there is no button.
import("./video.js").then((m) => m.canMakeVideo()).then((can) => { $("film").hidden = !can; }, () => {});

$("film").onclick = async () => {
  const mine = current;
  clearVideo();
  sayFilm("ভিডিও বানাচ্ছি…", true);
  try {
    const { makeVideo } = await import("./video.js");
    const blob = await makeVideo({
      parts: story.map((s) => ({ text: s.text, caption: s.caption, label: s.label, leaf: s.leaf, places: places(s.sources || []) })),
      voice, scam: isScam, title: $("topic").textContent, sender: $("sender").textContent,
      pages: [...$("paper").children].map((page) => page.querySelector("img")),
      report: (part) => mine === current && sayFilm(`ভিডিও বানাচ্ছি… ${bn(Math.round(part * 100))}%`, true),
      stopped: () => mine !== current,
    });
    if (mine !== current || !blob) return;
    showVideo(new File([blob], "kagoj-bujhi.mp4", { type: "video/mp4" }));
    sayFilm("আবার বানান");
  } catch {
    if (mine !== current) return;
    sayFilm(FILM);
    toast("ভিডিওটা বানানো গেল না। একটু পরে আবার চাপুন।");
  }
};

function showVideo(file) {
  const film = el("video");
  film.src = URL.createObjectURL(file);
  film.controls = film.playsInline = true;
  film.onplay = stopSound;
  const save = el("a", "", "ফোনে রাখুন");
  save.href = film.src;
  save.download = file.name;
  const buttons = el("div", "do", save);
  if (navigator.canShare?.({ files: [file] })) {
    const share = el("button", "", "শেয়ার করুন");
    share.type = "button";
    share.onclick = () => navigator.share({ files: [file] }).catch(() => {});
    buttons.prepend(share);
  }
  $("video").replaceChildren(film, buttons, el("p", "", "ভিডিওতে আপনার কাগজের ছবি আছে। শুধু চেনা মানুষকে পাঠান।"));
  film.scrollIntoView({ block: "center", behavior: "smooth" });
}

// Bangla under the English lines someone has opened. Not done for all of them: it costs credits.
async function translate(proof) {
  const mine = current;
  const lines = [...proof.querySelectorAll("q:not([data-done])")].filter((q) =>
    (q.textContent.match(/[A-Za-z]/g) || []).length > (q.textContent.match(/[\u0980-\u09FF]/g) || []).length);
  const texts = [...new Set(lines.map((q) => q.textContent))].slice(0, 40);
  if (!texts.length) return;
  for (const q of lines) q.dataset.done = "1";
  try {
    const got = (await api("bangla", { texts })).texts;
    if (mine !== current) return;
    for (const q of lines) {
      const text = got[texts.indexOf(q.textContent)];
      if (text) q.after(el("small", "", text));
    }
  } catch {
    for (const q of lines) delete q.dataset.done;  // the original line is still shown; the next tap tries again
  }
}

// ---------- questions ----------

let asking = false;

function setAsking(on) {
  asking = on;
  for (const b of [$("mic"), $("send"), ...$("chips").children]) b.disabled = on;
}

async function ask(getQuestion) {
  if (asking) return;
  const mine = current;
  stopRecording(true);
  setAsking(true);
  stopSound();
  const q = el("p", "q", "…");
  const a = el("div", "a wait", "কাগজে খুঁজছি…");
  $("chat").append(q, a);
  q.scrollIntoView({ block: "center", behavior: "smooth" });
  try {
    const question = await getQuestion();
    if (mine !== current) return;
    q.textContent = question;
    const reply = await api("ask", { lines: paper.lines, unsure: paper.unsure, question, suspicious });
    if (mine !== current) return;
    reply.safe = true;
    if (paper.cut && !reply.found && !reply.as_is) reply.text += " তবে " + cutNote();  // it may be on a page that was left out
    if (isScam && !reply.warned) reply.text += " কিন্তু সাবধান, এই কাগজটা প্রতারণা হতে পারে। টাকা পাঠাবেন না, পিন কাউকে দেবেন না।";
    const node = item(reply);
    a.className = "a";
    a.replaceChildren(node);
    node.querySelector(".say").click();
    a.scrollIntoView({ block: "center", behavior: "smooth" });
  } catch (e) {
    if (mine !== current) return;
    a.className = "a";
    a.textContent = inBangla(e);
    if (q.textContent === "…") q.remove();
    else if (!$("typed").value) $("typed").value = q.textContent;  // so they needn't type or say it again
  } finally {
    if (mine === current) setAsking(false);  // a new paper may already have a question of its own
  }
}

$("ask").onsubmit = (e) => {
  e.preventDefault();
  const text = $("typed").value.trim();
  if (!text || asking) return;
  $("typed").value = "";
  unlockSound();
  ask(async () => text);
};

const PLACEHOLDER = $("typed").placeholder;
let recorder = null;

// drop: something else was tapped, so what the microphone heard is no question.
function stopRecording(drop) {
  if (recorder?.state !== "recording") return;
  recorder.dropped = drop;
  recorder.stop();
}

$("mic").onclick = async () => {
  if (recorder) return stopRecording(false);
  stopSound();
  unlockSound();
  const mine = current;
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    $("chat").append(el("div", "a", "মাইক চালু করা গেল না। ব্রাউজারে মাইকের অনুমতি দিন, বা প্রশ্নটা লিখুন।"));
    $("chat").lastChild.scrollIntoView({ block: "center" });
    return;
  }
  if (mine !== current || recorder) return stream.getTracks().forEach((t) => t.stop());
  const chunks = [];
  recorder = new MediaRecorder(stream);
  const timer = setTimeout(() => stopRecording(false), 25000); // Saaras takes clips up to 30 seconds
  recorder.ondataavailable = (e) => chunks.push(e.data);
  recorder.onstop = () => {
    const { dropped } = recorder;
    clearTimeout(timer);
    stream.getTracks().forEach((t) => t.stop());
    recorder = null;
    $("mic").classList.remove("on");
    $("typed").placeholder = PLACEHOLDER;
    if (dropped || mine !== current) return;
    const form = new FormData();
    form.append("file", new Blob(chunks), "question");
    ask(async () => (await api("hear", form)).text);
  };
  recorder.start();
  $("mic").classList.add("on");
  $("typed").placeholder = "শুনছি… শেষ হলে আবার চাপুন";
};

// ---------- ways to give a paper ----------

for (const id of ["camera", "gallery"]) {
  $(id).onclick = unlockSound;
  $(id).onchange = (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) openPaper(() => file);
  };
}
let depth = 0;
const dragging = (on) => { depth = on; document.body.classList.toggle("dragging", depth > 0); };
const hasFile = (e) => e.dataTransfer?.types.includes("Files");
addEventListener("dragenter", (e) => hasFile(e) && dragging(depth + 1));
addEventListener("dragleave", (e) => hasFile(e) && dragging(Math.max(0, depth - 1)));
addEventListener("dragover", (e) => hasFile(e) && e.preventDefault());
addEventListener("drop", (e) => {
  if (!hasFile(e)) return;
  e.preventDefault();
  dragging(0);
  const file = e.dataTransfer.files[0];
  if (file) openPaper(() => file);
});
addEventListener("paste", (e) => {
  const file = e.clipboardData?.files[0];
  if (file) { e.preventDefault(); openPaper(() => file); }
});

$("play").onclick = () => ($("play").classList.contains("on") ? stopSound() : read(story, true));
$("again").onclick = () => (history.state?.paper ? history.back() : goHome());

for (const [name, label] of SAMPLES) {
  const img = el("img");
  img.src = `samples/${name}.small.jpg`;
  img.alt = "";
  const button = el("button", "", img, el("span", "", label));
  button.type = "button";
  button.onclick = () => {
    unlockSound();
    openPaper(() => fetch(`samples/${name}.jpg`).then((r) => r.blob()).catch(() => { throw new Error(NET); }), true);
  };
  $("samples").append(button);
}
