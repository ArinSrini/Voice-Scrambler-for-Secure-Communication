"""Audio I/O and the signal encodings explored in notebooks/ (PCM, delta modulation, bitstreams)."""
from __future__ import annotations

import io
from math import gcd

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

TARGET_RATE = 16_000   # wideband speech


def load_pcm(source, target_rate: int = TARGET_RATE) -> tuple[np.ndarray, int]:
    """Read any WAV/FLAC/OGG file or bytes, downmix to mono, resample, quantise to int16 PCM."""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    x, sr = sf.read(source, dtype="float64", always_2d=True)
    x = x.mean(axis=1)
    if sr != target_rate:
        g = gcd(sr, target_rate)
        x = resample_poly(x, target_rate // g, sr // g)
    return pcm_quantise(x), target_rate


def pcm_quantise(x: np.ndarray) -> np.ndarray:
    """Pulse-code modulation: float signal in [-1, 1] -> 16-bit integers."""
    return np.round(np.clip(x, -1.0, 1.0) * 32767).astype(np.int16)


def to_wav_bytes(pcm: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, np.asarray(pcm, dtype=np.int16), rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def delta_modulate(pcm: np.ndarray, step: int = 256) -> np.ndarray:
    """1-bit delta modulation: each sample becomes +1/-1 relative to a running prediction."""
    bits = np.empty(len(pcm), dtype=np.int8)
    pred = 0
    for i, s in enumerate(pcm.astype(np.int32).tolist()):
        b = 1 if s >= pred else -1
        bits[i] = b
        pred = max(-32768, min(32767, pred + b * step))
    return bits


def delta_demodulate(bits: np.ndarray, step: int = 256) -> np.ndarray:
    out = np.empty(len(bits), dtype=np.int16)
    pred = 0
    for i, b in enumerate(bits.tolist()):
        pred = max(-32768, min(32767, pred + b * step))
        out[i] = pred
    return out


def to_bitstream(pcm: np.ndarray) -> str:
    """Audio -> binary string (the 'audio-to-math' step from notebook 01)."""
    return "".join(f"{b:08b}" for b in np.asarray(pcm, dtype="<i2").tobytes())


def from_bitstream(bits: str) -> np.ndarray:
    raw = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
    return np.frombuffer(raw, dtype="<i2").copy()


def eavesdropper_view(frames: list[bytes], n_samples: int) -> np.ndarray:
    """What a wiretap on the channel 'hears': ciphertext bytes played back as PCM."""
    raw = b"".join(frames)
    usable = len(raw) - len(raw) % 2
    noise = np.frombuffer(raw[:usable], dtype="<i2")
    return noise[:n_samples].copy()


def peaks(pcm: np.ndarray, buckets: int = 240) -> list[float]:
    """Downsampled |amplitude| envelope for drawing waveforms in the UI."""
    x = np.abs(np.asarray(pcm, dtype=np.float32)) / 32768.0
    if len(x) == 0:
        return [0.0] * buckets
    edges = np.linspace(0, len(x), buckets + 1).astype(int)
    return [float(x[a:b].max()) if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])]
