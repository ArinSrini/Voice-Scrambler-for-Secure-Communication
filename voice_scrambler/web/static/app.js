const $ = (id) => document.getElementById(id);
let sid = null;

function draw(canvas, peaks, color) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const g = canvas.getContext("2d");
  g.scale(dpr, dpr);
  g.clearRect(0, 0, w, h);
  const bw = w / peaks.length;
  g.fillStyle = color;
  peaks.forEach((p, i) => {
    const bh = Math.max(1, p * (h - 12));
    g.fillRect(i * bw + 0.5, (h - bh) / 2, Math.max(1, bw - 1), bh);
  });
}

function stats(el, rows) {
  el.innerHTML = rows.map(([k, v, cls]) => `<dt>${k}</dt><dd class="${cls || ""}">${v}</dd>`).join("");
}

function setAudio(el, url) { el.src = url + "?t=" + Date.now(); el.hidden = false; }

async function encrypt(body) {
  $("stats-enc").innerHTML = "<dt>encrypting…</dt><dd></dd>";
  const r = await fetch("/api/encrypt", { method: "POST", body });
  const d = await r.json();
  sid = d.id;
  draw($("wave-plain"), d.peaks_plain, "#7aa2f7");
  draw($("wave-cipher"), d.peaks_cipher, "#3b4552");
  $("hex").textContent = d.hex;
  setAudio($("play-plain"), `/audio/${sid}/original.wav`);
  setAudio($("play-cipher"), `/audio/${sid}/intercepted.wav`);
  stats($("stats-enc"), [
    ["duration", `${d.seconds} s`],
    ["ciphertexts", d.frames],
    ["encrypt time", `${d.encrypt_ms} ms`],
    ["speed", `${d.realtime_factor}× real time`, "ok"],
  ]);
  stats($("stats-relay"), [
    ["payload", `${d.plain_kb} KB → ${d.cipher_kb} KB`],
    ["relay can decrypt", "no", "ok"],
  ]);
  $("gain").disabled = false; $("gain").value = 1; $("gain-out").textContent = "1×";
  $("decrypt").disabled = false;
  $("stats-dec").innerHTML = ""; $("play-dec").hidden = true;
  draw($("wave-dec"), new Array(240).fill(0), "#5eead4");
}

$("sample").onclick = () => encrypt(new FormData());
$("upload").onchange = (e) => {
  const fd = new FormData(); fd.append("audio", e.target.files[0]); encrypt(fd);
};

$("gain").oninput = (e) => { $("gain-out").textContent = e.target.value + "×"; };
$("gain").onchange = async (e) => {
  const r = await fetch(`/api/relay/${sid}/gain`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ factor: +e.target.value }),
  });
  const d = await r.json();
  stats($("stats-relay"), [
    ["homomorphic gain", `${d.gain}× in ${d.relay_ms} ms`],
    ["relay can decrypt", d.relay_can_decrypt ? "yes" : "no", d.relay_can_decrypt ? "bad" : "ok"],
  ]);
  setAudio($("play-cipher"), `/audio/${sid}/intercepted.wav`);
};

$("decrypt").onclick = async () => {
  const d = await (await fetch(`/api/decrypt/${sid}`, { method: "POST" })).json();
  draw($("wave-dec"), d.peaks, "#5eead4");
  setAudio($("play-dec"), `/audio/${sid}/decrypted.wav`);
  stats($("stats-dec"), [
    ["decrypt time", `${d.decrypt_ms} ms`],
    ["gain applied by relay", `${d.gain}×`],
    ["bit-exact", d.bit_exact ? "yes" : "no", d.bit_exact ? "ok" : "bad"],
  ]);
};

// ---- browser recording -> 16-bit WAV (no external libraries)
let rec = null;
$("rec").onclick = async () => {
  if (rec) { rec.stop(); return; }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const ctx = new AudioContext();
  const src = ctx.createMediaStreamSource(stream);
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks = [];
  proc.onaudioprocess = (e) => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  src.connect(proc); proc.connect(ctx.destination);
  $("rec").textContent = "■ Stop"; $("rec").classList.add("recording");
  rec = {
    stop() {
      proc.disconnect(); src.disconnect(); stream.getTracks().forEach((t) => t.stop());
      const wav = encodeWav(chunks, ctx.sampleRate); ctx.close();
      rec = null; $("rec").textContent = "● Record"; $("rec").classList.remove("recording");
      const fd = new FormData(); fd.append("audio", wav, "recording.wav"); encrypt(fd);
    },
  };
};

function encodeWav(chunks, rate) {
  const n = chunks.reduce((a, c) => a + c.length, 0);
  const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const w = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  w(36, "data"); v.setUint32(40, n * 2, true);
  let o = 44;
  for (const c of chunks) for (const s of c) { v.setInt16(o, Math.max(-1, Math.min(1, s)) * 0x7fff, true); o += 2; }
  return new Blob([buf], { type: "audio/wav" });
}
