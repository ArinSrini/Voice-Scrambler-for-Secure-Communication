# Voice Scrambler

**End-to-end encrypted voice where the server in the middle can still process the call, without ever being able to hear it.**

Voice is quantised to 16-bit PCM and packed 8,192 samples at a time into BFV ciphertexts (TenSEAL on Microsoft SEAL). An untrusted relay holds only the public context, but because BFV is homomorphic it can still apply gain or mix two speakers' streams *on the ciphertexts*. Only the receiver's secret key turns the result back into sound, and the recovered samples are bit-exact.

![Sender, untrusted relay and receiver panels of the web demo](docs/demo.png)

## Why Homomorphic Encryption for Voice

Ordinary end-to-end encryption forces a choice. The relay either sees plaintext and can mix, normalise or route the audio, or it sees opaque bytes and can only forward them. Conference bridges, call centres and voice-AI gateways all sit in that middle position. This project explores the third option: the relay *computes* on audio it cannot read.

```mermaid
flowchart LR
    A["Sender<br/>public context"] -- "BFV ciphertexts" --> R["Untrusted relay<br/>public context<br/><i>gain · mix</i>"]
    R -- "BFV ciphertexts" --> B["Receiver<br/>secret key"]
    K(("key generation")) -. "public context" .-> A
    K -. "public context" .-> R
    K -- "secret key" --> B
```

## How It Works

| Step | What happens | Where |
|---|---|---|
| Capture | Browser mic, upload, or the sample clip. Downmixed to mono, resampled to 16 kHz | `audio.load_pcm` |
| Quantise | Pulse-code modulation to signed 16-bit integers | `audio.pcm_quantise` |
| Encrypt | 8,192-sample frames → one BFV ciphertext each (SIMD batching) | `he.encrypt` |
| Relay | Homomorphic plaintext-scalar multiply (gain) or ciphertext addition (mixing) | `he.relay_gain`, `he.relay_mix` |
| Decrypt | Secret-key holder recovers exact integers, clips, writes WAV | `he.ReceiverKeys.decrypt` |

**Parameters.** `poly_modulus_degree = 8192`, `plain_modulus = 1,032,193`. The plaintext modulus is prime and ≡ 1 (mod 2·8192), so batching works. 16-bit samples need |x| ≤ 32,768, and the plaintext space holds |x| < 516,096. That leaves **15× headroom**, so the relay can amplify up to 15× or sum up to 15 voices before values would wrap. The code checks this bound instead of failing silently.

**Exactness.** BFV is an exact-integer scheme, unlike CKKS, so there is no approximation noise in the recovered audio. The test suite checks that decrypted PCM equals the input sample for sample, including the extreme values −32,768 and 32,767.

## Results

Measured with `python -m benchmarks.throughput`: 10 s of 16 kHz speech, median of 5 runs, a single x86-64 cloud vCPU.

| Stage | Time for 10 s of audio | Speed |
|---|---:|---:|
| Encrypt (sender) | 117 ms | **85× real time** |
| Homomorphic gain (relay) | 45 ms | 224× real time |
| Decrypt (receiver) | 50 ms | 200× real time |

The cost is bandwidth. Each 8,192-sample frame becomes a ~432 KB ciphertext, so the stream grows from 31 KB/s to about 845 KB/s (≈27× expansion).

## Run It

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m voice_scrambler.web.app        # http://127.0.0.1:5000
pytest -q                                # 9 tests: round-trip, blind relay, gain, mixing, bounds
python -m benchmarks.throughput
```

In the demo, press **Use sample clip** (or record your own voice), move the relay's **homomorphic gain** slider, then **Decrypt**. The relay panel plays what a wiretap on the channel would hear: the ciphertext bytes rendered as audio, which is white noise. The tests also check that this noise has no measurable correlation with the voice.

## Repository Layout

```
voice_scrambler/
  he.py          BFV context, key roles, encrypt / decrypt, relay gain and mix
  audio.py       PCM I/O, resampling, delta modulation, bitstream encoding
  web/           Flask app + dependency-free front end (Web Audio recording, canvas waveforms)
notebooks/
  01_audio_to_binary_and_back.ipynb   audio ↔ bitstream ↔ audio, PCM vs delta modulation
  02_waveform_modelling.ipynb         spectrograms, zero-crossings, feature exploration
tests/           pytest suite
benchmarks/      throughput measurement
samples/         5 s speech clip (16 kHz, mono)
```

## Limitations and Next Steps

- **Trust boundaries are simulated.** The web demo runs sender, relay and receiver in one process for convenience. Each role is still given only its own key material: the sender and relay load a context serialized *without* the secret key. A real deployment would put each role on its own machine.
- **Confidentiality, not authenticity.** BFV hides the audio but does not stop a malicious relay from tampering with or replacing ciphertexts. Signing frames or adding verifiable computation is the next step.
- **Bandwidth.** The ≈27× expansion makes this practical for short messages and server-side processing, not yet for live calls over mobile links. Next to explore: smaller rings with fewer samples per frame, compressing ciphertexts with seeded symmetric encryption, and homomorphic operations on compressed codec coefficients instead of raw PCM.
- **Richer encrypted processing.** Mixing and gain are linear. Encrypted noise gating or voice-activity detection would need polynomial approximations (CKKS) or scheme switching.

## History

The project started in April 2024 at VIT Chennai as an exploration of how speech can be encoded, scrambled and reconstructed: PCM and delta modulation, and audio-to-bitstream round-trips (see `notebooks/`). In December 2026 it was rebuilt around a working BFV pipeline, with a blind relay, tests and benchmarks.

## Author

**Arindham Srinivasan** · [LinkedIn](https://www.linkedin.com/in/arindhamsrinivasan/) · [GitHub](https://github.com/ArinSrini)

Built on [TenSEAL](https://github.com/OpenMined/TenSEAL) (OpenMined) and [Microsoft SEAL](https://github.com/microsoft/SEAL).
