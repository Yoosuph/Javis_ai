const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export class ArcCore {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { alpha: true });
    this.compact = canvas.getAttribute("data-compact") === "1";
    this.state = "booting";
    this.energy = 0;
    this.source = "mic";
    this.speech = false;
    this.ready = false;
    this.boot = 0;
    this.t0 = performance.now();
    window.addEventListener("resize", () => this.resize());
    this.resize();
    this.frame = requestAnimationFrame((t) => this.draw(t));
  }

  setState(state) {
    this.state = state || "standby";
  }

  setLevel(rms, speech, source) {
    const gain = source === "tts" ? 3.2 : 7.2;
    const target = Math.min(1, Math.pow(Math.max(rms, 0) * gain, 0.62));
    this.energy += (target - this.energy) * (target > this.energy ? 0.45 : 0.18);
    this.speech = Boolean(speech);
    if (source) this.source = source;
  }

  setReady(ready) {
    this.ready = ready;
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    this.canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    this.dpr = dpr;
  }

  draw(now) {
    const ctx = this.ctx;
    const w = this.canvas.width;
    const h = this.canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const m = Math.min(w, h);
    const t = (now - this.t0) / 1000;
    if (!reduce && this.boot < 1) this.boot = Math.min(1, this.boot + 0.02);
    else this.boot = 1;
    ctx.clearRect(0, 0, w, h);

    const speaking = this.state === "speaking" || this.source === "tts";
    const gold = speaking || this.state === "thinking";
    const e = this.energy;
    const pack = this.compact ? 0.58 : 1;
    const r = m * (0.30 + e * 0.10) * this.boot * pack;
    const glowR = r * (this.compact ? 1.42 : 2.05);

    const g = ctx.createRadialGradient(cx, cy, r * 0.05, cx, cy, glowR);
    if (gold) {
      g.addColorStop(0, `rgba(255, 241, 194, ${0.95})`);
      g.addColorStop(this.compact ? 0.42 : 0.28, `rgba(239, 197, 106, ${0.55 + e * 0.25})`);
      g.addColorStop(1, "rgba(239, 197, 106, 0)");
    } else {
      g.addColorStop(0, `rgba(232, 255, 250, ${0.88})`);
      g.addColorStop(this.compact ? 0.42 : 0.3, `rgba(143, 232, 220, ${0.42 + e * 0.3})`);
      g.addColorStop(1, "rgba(143, 232, 220, 0)");
    }
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, glowR, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.translate(cx, cy);
    const lobes = 5;
    ctx.beginPath();
    for (let i = 0; i <= 96; i += 1) {
      const a = (i / 96) * Math.PI * 2;
      const wobble = 1 + e * 0.22 * Math.sin(a * lobes + t * (reduce ? 0 : 2.4));
      const rr = r * wobble;
      const x = Math.cos(a) * rr;
      const y = Math.sin(a) * rr;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fillStyle = gold ? "rgba(239, 197, 106, 0.55)" : "rgba(143, 232, 220, 0.38)";
    ctx.fill();
    ctx.restore();

    const bars = 48;
    for (let i = 0; i < bars; i += 1) {
      const a = (i / bars) * Math.PI * 2 - Math.PI / 2;
      const pulse = 0.25 + 0.75 * Math.abs(Math.sin(i * 0.7 + e * 9 + t * 3));
      const len = (4 + e * 26 * pulse) * this.dpr;
      const inner = r * 1.15;
      ctx.strokeStyle = gold ? "rgba(255, 247, 214, 0.85)" : "rgba(217, 255, 248, 0.75)";
      ctx.globalAlpha = 0.25 + e * 0.7;
      ctx.lineWidth = 1.6 * this.dpr;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
      ctx.lineTo(cx + Math.cos(a) * (inner + len), cy + Math.sin(a) * (inner + len));
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    this.frame = requestAnimationFrame((n) => this.draw(n));
  }
}

window.ArcCore = ArcCore;
