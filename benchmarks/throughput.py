"""Measure encryption / relay / decryption speed against real time on this machine."""
import platform
import time

import numpy as np

from voice_scrambler import audio, he


def main(seconds: float = 10.0, runs: int = 5):
    keys = he.ReceiverKeys()
    pub = he.load_public(keys.public_context())
    pcm, rate = audio.load_pcm("samples/sample_16k.wav")
    pcm = np.resize(pcm, int(seconds * rate))
    enc, gain, dec = [], [], []
    for _ in range(runs):
        t = time.perf_counter(); s = he.encrypt(pub, pcm, rate); enc.append(time.perf_counter() - t)
        t = time.perf_counter(); g = he.relay_gain(pub, s, 2); gain.append(time.perf_counter() - t)
        t = time.perf_counter(); keys.decrypt(g); dec.append(time.perf_counter() - t)
    med = lambda xs: float(np.median(xs))
    print(f"{platform.processor() or platform.machine()} · {seconds:.0f} s of 16 kHz speech · median of {runs}")
    print(f"{'stage':<10}{'time':>10}{'x real time':>14}")
    for name, xs in [("encrypt", enc), ("relay gain", gain), ("decrypt", dec)]:
        print(f"{name:<10}{med(xs)*1000:>8.0f}ms{seconds/med(xs):>13.0f}x")
    print(f"ciphertext: {s.nbytes/1024/seconds:.0f} KB/s vs {rate*2/1024:.0f} KB/s plaintext "
          f"({s.nbytes/(len(pcm)*2):.1f}x expansion)")


if __name__ == "__main__":
    main()
