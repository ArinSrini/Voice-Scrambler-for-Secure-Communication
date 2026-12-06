"""BFV homomorphic encryption for PCM voice frames (TenSEAL / Microsoft SEAL).

Roles
-----
* Receiver  - owns the secret key. Generates the context and publishes a
              public copy (no secret key inside).
* Sender    - holds only the public context. Can encrypt, cannot decrypt.
* Relay     - holds only the public context. Can *compute on* ciphertexts
              (gain, mixing) without ever seeing the audio.

Parameters
----------
poly_modulus_degree = 8192 gives 8192 SIMD slots per ciphertext, so one
ciphertext carries one 8192-sample frame (512 ms at 16 kHz).
plain_modulus = 1032193 is prime and = 1 (mod 2*8192), which enables batching.
Signed 16-bit samples (|x| <= 32768) sit far inside the plaintext space
(|x| < t/2 = 516096), so a relay can apply integer gains up to 15x, or mix up
to 15 streams, before values would wrap around.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import tenseal as ts

POLY_MODULUS_DEGREE = 8192
PLAIN_MODULUS = 1032193
FRAME = POLY_MODULUS_DEGREE          # samples per ciphertext
HEADROOM = (PLAIN_MODULUS // 2) // 32768   # max safe integer gain / mix count


@dataclass
class EncryptedStream:
    """A voice clip as a list of serialized BFV ciphertexts."""
    frames: list[bytes]
    n_samples: int
    sample_rate: int

    @property
    def nbytes(self) -> int:
        return sum(len(f) for f in self.frames)


class ReceiverKeys:
    """Secret-key holder. The only party able to hear the audio."""

    def __init__(self) -> None:
        self._ctx = ts.context(ts.SCHEME_TYPE.BFV,
                               poly_modulus_degree=POLY_MODULUS_DEGREE,
                               plain_modulus=PLAIN_MODULUS)

    def public_context(self) -> bytes:
        """Serialized context *without* the secret key, safe to hand out."""
        return self._ctx.serialize(save_secret_key=False)

    def decrypt(self, stream: EncryptedStream) -> np.ndarray:
        out = np.empty(len(stream.frames) * FRAME, dtype=np.int64)
        for i, blob in enumerate(stream.frames):
            vec = ts.bfv_vector_from(self._ctx, blob)
            out[i * FRAME:(i + 1) * FRAME] = vec.decrypt()
        pcm = out[:stream.n_samples]
        return np.clip(pcm, -32768, 32767).astype(np.int16)


def load_public(public_ctx: bytes) -> ts.Context:
    ctx = ts.context_from(public_ctx)
    assert not ctx.has_secret_key(), "public context must not carry a secret key"
    return ctx


def encrypt(public_ctx: ts.Context, pcm: np.ndarray, sample_rate: int) -> EncryptedStream:
    """Sender side: split int16 PCM into frames and encrypt each one."""
    pcm = np.asarray(pcm, dtype=np.int16)
    n = len(pcm)
    pad = (-n) % FRAME
    padded = np.concatenate([pcm, np.zeros(pad, dtype=np.int16)]).astype(np.int64)
    frames = [ts.bfv_vector(public_ctx, padded[i:i + FRAME].tolist()).serialize()
              for i in range(0, len(padded), FRAME)]
    return EncryptedStream(frames, n, sample_rate)


def relay_gain(public_ctx: ts.Context, stream: EncryptedStream, factor: int) -> EncryptedStream:
    """Relay side: scale the volume of encrypted audio without decrypting it."""
    if not 1 <= factor <= HEADROOM:
        raise ValueError(f"gain must be an integer in [1, {HEADROOM}]")
    frames = [(ts.bfv_vector_from(public_ctx, f) * factor).serialize() for f in stream.frames]
    return EncryptedStream(frames, stream.n_samples, stream.sample_rate)


def relay_mix(public_ctx: ts.Context, a: EncryptedStream, b: EncryptedStream) -> EncryptedStream:
    """Relay side: mix two encrypted voices (conference call) without decrypting either."""
    if a.sample_rate != b.sample_rate:
        raise ValueError("streams must share a sample rate")
    n = max(len(a.frames), len(b.frames))
    frames = []
    for i in range(n):
        if i < len(a.frames) and i < len(b.frames):
            v = ts.bfv_vector_from(public_ctx, a.frames[i]) + ts.bfv_vector_from(public_ctx, b.frames[i])
            frames.append(v.serialize())
        else:
            frames.append((a.frames if i < len(a.frames) else b.frames)[i])
    return EncryptedStream(frames, max(a.n_samples, b.n_samples), a.sample_rate)
