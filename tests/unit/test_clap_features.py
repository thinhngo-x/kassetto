"""The CLAP audio features without PyTorch (app/clap_onnx.py). They were checked equal to transformers'
ClapFeatureExtractor (max difference 0.0) and the ONNX vectors to PyTorch's (cosine 1.0) when they were written;
these tests keep the shape and the rules for short clips from drifting."""
import numpy as np

import clap_onnx as co


def test_shape_and_range():
    rng = np.random.default_rng(0)
    x = co.features(rng.normal(0, 0.1, co.MAX_SAMPLES).astype(np.float32))
    assert x.shape == (1, 1001, 64) and x.dtype == np.float32
    assert x.min() >= -100.0 and np.isfinite(x).all()


def test_short_clips_are_repeated_then_padded():
    rng = np.random.default_rng(1)
    y = rng.normal(0, 0.1, 200_000).astype(np.float32)          # 4.2 s: repeated twice, then zeros
    full = np.pad(np.tile(y, 2), (0, co.MAX_SAMPLES - 400_000))
    assert np.array_equal(co.features(y), co.features(full))


def test_long_clips_are_cut_to_10_s():
    y = np.random.default_rng(2).normal(0, 0.1, co.MAX_SAMPLES + 5000).astype(np.float32)
    assert np.array_equal(co.features(y), co.features(y[:co.MAX_SAMPLES]))


def test_filters_cover_the_band():
    fb = co.mel_filters()
    assert fb.shape == (513, 64) and (fb.max(axis=0) > 0).all()
    hz = np.linspace(0, co.SR // 2, 513)
    assert fb[hz < co.F_MIN].sum() == 0 and fb[hz > co.F_MAX].sum() == 0
