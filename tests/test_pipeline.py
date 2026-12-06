import numpy as np
import pytest
import tenseal as ts

from voice_scrambler import audio, he

RATE = 16_000


@pytest.fixture(scope="module")
def keys():
    return he.ReceiverKeys()


@pytest.fixture(scope="module")
def pub(keys):
    return he.load_public(keys.public_context())


@pytest.fixture(scope="module")
def voice():
    pcm, _ = audio.load_pcm("samples/sample_16k.wav")
    return pcm


def test_public_context_has_no_secret_key(pub):
    assert not pub.has_secret_key()


def test_roundtrip_is_bit_exact(keys, pub, voice):
    stream = he.encrypt(pub, voice, RATE)
    assert len(stream.frames) == -(-len(voice) // he.FRAME)
    assert np.array_equal(keys.decrypt(stream), voice)


def test_extreme_values_survive(keys, pub):
    x = np.array([-32768, -1, 0, 1, 32767] * 1000, dtype=np.int16)
    assert np.array_equal(keys.decrypt(he.encrypt(pub, x, RATE)), x)


def test_relay_cannot_decrypt(pub, voice):
    stream = he.encrypt(pub, voice[:4000], RATE)
    with pytest.raises(ValueError):
        ts.bfv_vector_from(pub, stream.frames[0]).decrypt()


def test_homomorphic_gain(keys, pub):
    x = (np.sin(np.linspace(0, 200, 9000)) * 3000).astype(np.int16)
    out = keys.decrypt(he.relay_gain(pub, he.encrypt(pub, x, RATE), 7))
    assert np.array_equal(out, x.astype(np.int64) * 7)


def test_homomorphic_mix(keys, pub):
    rng = np.random.default_rng(0)
    a = rng.integers(-8000, 8000, 10000, dtype=np.int16)
    b = rng.integers(-8000, 8000, 5000, dtype=np.int16)
    mixed = keys.decrypt(he.relay_mix(pub, he.encrypt(pub, a, RATE), he.encrypt(pub, b, RATE)))
    expect = a.astype(np.int64)
    expect[:5000] += b
    assert np.array_equal(mixed, expect)


def test_gain_outside_headroom_rejected(pub, voice):
    with pytest.raises(ValueError):
        he.relay_gain(pub, he.encrypt(pub, voice[:100], RATE), he.HEADROOM + 1)


def test_ciphertext_reveals_nothing_obvious(pub, voice):
    s = he.encrypt(pub, voice, RATE)
    noise = audio.eavesdropper_view(s.frames, len(voice)).astype(np.float64)
    corr = np.corrcoef(noise, voice.astype(np.float64))[0, 1]
    assert abs(corr) < 0.05


def test_bitstream_and_delta_modulation_roundtrip(voice):
    clip = voice[:2000]
    assert np.array_equal(audio.from_bitstream(audio.to_bitstream(clip)), clip)
    dm = audio.delta_demodulate(audio.delta_modulate(clip))
    assert dm.shape == clip.shape
