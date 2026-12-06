"""Three-party demo: Sender -> untrusted Relay -> Receiver.

All three roles run in one process for the demo, but each gets only what it
would have in a real deployment: Sender and Relay are given the *public*
context bytes; only the Receiver object holds the secret key.
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path

import numpy as np
from flask import Flask, Response, abort, jsonify, render_template, request

from voice_scrambler import audio, he

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "samples" / "sample_16k.wav"
MAX_SECONDS = 20

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

receiver = he.ReceiverKeys()                          # secret key never leaves this object
PUBLIC = receiver.public_context()
sender_ctx = he.load_public(PUBLIC)                   # sender: encrypt only
relay_ctx = he.load_public(PUBLIC)                    # relay: compute only

SESSIONS: dict[str, dict] = {}                        # in-memory, demo only


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


@app.get("/")
def index():
    return render_template("index.html", frame=he.FRAME, headroom=he.HEADROOM)


@app.post("/api/encrypt")
def api_encrypt():
    if "audio" in request.files:
        pcm, rate = audio.load_pcm(request.files["audio"].read())
    else:
        pcm, rate = audio.load_pcm(str(SAMPLE))
    pcm = pcm[: rate * MAX_SECONDS]

    t0 = time.perf_counter()
    stream = he.encrypt(sender_ctx, pcm, rate)
    enc_ms = _ms(t0)

    sid = uuid.uuid4().hex[:12]
    SESSIONS[sid] = {"original": pcm, "stream": stream, "relayed": stream, "gain": 1}
    seconds = len(pcm) / rate
    return jsonify(
        id=sid,
        seconds=round(seconds, 2),
        frames=len(stream.frames),
        cipher_kb=round(stream.nbytes / 1024),
        plain_kb=round(len(pcm) * 2 / 1024),
        encrypt_ms=enc_ms,
        realtime_factor=round(seconds * 1000 / max(enc_ms, 1e-3), 1),
        hex=stream.frames[0][64:64 + 96].hex(" "),
        peaks_plain=audio.peaks(pcm),
        peaks_cipher=audio.peaks(audio.eavesdropper_view(stream.frames, len(pcm))),
    )


@app.post("/api/relay/<sid>/gain")
def api_gain(sid):
    s = SESSIONS.get(sid) or abort(404)
    factor = int(request.json.get("factor", 1))
    t0 = time.perf_counter()
    s["relayed"] = he.relay_gain(relay_ctx, s["stream"], factor) if factor > 1 else s["stream"]
    s["gain"] = factor
    try:                                               # prove the relay is blind
        import tenseal as ts
        ts.bfv_vector_from(relay_ctx, s["relayed"].frames[0]).decrypt()
        blind = False
    except ValueError:
        blind = True
    return jsonify(gain=factor, relay_ms=_ms(t0), relay_can_decrypt=not blind)


@app.post("/api/decrypt/<sid>")
def api_decrypt(sid):
    s = SESSIONS.get(sid) or abort(404)
    t0 = time.perf_counter()
    pcm = receiver.decrypt(s["relayed"])
    dec_ms = _ms(t0)
    expected = np.clip(s["original"].astype(np.int64) * s["gain"], -32768, 32767).astype(np.int16)
    s["decrypted"] = pcm
    return jsonify(decrypt_ms=dec_ms, bit_exact=bool(np.array_equal(pcm, expected)),
                   gain=s["gain"], peaks=audio.peaks(pcm))


@app.get("/audio/<sid>/<kind>.wav")
def audio_file(sid, kind):
    s = SESSIONS.get(sid) or abort(404)
    if kind == "original":
        pcm = s["original"]
    elif kind == "intercepted":
        pcm = audio.eavesdropper_view(s["relayed"].frames, s["relayed"].n_samples) // 4   # tamed volume
    elif kind == "decrypted" and "decrypted" in s:
        pcm = s["decrypted"]
    else:
        abort(404)
    return Response(audio.to_wav_bytes(pcm, s["stream"].sample_rate), mimetype="audio/wav")


def main():
    app.run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    main()
