// The player and the lyrics. The colours behind them are in background.js.
const ease = x => x * x * (3 - 2 * x);
const stamp = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const post = path => fetch(path, { method: "POST", headers: { "X-Lyrics": "1" } });
const main = document.querySelector("main"), bar = $("bar"), view = $("view");
let state = {}, key = "", lines = [], active = null, offset = 0, base = 0, baseAt = 0, art = "", misses = 0, noteTimer = 0;
let scroll = 0, scrollTimer = 0, scrub = null, hold = 0, dragged = false;

const offsets = JSON.parse(localStorage.offsets || "{}");
const clock = () => base + (state.playing ? (performance.now() - baseAt) / 1000 : 0);

function note(text, briefly) {
  clearTimeout(noteTimer);
  $("note").textContent = text;
  if (briefly) noteTimer = setTimeout(() => note(estimated()), 1500);
}
const estimated = () => (state.source || "").includes("estimated") ? "Approximate word timing for this song" : (state.source || "").startsWith("No synced") ? state.source : "";

async function poll() {
  try {
    const s = await (await fetch("state")).json();
    // Spotify takes a moment to report a seek or a pause
    if (performance.now() < hold && s.title === state.title) { s.position = clock(); s.playing = state.playing; }
    // ease small corrections so the fill never jumps; snap on seek, pause or a new song
    const snap = s.playing !== state.playing || s.title !== state.title || Math.abs(s.position - clock()) > .4;
    base = snap ? s.position || 0 : clock() + (s.position - clock()) * .08;
    baseAt = performance.now();
    state = s;
    offset = offsets[`${s.title}|${s.artist}`] ?? (+localStorage.offset || 0);
    misses = 0;
    main.classList.toggle("paused", !s.playing);
    if (s.art && s.art !== art) { art = s.art; recolour(art); }
    const song = JSON.stringify([s.title, s.artist, s.album]);
    if (s.title && song !== sharpFor) { sharpFor = song; sharpSong = ""; sharpen(s, song); }
    // the sharp copy only counts for the song it was found for; until then, Spotify's own
    if (art) setCover(sharpSong === sharpFor ? sharpUrl : `data:image/png;base64,${art}`);
    if (s.title && $("title").textContent !== s.title)
      for (const id of ["title", "artist"]) $(id).animate([{ opacity: 0, translate: "0 10px", filter: "blur(6px)" }, {}], { duration: 700, delay: id === "artist" ? 70 : 0, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "backwards" });
    $("title").textContent = s.title || "Lyrics";
    $("artist").textContent = s.title ? s.artist : "Play something in Spotify";
    const next = JSON.stringify([s.title, s.artist, s.rev]);
    if (next !== key) { key = next; build(s.lines || []); note(estimated()); }
    $("empty").textContent = !s.title || lines.length ? "" : s.source === "searching..." ? "Finding lyrics…" : s.source;
    // no lyrics at all: give the whole window to the cover
    main.classList.toggle("solo", !!s.title && !lines.length && s.source !== "searching...");
  } catch {
    if (++misses > 8) { $("empty").textContent = "Lyrics program closed"; window.close(); }
  }
  setTimeout(poll, 250);
}

async function recolour(from) {
  const img = new Image();
  img.src = `data:image/png;base64,${from}`;
  try { await img.decode(); } catch { return; }
  if (from === art) tint(img);
}

let sharpFor = "", sharpSong = "", sharpUrl = "", shown = "", shownFor = "";

async function setCover(url) {
  if (url === shown) return;
  shown = url;
  const img = new Image();
  img.src = url;
  try {
    await img.decode();
  } catch {  // the sharp copy failed to load: go back to Spotify's own
    if (url === shown) { shown = ""; if (url === sharpUrl) sharpSong = ""; }
    return;
  }
  if (url !== shown) return;
  const fresh = shownFor !== sharpFor, box = $("sleeve"), old = box.querySelectorAll("img");
  shownFor = sharpFor;
  box.append(img);
  // a new song opens up from the middle and sends a ripple out; a sharper copy of the same cover just fades in
  img.animate(fresh && !still ? [{ clipPath: "circle(0%)", scale: 1.35 }, { clipPath: "circle(72%)", scale: 1 }] : [{ opacity: 0 }, {}],
    { duration: fresh ? 1100 : 700, easing: "cubic-bezier(.3, .7, .1, 1)" }).onfinish = () => old.forEach(el => el.remove());
  const r = box.getBoundingClientRect();
  if (fresh) ripple(r.x + r.width / 2, r.y + r.height / 2, 1.3);
}

// Spotify only hands Windows a small cover; Apple's public search has the same art in high resolution.
async function sharpen(s, song) {
  const norm = t => (t || "").toLowerCase().replace(/\s*[([].*|\s+-\s+.*/g, "").trim();
  try {
    const q = encodeURIComponent(`${s.artist} ${norm(s.title)}`);
    const found = (await (await fetch(`https://itunes.apple.com/search?entity=song&limit=10&term=${q}`)).json()).results;
    // same artist and album only, so a wrong cover never replaces the right one
    const hit = found.find(r => norm(s.album) && norm(r.collectionName) === norm(s.album) && norm(s.artist).includes(norm(r.artistName).split(/ *[,&] */)[0]));
    if (!hit || song !== sharpFor) return;
    sharpUrl = hit.artworkUrl100.replace("100x100", "2000x2000");
    sharpSong = song;
    setCover(sharpUrl);
  } catch {}  // offline or blocked: the small cover stays
}

function build(data) {
  const arriving = !lines.length;
  for (const { el } of lines) {
    el.style.pointerEvents = "none";
    el.animate([{}, { opacity: 0 }], { duration: 280, fill: "forwards" }).onfinish = () => el.remove();
  }
  lines = [];
  let last = 0;
  const add = (start, el, parts, dots) => {
    el.classList.add("line");
    el.onclick = () => { if (!dragged) seek(start - offset); };
    view.append(el);
    lines.push({ start, el, parts, dots, rows: [], holds: parts.holds || [], v: 0 });
  };
  for (const [start, end, raw] of data) {
    if (start - last > 6) {  // instrumental break: three dots that fill until the next line
      const dots = document.createElement("div");
      dots.className = "dots";
      const from = last, third = (start - .5 - from) / 3, parts = [0, 1, 2].map(n => {
        const span = dots.appendChild(document.createElement("i"));
        return { at: from + n * third, dur: third, span };  // done half a second early, to clear the way
      });
      add(from, dots, parts, true);
    }
    const el = document.createElement("div"), parts = [];
    parts.holds = [];
    // backing vocals, "(like this)" at the end of a line, get a smaller row of their own
    const echo = raw.findIndex(w => w[2].startsWith("("));
    const echoes = echo >= 0 && raw.slice(echo).findIndex(w => w[2].includes(")")) === raw.length - 1 - echo;
    if (echoes && !echo) el.classList.add("echo");
    let box = el, group = null;
    raw.forEach(([at, sung, text], n) => {
      if (echoes && n === echo && n) { box = el.appendChild(document.createElement("div")); box.className = "echo"; group = null; }
      if (!group) { group = document.createElement("span"); group.className = "word"; box.append(group); }
      // close tiny gaps between words so the sweep flows instead of stopping and starting
      let dur = Math.max(sung, .14);
      const gap = raw[n + 1] ? raw[n + 1][0] - at - dur : 1;
      if (gap > 0 && gap < .45) dur += gap;
      const word = (echoes ? text.replace(/[()]/g, "") : text).trimEnd();
      // a long note ("ohhh") gets its own effect, letter by letter where the script allows splitting
      const long = word && sung >= .75 && sung / word.length >= .14;
      const pieces = long && /^[\p{Script=Latin}\p{Script=Cyrillic}\p{Script=Greek}\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}'’"“”,.!?…~ー-]+$/u.test(word) ? [...word] : [word];
      const hold = long ? { at, end: at + dur, word, box, count: pieces.length, power: clamp(.45 + (sung - .75) * .45), next: at } : null;
      if (hold) parts.holds.push(hold);
      pieces.forEach((piece, k) => {
        const span = group.appendChild(document.createElement("span"));
        span.className = "part";
        span.textContent = piece;
        const w = { at: at + k * dur / pieces.length, dur: dur / pieces.length, end: at + dur, span, k, hold, letters: piece.length, pose: [0, 0, 0, 1, 0] };
        if (hold && !k) hold.first = w;
        parts.push(w);
      });
      if (/\s$/.test(text)) { box.append(" "); group = null; }  // lines wrap between words, never inside one
    });
    add(start, el, parts);
    last = end;
  }
  active = null;
  browse(0);
  measure();
  drawWave();
  if (arriving && !still) lines.arriving = true;
}

// The progress bar shows the song's singing: the more letters are sung in a stretch, the taller its bar.
const bars = Array.from({ length: 64 }, () => bar.appendChild(document.createElement("i")));
let played = -1;
function drawWave() {
  const load = bars.map(() => 0);
  for (const l of lines) if (!l.dots) for (const w of l.parts) {
    const n = Math.floor(w.at / state.duration * bars.length);
    if (n in load) load[n] += w.letters;
  }
  const smooth = load.map((v, n) => v * .6 + ((load[n - 1] || 0) + (load[n + 1] || 0)) * .2), top = Math.max(...smooth, 1);
  bars.forEach((el, n) => el.style.setProperty("--h", (smooth[n] / top).toFixed(3)));
}

// Sizes are read once here, so the animation never has to ask the browser for them.
function measure() {
  const box = view.getBoundingClientRect();
  view.x = box.x;
  view.y = box.y;
  for (const l of lines) {
    l.h = l.el.offsetHeight;
    if (l.dots) continue;
    const em = parseFloat(getComputedStyle(l.el).fontSize);
    l.edge = em * .22;  // half of the soft edge in .part
    l.rows = [];
    for (const w of l.parts) {
      const top = w.top = w.span.offsetTop;
      w.high = w.span.offsetHeight;
      w.x = w.span.offsetLeft;
      w.wide = w.span.offsetWidth;
      w.reach = null;
      if (!l.rows.length || Math.abs(top - l.rows.at(-1).top) > em * .4) l.rows.push(Object.assign([], { top }));
      l.rows.at(-1).push(w);
    }
    // each word hands the sweep to the next one in its row
    for (const row of l.rows) row.forEach((w, n) => {
      w.from = n ? w.x : w.x - l.edge;
      w.to = row[n + 1] ? row[n + 1].x : w.x + w.wide + l.edge;
    });
  }
}

function seek(t) {
  t = clamp(t, 0, state.duration || 0);
  base = t;
  baseAt = performance.now();
  hold = baseAt + 1200;
  browse(0);
  post(`seek/${t.toFixed(3)}`);
}

function toggle() {  // answer the press at once; Spotify confirms a moment later
  if (state.title) {
    base = clock();
    baseAt = performance.now();
    hold = baseAt + 1200;
    state.playing = !state.playing;
    main.classList.toggle("paused", !state.playing);
  }
  post("toggle");
}

// Manual scrolling; the view returns to the song after a few quiet seconds.
function browse(by) {
  clearTimeout(scrollTimer);
  const at = lines[Math.max(active || 0, 0)];
  scroll = by && at ? clamp(scroll + by, at.top - lines.at(-1).top, at.top) : 0;
  view.classList.toggle("browsing", scroll !== 0);
  $("back").classList.toggle("show", scroll !== 0);
  if (scroll) scrollTimer = setTimeout(() => browse(0), 3500);
  if (active !== null) layout(active);
}

function place(l) {
  l.el.style.translate = `0 ${l.y}px`;
  const hidden = l.y > view.high + 80 || l.y < -l.h - 80;
  if (hidden !== l.hidden) l.el.style.visibility = (l.hidden = hidden) ? "hidden" : "";
}

// Give every line its new place. Each glides there on its own, a beat after the one above it.
function layout(i, snap) {
  const at = Math.max(i, 0), high = view.high = view.clientHeight;
  let y = 0;
  lines.forEach((l, n) => { l.top = y; if (!l.dots || n === i) y += l.h + 16; });  // dots only take space while they run
  const shift = high * .36 - lines[at].top + scroll;
  if (!snap && !scroll && Math.abs(lines[at].y - lines[at].top - shift) > high * 1.5) {  // a far seek fades instead of flying past everything
    snap = true;
    view.animate([{ opacity: 0 }, {}], { duration: 500, easing: "ease-out" });
  }
  const down = lines[at].y < lines[at].top + shift;  // moving down, the beat would push lines into each other
  lines.forEach((l, n) => {
    l.el.classList.toggle("on", n === i);
    l.el.classList.toggle("past", n < i);
    l.el.classList.toggle("near", Math.abs(n - i) < 2);
    l.el.style.setProperty("--blur", `${Math.min(Math.abs(n - at) * .9, 4)}px`);
    l.goal = Math.round((l.top + shift) * devicePixelRatio) / devicePixelRatio;  // whole pixels keep resting text sharp
    l.wait = scroll || down ? 0 : clamp(n - at + 1, 0, 7) * .03;
    if (snap || still || l.y === undefined) { l.y = l.to = l.goal; l.v = l.wait = 0; place(l); }
  });
}

// Springs instead of fixed transitions: when lines come quickly, the movement carries on without a jolt.
function glide(dt) {
  const [pull, brake] = scroll ? [340, 34] : [105, 18];
  for (const l of lines) {
    if ((l.wait -= dt) <= 0) l.to = l.goal;
    if (l.y === l.to) continue;
    for (let left = dt; left > 0; left -= .004) {
      const step = Math.min(left, .004);
      l.v += ((l.to - l.y) * pull - l.v * brake) * step;
      l.y += l.v * step;
    }
    if (Math.abs(l.to - l.y) < .2 && Math.abs(l.v) < 3) { l.y = l.to; l.v = 0; }
    place(l);
  }
}

// The long-note effect: outlines of the word drift outwards, ripples run through the background, sparks rise.
function ring(l, hold) {
  const w = hold.first, x = view.x + w.x + w.wide * hold.count / 2, y = view.y + l.y + w.top + w.high / 2;
  ripple(x, y, .5 + hold.power * .7);
  dust.throw(x, y, 5 + hold.power * 6);
  if (still) return;
  const ghost = document.createElement("span");
  ghost.className = "ghost";
  ghost.textContent = hold.word;
  ghost.style.left = `${w.x}px`;
  ghost.style.top = `${w.top}px`;
  hold.box.append(ghost);
  ghost.animate([{ opacity: .2 + hold.power * .25, scale: 1.06 }, { opacity: 0, scale: 1.2 + hold.power * .25 }],
    { duration: 850, easing: "cubic-bezier(.15, .6, .4, 1)" }).onfinish = () => ghost.remove();
}

const REST = [0, 0, 0, 1, 0];  // a word's pose: raised, enlarged, turned, brightness, pushed aside

// Fill and move the words of one line. Returns how strongly it is being sung, 0 to 1.
function sing(l, on, now, dt) {
  let voice = 0;
  if (l.dots) {
    for (const w of l.parts) {
      const d = clamp((now - w.at) / w.dur);
      if (d !== w.reach) w.span.style.setProperty("--d", w.reach = d);
    }
    return 0;
  }
  for (const row of l.rows) {
    let front = row[0].from;
    for (const w of row) if (now > w.at) front = w.from + (w.to - w.from) * clamp((now - w.at) / w.dur);
    for (const w of row) {
      const reach = clamp(front - w.x, -l.edge, w.wide + l.edge);
      if (reach !== w.reach) w.span.style.setProperty("--x", `${w.reach = reach}px`);
    }
  }
  if (!on && !l.moved) return 0;  // idle line: nothing left to settle
  l.moved = on;
  for (const h of l.holds) {
    if (now < h.at) h.next = h.at;
    else if (on && state.playing && now < h.end - .2 && now >= h.next) { h.next = now + .8; ring(l, h); }
    // how far the word is stretched: opens up while the note is held, closes when it ends
    h.open = on ? h.power * ease(clamp((now - h.at) / .7)) * (1 - ease(clamp((now - h.end + .1) / .45))) : 0;
  }
  const soft = 1 - Math.exp(-dt * 15);
  for (const row of l.rows) {
    let push = 0;  // a stretched word moves the rest of its row aside
    for (const w of row) {
      const h = w.hold, since = now - w.at, goal = [...REST];
      if (on && since > 0) {
        if (now < w.end) voice = Math.max(voice, h ? .5 + h.power * .5 : .45);
        goal[0] = .05 * (1 - (1 - clamp(since / .35)) ** 3);
        goal[3] = now > w.end + .08 ? .5 : 1;  // words already sung step back, so the current one is the brightest
        if (!h) goal[1] = .05 * Math.sin(Math.PI * clamp(since / (Math.max(w.dur, .25) + .2)));
      }
      goal[4] = push;
      let tone = 0;
      if (h) {
        const step = Math.min(.1, .6 / h.count), wave = now * 6.8 - w.k * .85;
        goal[4] = push + (w.k * step + .06) * h.open;  // the first letter grows too, so keep it off the word before
        if (w.k === h.count - 1) push += (h.count * step + .1) * h.open;
        tone = h.open * ease(clamp(since / .3));
        goal[0] += tone * (.06 + .075 * Math.sin(wave));
        goal[1] = tone * .1;
        goal[2] = tone * 4 * Math.cos(wave);
        if (tone !== w.tone) w.span.style.setProperty("--tone", `${((w.tone = tone) * 60).toFixed(1)}%`);
        if (tone > .3 && state.playing && Math.random() < dt * 5) dust.throw(view.x + w.x + w.wide / 2, view.y + l.y + w.top + w.high * .3, 1);
      }
      let busy = false;
      goal.forEach((v, n) => {
        w.pose[n] += (v - w.pose[n]) * soft;
        if (Math.abs(w.pose[n] - REST[n]) > .002) busy = true;
      });
      if (busy) l.moved = true;
      else w.pose = [...REST];
      const [up, big, turn, light, aside] = w.pose.map(v => +v.toFixed(3));
      const look = `translate(${aside}em, ${-up}em) rotate(${turn}deg) scale(${1 + big})`;
      if (look !== w.look) w.span.style.transform = w.look = look;
      if (light !== w.light) w.span.style.opacity = w.light = light;
    }
  }
  return voice;
}

let before = 0;
function frame(time) {
  const dt = Math.min((time - before) / 1000, 1);  // a covered window draws once a second
  before = time;
  const now = clock() + .2 + offset;  // the eye reads a fill slightly late
  if (state.duration) {
    const t = scrub ?? clamp(clock(), 0, state.duration);
    const at = t / state.duration * bars.length, n = Math.min(Math.floor(at), bars.length - 1);
    if (n !== played) { played = n; bars.forEach((el, k) => el.style.setProperty("--f", k < n ? 1 : 0)); }
    bars[n].style.setProperty("--f", (at - n).toFixed(3));
    $("at").textContent = stamp(t);
    $("len").textContent = `-${stamp(state.duration - t)}`;
  }
  let i = -1;
  while (i + 1 < lines.length && (lines[i + 1].start <= now || lines[i + 1].start <= now + .35 && !(lines[i]?.parts.some(w => w.at + w.dur > now)))) i++;
  if (lines.length && i !== active) {
    const fresh = active === null;
    layout(active = i, fresh);
    if (!fresh && i >= 0 && !lines[i].dots) ripple(view.x + 60, view.y + view.high * .4, .35);  // every new line stirs the background a little
    if (fresh) lines.filter(l => !l.hidden).forEach((l, n) => l.el.animate(
      [{ opacity: 0, transform: `translateY(${lines.arriving ? 70 : 0}px)` }, {}],
      { duration: lines.arriving ? 1000 : 400, delay: lines.arriving ? n * 55 : 0, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "backwards" }));
  }
  glide(dt);
  let voice = 0;
  lines.forEach((l, n) => voice = Math.max(voice, sing(l, n === i, now, dt)));
  background(dt, state.playing ? voice : 0, state.playing);
  $("cover").style.scale = (1 + wash.glow * .014).toFixed(4);  // the cover breathes with the voice
  requestAnimationFrame(frame);
}

const barTime = e => { const r = bar.getBoundingClientRect(); return clamp((e.clientX - r.left) / r.width) * (state.duration || 0); };
bar.onpointerdown = e => { bar.setPointerCapture(e.pointerId); bar.classList.add("drag"); scrub = barTime(e); };
bar.onpointermove = e => { if (scrub !== null) scrub = barTime(e); };
bar.onpointerup = () => { if (scrub !== null) seek(scrub); scrub = null; bar.classList.remove("drag"); };
bar.onpointercancel = () => { scrub = null; bar.classList.remove("drag"); };

let pressY = null, lastY = 0;
view.addEventListener("wheel", e => browse(-e.deltaY), { passive: true });
view.onpointerdown = e => { pressY = lastY = e.clientY; dragged = false; };
view.onpointermove = e => {
  if (pressY === null) return;
  if (!dragged && Math.abs(e.clientY - pressY) > 6) { dragged = true; view.setPointerCapture(e.pointerId); }
  if (dragged) { browse(e.clientY - lastY); lastY = e.clientY; }
};
view.onpointerup = view.onpointercancel = () => pressY = null;
new ResizeObserver(() => { measure(); if (active !== null) layout(active, true); }).observe(view);

// The cover leans towards the pointer and catches the light.
const tilt = (x, y) => {
  for (const [name, value] of [["--rx", `${-y * 14}deg`], ["--ry", `${x * 14}deg`], ["--gx", `${(x + .5) * 100}%`], ["--gy", `${(y + .5) * 100}%`]]) $("cover").style.setProperty(name, value);
};
if (!still) $("cover").onpointermove = e => { const r = $("cover").getBoundingClientRect(); tilt((e.clientX - r.left) / r.width - .5, (e.clientY - r.top) / r.height - .5); };
$("cover").onpointerleave = () => tilt(0, 0);
$("cover").onclick = $("toggle").onclick = toggle;

for (const id of ["prev", "next"]) $(id).onclick = () => {
  post(id);
  // the arrows roll forward one place: one grows in, one slides on, one shrinks away
  const [first, second, third] = $(id).querySelectorAll("path"), roll = { duration: 480, easing: "cubic-bezier(.3, 1.25, .4, 1)" };
  first.animate([{ scale: 0 }, { scale: 1 }], roll);
  second.animate([{ translate: 0 }, { translate: "11px" }], roll);
  third.animate([{ scale: 1, translate: 0 }, { scale: 0, translate: "9px" }], roll);
};
addEventListener("keydown", e => {
  if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
  offset += e.key === "ArrowRight" ? .1 : -.1;
  offsets[`${state.title}|${state.artist}`] = offset;
  localStorage.offsets = JSON.stringify(offsets);
  note(`Lyrics timing ${offset > 0 ? "+" : ""}${offset.toFixed(1)}s`, true);
});
const fullscreen = () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
$("full").onclick = fullscreen;
async function pin() {
  const on = $("pin").getAttribute("aria-pressed") !== "true";
  if ((await post(on ? "pin" : "unpin")).ok) $("pin").setAttribute("aria-pressed", on);
  else note("Could not pin this window", true);
}
let size = +localStorage.size || 1;
function resize(by) {
  size = clamp(size + by, .6, 1.6);
  localStorage.size = size;
  document.documentElement.style.setProperty("--size", size);
  measure();
  if (active !== null) layout(active);
}
resize(0);
$("pin").onclick = pin;
$("bigger").onclick = () => resize(.1);
$("smaller").onclick = () => resize(-.1);
$("back").onclick = () => browse(0);
addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey) return;  // leave browser zoom and friends alone
  const action = { f: fullscreen, p: pin, " ": toggle, "+": () => resize(.1), "=": () => resize(.1), "-": () => resize(-.1), escape: () => browse(0) }[e.key.toLowerCase()];
  if (!action) return;
  e.preventDefault();  // space would otherwise also press the focused button
  action();
});
let idle = 0;
addEventListener("pointermove", () => {
  document.body.classList.remove("idle");
  clearTimeout(idle);
  idle = setTimeout(() => document.body.classList.add("idle"), 3000);
});
poll();
requestAnimationFrame(frame);
