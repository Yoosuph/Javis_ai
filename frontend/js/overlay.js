import { ArcCore } from "./core.js";

const core = new ArcCore(document.getElementById("core"));
const hud = document.getElementById("hudtxt");
const line = document.getElementById("line");
const ctx = hud.getContext("2d", { alpha: true });

const scraps = [
  "ARC STABLE",
  "UPLINK OK",
  "BIOMETRIC LOCK",
  "AUDIO BUS",
  "JAVIS v0.1",
  "LAT  0.4",
  "SYS · DESK",
  "CORE TEMP NOM",
];

function fit() {
  const dpr = Math.min(devicePixelRatio || 1, 2);
  hud.width = Math.floor(hud.clientWidth * dpr);
  hud.height = Math.floor(hud.clientHeight * dpr);
}
window.addEventListener("resize", fit);
fit();

let state = "standby";
let t0 = performance.now();

function paint(now) {
  const w = hud.width;
  const h = hud.height;
  const cx = w / 2;
  const cy = h / 2;
  const m = Math.min(w, h);
  const t = (now - t0) / 1000;
  ctx.clearRect(0, 0, w, h);
  ctx.font = `${Math.max(9, m * 0.028)}px "IBM Plex Mono", monospace`;
  ctx.fillStyle = "rgba(143,232,220,0.72)";
  ctx.textAlign = "center";

  const n = scraps.length;
  for (let i = 0; i < n; i += 1) {
    const a = t * 0.22 + (i / n) * Math.PI * 2;
    const r = m * 0.30;
    const x = cx + Math.cos(a) * r;
    const y = cy + Math.sin(a) * r;
    ctx.globalAlpha = 0.35 + 0.45 * (0.5 + 0.5 * Math.sin(t * 2 + i));
    ctx.fillText(scraps[i], x, y);
  }
  ctx.globalAlpha = 1;

  ctx.strokeStyle = "rgba(143,232,220,0.28)";
  ctx.lineWidth = 1;
  const tickR = m * 0.24;
  for (let i = 0; i < 36; i += 1) {
    const a = (i / 36) * Math.PI * 2;
    const long = i % 6 === 0;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(a) * (tickR - (long ? 10 : 4)), cy + Math.sin(a) * (tickR - (long ? 10 : 4)));
    ctx.lineTo(cx + Math.cos(a) * tickR, cy + Math.sin(a) * tickR);
    ctx.stroke();
  }

  ctx.fillStyle = state === "speaking" ? "#efc56a" : "#8fe8dc";
  ctx.font = `${Math.max(10, m * 0.032)}px "IBM Plex Mono", monospace`;
  ctx.fillText(state.toUpperCase(), cx, cy + m * 0.33);

  requestAnimationFrame(paint);
}
requestAnimationFrame(paint);

function show(text) {
  if (!text) return;
  line.textContent = text;
  line.classList.add("on");
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    let data;
    try {
      data = JSON.parse(ev.data);
    } catch {
      return;
    }
    if (data.type === "status") {
      state = data.state || "standby";
      core.setState(state);
      if (data.message && !/^(speaking|computing|listening|transcribing)/i.test(data.message)) {
        show(data.message);
      }
    }
    if (data.type === "level") core.setLevel(data.rms || 0, data.speech, data.source || "mic");
    if (data.type === "heard" && data.text) show(data.text);
    if (data.type === "reply" && data.text) show(data.text);
    if (data.type === "task" && data.text) show(data.text);
  };
  ws.onclose = () => setTimeout(connect, 800);
}
connect();
