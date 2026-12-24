// Everything behind the lyrics: the flowing colours, the ripples that run through them, and the floating dust.
const $ = id => document.getElementById(id);
const clamp = (x, low = 0, high = 1) => Math.min(Math.max(x, low), high);
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

// The background: the cover's five main colours, flowing into each other. Colours are mixed in OKLab,
// where blends stay clean instead of turning grey, and a fine grain hides the steps of dark gradients.
const wash = { now: null, goal: [[.2, 0, 0, 1], [.27, 0, -.01, 1], [.17, 0, 0, 1], [.24, 0, .01, 1], [.3, 0, 0, .6]], time: 40, speed: 0, glow: 0, draw: null,
  rings: [0, 1, 2, 3].map(() => [0, 0, 9, 0]), ring: 0 };  // a ring is [x, y, age, power]

function toLab(...rgb) {
  const [r, g, b] = rgb.map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b);
  const m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b);
  const s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
  return [.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .808675766 * s];
}

// The five main colours of an image as [lightness, a, b, share of the image].
function mainColours(img) {
  const paint = new OffscreenCanvas(40, 40).getContext("2d"), px = [];
  paint.imageSmoothingQuality = "high";
  paint.drawImage(img, 0, 0, 40, 40);
  const raw = paint.getImageData(0, 0, 40, 40).data;
  for (let i = 0; i < raw.length; i += 4) px.push(toLab(raw[i], raw[i + 1], raw[i + 2]));
  const gap = (p, q) => (p[0] - q[0]) ** 2 * .5 + (p[1] - q[1]) ** 2 * 3 + (p[2] - q[2]) ** 2 * 3;
  const nearest = (p, mids) => mids.reduce((best, m, n) => gap(p, m) < gap(p, mids[best]) ? n : best, 0);
  // start from colours far apart, so a small bright detail gets a group of its own
  let mids = [px[820]], share = [];
  while (mids.length < 5) mids.push(px.reduce((far, p) => gap(p, mids[nearest(p, mids)]) > gap(far, mids[nearest(far, mids)]) ? p : far));
  for (let round = 0; round < 8; round++) {
    const sums = mids.map(() => [0, 0, 0, 0]);
    for (const p of px) { const s = sums[nearest(p, mids)]; s[0] += p[0]; s[1] += p[1]; s[2] += p[2]; s[3]++; }
    mids = mids.map((m, n) => sums[n][3] ? sums[n].slice(0, 3).map(v => v / sums[n][3]) : m);
    share = sums.map(s => s[3] / px.length);
  }
  return mids.map((m, n) => [...m, share[n]]);
}

// Take over the colours of a cover.
function tint(img) {
    const found = mainColours(img).map(c => ({ c, chroma: Math.hypot(c[1], c[2]) }));
  wash.goal = found.map(({ c: [l, a, b, share], chroma }) => {
    const rich = Math.min(1.3, .17 / (chroma + .001));
    // lightness stays between .15 and .43: the sung words stand out on any cover, and black covers still show depth
    return [.15 + .28 * l, a * rich, b * rich, Math.sqrt(share) * (1 + 5 * chroma) + .04];
  });
  const { c, chroma } = found.reduce((p, q) => q.chroma * Math.sqrt(q.c[3]) > p.chroma * Math.sqrt(p.c[3]) ? q : p);
  const soft = Math.min(1, .075 / (chroma + .001));
  const strong = Math.min(1.6, .15 / (chroma + .001)) * clamp(chroma / .03);  // a grey cover stays grey
  const vivid = `oklab(.82 ${c[1] * strong} ${c[2] * strong})`;
  document.documentElement.style.setProperty("--accent", `oklab(.9 ${c[1] * soft} ${c[2] * soft})`);
  document.documentElement.style.setProperty("--vivid", vivid);
  dust.colour(vivid);
  const dark = wash.goal.reduce((p, q) => q[3] > p[3] ? q : p);
  document.querySelector("meta[name=theme-color]").content = `oklab(${dark[0] * .8} ${dark[1] * .8} ${dark[2] * .8})`;
}

const SHADER = `precision highp float;
uniform vec2 size; uniform float time, glow; uniform vec4 colour[5], ring[4];
float grain(vec2 p) { vec3 q = fract(p.xyx * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
void main() {
  vec2 uv = gl_FragCoord.xy / size - .5, wide = vec2(size.x / size.y, 1.) * 1.5, q = uv * wide, p = q;
  float shine = 0.;
  for (int i = 0; i < 4; i++) {  // ripples bend the colours like a drop on water
    vec2 d = q - ring[i].xy * wide;
    float r = length(d), gone = r - ring[i].z * .8;
    float wave = sin(gone * 15.) * exp(-gone * gone * 16.) * ring[i].w * exp(-ring[i].z * 1.2);
    p += d / (r + .001) * wave * .2; shine += wave;
  }
  for (float i = 1.; i < 5.; i++)
    p += vec2(cos(p.y * i * 1.1 + time * .19 + i * 1.9), sin(p.x * i * .9 - time * .15 + i * 2.7)) * .4 / i;
  vec3 lab = vec3(0.); float sum = 0.;
  for (int i = 0; i < 5; i++) {
    float a = float(i) * 2.4 + time * .045;
    vec2 d = p - vec2(cos(a) * 1.05, sin(a * 1.3) * .75);
    float w = colour[i].w * exp(-dot(d, d) * 1.5);
    lab += colour[i].xyz * w; sum += w;
  }
  lab /= sum;
  lab.x += sin(p.x * 1.6 + p.y * 2.2 + time * .11) * .03 + glow * .02 + shine * .035;
  lab *= 1. - .42 * smoothstep(.25, .85, length(uv * vec2(1., .9)));
  vec3 c = vec3(lab.x + .3963377774 * lab.y + .2158037573 * lab.z, lab.x - .1055613458 * lab.y - .0638541728 * lab.z, lab.x - .0894841775 * lab.y - 1.291485548 * lab.z);
  c *= c * c;
  c = max(vec3(4.0767416621 * c.x - 3.3077115913 * c.y + .2309699292 * c.z, -1.2684380046 * c.x + 2.6097574011 * c.y - .3413193965 * c.z, -.0041960863 * c.x - .7034186147 * c.y + 1.707614701 * c.z), 0.);
  c = mix(12.92 * c, 1.055 * pow(c, vec3(1. / 2.4)) - .055, step(.0031308, c));
  gl_FragColor = vec4(c + (grain(gl_FragCoord.xy) + grain(gl_FragCoord.xy + 71.) - 1.) * .011, 1.);
}`;

function startWash() {
  const canvas = $("bg"), gl = canvas.getContext("webgl", { alpha: false, antialias: false });
  if (!gl) return;  // no graphics support: the plain dark page stays
  const program = gl.createProgram();
  for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 at; void main() { gl_Position = vec4(at, 0., 1.); }"], [gl.FRAGMENT_SHADER, SHADER]]) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, text);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) return console.error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);  // one triangle over the whole window
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(gl.getAttribLocation(program, "at"), 2, gl.FLOAT, false, 0, 0);
  const at = Object.fromEntries(["size", "time", "glow", "colour", "ring"].map(name => [name, gl.getUniformLocation(program, name)]));
  wash.draw = () => {
    const wide = innerWidth * devicePixelRatio, high = innerHeight * devicePixelRatio;
    const fit = Math.min(1, Math.sqrt(2.2e6 / (wide * high)));  // full HD is enough for a soft gradient
    const w = Math.round(wide * fit), h = Math.round(high * fit);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; gl.viewport(0, 0, w, h); }
    gl.uniform2f(at.size, w, h);
    gl.uniform1f(at.time, wash.time);
    gl.uniform1f(at.glow, wash.glow);
    gl.uniform4fv(at.colour, wash.now.flat());
    gl.uniform4fv(at.ring, wash.rings.flat());
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}
$("bg").addEventListener("webglcontextlost", e => { e.preventDefault(); wash.draw = null; });
$("bg").addEventListener("webglcontextrestored", startWash);
startWash();

// Send a ripple through the colours from a point in the window.
function ripple(x, y, power) {
  if (!still) wash.rings[wash.ring++ % 4] = [x / innerWidth - .5, .5 - y / innerHeight, 0, power];
}

// Specks of light: a few always drift in the background, and long notes throw off more.
const dust = {
  paint: $("dust").getContext("2d"), dot: new OffscreenCanvas(32, 32), sparks: [],
  motes: Array.from({ length: 34 }, () => ({ x: Math.random(), y: Math.random(), near: .3 + Math.random() * .7, turn: Math.random() * 6.3 })),
  colour(css) {
    const p = this.dot.getContext("2d"), fade = p.createRadialGradient(16, 16, 0, 16, 16, 16);
    fade.addColorStop(0, "#fff"); fade.addColorStop(.25, css); fade.addColorStop(1, "transparent");
    p.clearRect(0, 0, 32, 32); p.fillStyle = fade; p.fillRect(0, 0, 32, 32);
  },
  throw(x, y, count) {
    if (still) return;
    for (; count > 0; count--) this.sparks.push({ x: x + (Math.random() - .5) * 26, y: y + (Math.random() - .5) * 18,
      vx: (Math.random() - .5) * 46, vy: -18 - Math.random() * 52, age: 0, life: 1.1 + Math.random() * 1.3, size: 3 + Math.random() * 5, turn: Math.random() * 6.3 });
  },
  draw(dt) {
    const { paint, dot } = this, w = innerWidth, h = innerHeight, t = wash.time;
    if (paint.canvas.width !== Math.round(w * devicePixelRatio) || paint.canvas.height !== Math.round(h * devicePixelRatio)) {
      paint.canvas.width = Math.round(w * devicePixelRatio); paint.canvas.height = Math.round(h * devicePixelRatio);
    }
    paint.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    paint.clearRect(0, 0, w, h);
    for (const m of this.motes) {
      const x = (m.x + Math.sin(t * .13 + m.turn) * .03) * w, y = (((m.y - t * .009 * m.near) % 1 + 1) % 1) * (h + 40) - 20, size = 3 + m.near * 7;
      paint.globalAlpha = (.14 + .12 * Math.sin(t * .7 + m.turn * 3)) * m.near * (1 + wash.glow);
      paint.drawImage(dot, x, y, size, size);
    }
    this.sparks = this.sparks.filter(s => (s.age += dt) < s.life);
    for (const s of this.sparks) {
      s.x += (s.vx + Math.sin(s.age * 4 + s.turn) * 22) * dt;
      s.y += s.vy * dt;
      s.vx *= 1 - dt * .9;
      paint.globalAlpha = Math.min(1, s.age * 6) * (1 - s.age / s.life) ** 1.4;
      paint.drawImage(dot, s.x - s.size / 2, s.y - s.size / 2, s.size, s.size);
    }
  },
};
dust.colour("#fff");

// Draw one frame. voice: how strongly someone is singing right now, 0 to 1.
function background(dt, voice, playing) {
  const near = rate => 1 - Math.exp(-dt * rate);
  wash.now ??= wash.goal.map(c => [...c]);
  wash.now.forEach((c, n) => c.forEach((v, k) => c[k] += (wash.goal[n][k] - v) * near(1.8)));
  wash.speed += ((still ? 0 : playing ? 1 : .12) - wash.speed) * near(1.5);  // calms down on pause
  wash.glow += (voice - wash.glow) * near(voice > wash.glow ? 5 : 1.6);  // brightens a little with the voice
  wash.time += dt * wash.speed;
  for (const ring of wash.rings) ring[2] += dt;
  wash.draw?.();
  dust.draw(dt);
}
