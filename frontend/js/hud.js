import { ArcCore } from "./core.js";

const $ = (id) => document.getElementById(id);
const core = new ArcCore($("core"));
const lineEl = $("line");

let ws;
let ptt = false;
let serverMic = false;
let recCtx = null;
let recProc = null;
let recStream = null;
let recChunks = [];
let recRate = 48000;

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    try {
      onEvent(JSON.parse(ev.data));
    } catch {
      /* ignore */
    }
  };
  ws.onclose = () => setTimeout(connect, 800);
}

function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
}

function onEvent(ev) {
  if (ev.type === "status") {
    const state = ev.state || "standby";
    core.setState(state);
    core.setReady(Boolean(ev.ready));
    $("phase").dataset.state = state;
    $("phase").textContent = (
      { booting: "BOOT", standby: "STANDBY", listening: "LISTENING", thinking: "COMPUTING", speaking: "SPEAKING", error: "FAULT" }[state] || state.toUpperCase()
    );
    if (ev.message) {
      $("message").textContent = ev.message;
      $("message").hidden = /^(speaking|computing|listening|transcribing)/i.test(ev.message);
    }
    if (ev.heard) {
      $("heard").textContent = ev.heard;
      $("panel-you").classList.toggle("is-empty", !ev.heard);
    }
    if (ev.reply) {
      $("reply").textContent = ev.reply;
      $("panel-him").classList.toggle("is-empty", !ev.reply);
    }
    setPill("brain-pill", `brain · ${ev.brain || "—"}`, Boolean(ev.brain_ready));
    setPill("ear-pill", `ear · ${ev.stt || "—"}`, ev.stt && ev.stt !== "none");
    setPill("voice-pill", `voice · ${ev.tts || ev.voice || "—"}`, ev.tts && ev.tts !== "none");
    serverMic = Boolean(ev.mic);
    setPill("mic-pill", ev.mic ? "mic · live" : "mic · hold space", ev.mic, !ev.mic);
    $("sysline").textContent = ev.ready ? "SYS.01 · online" : "SYS.01 · booting";
  }
  if (ev.type === "level") core.setLevel(ev.rms || 0, ev.speech, ev.source || "mic");
  if (ev.type === "heard" && ev.text) $("heard").textContent = ev.text;
  if (ev.type === "reply" && ev.text) {
    $("reply").textContent = ev.text;
    $("panel-him").classList.remove("is-empty");
  }
  if (ev.type === "task") renderTasks(ev);
}

function setPill(id, text, on, warn) {
  const el = $(id);
  el.textContent = text;
  el.classList.toggle("on", Boolean(on));
  el.classList.toggle("warn", Boolean(warn));
}

function renderTasks(ev) {
  const box = $("tasks");
  const list = $("task-list");
  const items = ev.items || [];
  list.innerHTML = "";
  box.classList.toggle("is-empty", items.length === 0);
  for (const item of items) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = item.name || item.path;
    btn.title = item.path || "";
    btn.addEventListener("click", () => send({ type: "open", path: item.path }));
    li.appendChild(btn);
    list.appendChild(li);
  }
}

function tickClock() {
  $("clock").textContent = new Date().toLocaleTimeString("en-GB", { hour12: false });
}

async function startPtt() {
  if (ptt) return;
  ptt = true;
  if (serverMic) {
    send({ type: "ptt", on: true });
    return;
  }
  recChunks = [];
  try {
    recStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    recCtx = new AudioContext();
    recRate = recCtx.sampleRate;
    const src = recCtx.createMediaStreamSource(recStream);
    recProc = recCtx.createScriptProcessor(4096, 1, 1);
    recProc.onaudioprocess = (e) => recChunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    const mute = recCtx.createGain();
    mute.gain.value = 0;
    src.connect(recProc);
    recProc.connect(mute);
    mute.connect(recCtx.destination);
  } catch {
    /* server mic */
  }
}

function stopPtt() {
  if (!ptt) return;
  ptt = false;
  if (serverMic) {
    send({ type: "ptt", on: false });
    return;
  }
  if (recChunks.length) {
    const pcm = merge(recChunks);
    const down = downsample(pcm, recRate, 16000);
    const i16 = new Int16Array(down.length);
    for (let i = 0; i < down.length; i += 1) {
      const s = Math.max(-1, Math.min(1, down[i]));
      i16[i] = s < 0 ? s * 32768 : s * 32767;
    }
    const b64 = bytesToB64(new Uint8Array(i16.buffer));
    if (b64.length > 80) send({ type: "audio", pcm: b64, sr: 16000 });
  }
  recChunks = [];
  if (recProc) recProc.disconnect();
  recProc = null;
  if (recCtx) recCtx.close();
  recCtx = null;
  if (recStream) recStream.getTracks().forEach((t) => t.stop());
  recStream = null;
}

function bytesToB64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(s);
}
function merge(chunks) {
  let n = 0;
  for (const c of chunks) n += c.length;
  const out = new Float32Array(n);
  let o = 0;
  for (const c of chunks) {
    out.set(c, o);
    o += c.length;
  }
  return out;
}
function downsample(input, inRate, outRate) {
  if (inRate === outRate) return input;
  const ratio = inRate / outRate;
  const n = Math.round(input.length / ratio);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i += 1) out[i] = input[Math.min(input.length - 1, Math.floor(i * ratio))];
  return out;
}

$("core-btn").addEventListener("pointerdown", (e) => {
  e.preventDefault();
  startPtt();
});
window.addEventListener("pointerup", stopPtt);
window.addEventListener("keydown", (e) => {
  if (e.code === "Space" && document.activeElement !== lineEl) {
    e.preventDefault();
    startPtt();
  }
  if (e.code === "Escape") {
    if (!$("faculties").hidden) {
      $("faculties").hidden = true;
      return;
    }
    send({ type: "sleep" });
  }
  if (e.key === "," && document.activeElement !== lineEl) {
    e.preventDefault();
    $("faculties").hidden = !$("faculties").hidden;
    if (!$("faculties").hidden) loadSettings();
  }
});
window.addEventListener("keyup", (e) => {
  if (e.code === "Space" && document.activeElement !== lineEl) {
    e.preventDefault();
    stopPtt();
  }
});
$("ask").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = lineEl.value.trim();
  if (!text) return;
  $("heard").textContent = text;
  send({ type: "text", text });
  lineEl.value = "";
});

const PRESETS = {
  openai: { url: "https://api.openai.com/v1", model: "gpt-4o-mini", label: "OpenAI" },
  groq: { url: "https://api.groq.com/openai/v1", model: "llama-3.3-70b-versatile", label: "Groq" },
  openrouter: { url: "https://openrouter.ai/api/v1", model: "openai/gpt-4o-mini", label: "OpenRouter" },
  ollama: { url: "http://127.0.0.1:11434/v1", model: "llama3.2", label: "Ollama" },
  custom: { url: "", model: "", label: "" },
};

async function loadSettings() {
  renderSettings(await (await fetch("/api/settings")).json());
}
function renderSettings(data) {
  const auth = data.auth || {};
  $("auth-line").textContent = auth.signed_in
    ? `Grok CLI · ${auth.name || "signed in"} · X session live`
    : auth.hint || "Run grok login.";
  const brains = $("brain-list");
  brains.innerHTML = "";
  for (const p of data.providers || []) {
    const li = document.createElement("li");
    if (p.id === data.active_provider) li.classList.add("active");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pick";
    btn.innerHTML = `${esc(p.label)}<span class="meta">${esc(p.model)} · ${p.ready ? "ready" : "needs key"}</span>`;
    btn.addEventListener("click", () => postJson("/api/brain", { id: p.id }).then(renderSettings));
    li.appendChild(btn);
    if (p.id !== "xai") {
      const drop = document.createElement("button");
      drop.type = "button";
      drop.className = "drop";
      drop.textContent = "Remove";
      drop.addEventListener("click", () =>
        fetch(`/api/providers/${encodeURIComponent(p.id)}`, { method: "DELETE" }).then((r) => r.json()).then(renderSettings),
      );
      li.appendChild(drop);
    }
    brains.appendChild(li);
  }
  const voices = $("voice-list");
  voices.innerHTML = "";
  for (const v of data.voices || []) {
    const li = document.createElement("li");
    if (v.id === data.voice) li.classList.add("active");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pick";
    btn.innerHTML = `${esc(v.label)}<span class="meta">${esc(v.note || "")}</span>`;
    btn.addEventListener("click", () => postJson("/api/voice", { id: v.id }).then(renderSettings));
    li.appendChild(btn);
    voices.appendChild(li);
  }
}
function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
async function postJson(url, body) {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

$("fac-toggle").addEventListener("click", () => {
  $("faculties").hidden = !$("faculties").hidden;
  if (!$("faculties").hidden) loadSettings();
});
$("fac-close").addEventListener("click", () => {
  $("faculties").hidden = true;
});
$("voice-preview").addEventListener("click", () => postJson("/api/voice/preview", {}));
$("preset").addEventListener("change", () => {
  const stock = PRESETS[$("preset").value] || PRESETS.custom;
  if (stock.url) $("prov-url").value = stock.url;
  if (stock.model) $("prov-model").value = stock.model;
  if (stock.label && !$("prov-label").value) $("prov-label").value = stock.label;
});
$("add-brain").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const view = await postJson("/api/providers", {
      preset: $("preset").value,
      label: $("prov-label").value,
      base_url: $("prov-url").value,
      model: $("prov-model").value,
      api_key: $("prov-key").value,
      activate: true,
    });
    $("prov-key").value = "";
    renderSettings(view);
  } catch (err) {
    $("auth-line").textContent = String(err.message || err);
  }
});

setInterval(tickClock, 250);
tickClock();
connect();
$("preset").dispatchEvent(new Event("change"));
if (location.hash === "#faculties") {
  $("faculties").hidden = false;
  loadSettings();
}
