"""CLAP inference without PyTorch: the model as two ONNX graphs (made by embed_export.py at image build time), run
with ONNX Runtime; the audio features (log-mel spectrogram) in numpy and the text tokens with `tokenizers`.

The features follow transformers' ClapFeatureExtractor for this model (laion/clap-htsat-unfused: truncation
"rand_trunc", padding "repeatpad", Slaney mel filters, power spectrogram in dB), for clips of at most 10 s, which
is all embed.py makes. Checked against it and against the PyTorch model: same vectors (cosine > 0.9999), so
fingerprints made before stay valid.
"""
import json, os

import numpy as np

SR, N_FFT, HOP, N_MELS, F_MIN, F_MAX = 48000, 1024, 480, 64, 50.0, 14000.0
MAX_SAMPLES = 10 * SR


def _hz_to_mel(f):
    f = np.asarray(f, dtype=np.float64)
    m = 3.0 * f / 200.0
    log = f >= 1000.0
    return np.where(log, 15.0 + np.log(np.maximum(f, 1e-10) / 1000.0) * (27.0 / np.log(6.4)), m)


def _mel_to_hz(m):
    m = np.asarray(m, dtype=np.float64)
    f = 200.0 * m / 3.0
    log = m >= 15.0
    return np.where(log, 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0)), f)


def mel_filters():
    """Slaney-scale, Slaney-normalised triangular filters: (N_FFT // 2 + 1, N_MELS)."""
    filter_freqs = _mel_to_hz(np.linspace(_hz_to_mel(F_MIN), _hz_to_mel(F_MAX), N_MELS + 2))
    fft_freqs = np.linspace(0, SR // 2, N_FFT // 2 + 1)
    diff = np.diff(filter_freqs)
    slopes = filter_freqs[None, :] - fft_freqs[:, None]
    down, up = -slopes[:, :-2] / diff[:-1], slopes[:, 2:] / diff[1:]
    fb = np.maximum(0.0, np.minimum(down, up))
    return fb * (2.0 / (filter_freqs[2:N_MELS + 2] - filter_freqs[:N_MELS]))[None, :]


_FB = mel_filters()
_WINDOW = np.hanning(N_FFT + 1)[:-1]                             # periodic Hann


def features(clip):
    """One mono float32 clip at 48 kHz (<= 10 s) -> log-mel features (1, 1001, 64), float32."""
    y = np.asarray(clip, dtype=np.float32)[:MAX_SAMPLES]
    if len(y) < MAX_SAMPLES:                                     # "repeatpad": repeat, then pad with zeros
        y = np.tile(y, MAX_SAMPLES // max(1, len(y)))
        y = np.pad(y, (0, MAX_SAMPLES - len(y)))
    y = np.pad(y, (N_FFT // 2, N_FFT // 2), mode="reflect").astype(np.float64)
    frames = np.lib.stride_tricks.sliding_window_view(y, N_FFT)[::HOP] * _WINDOW
    spec = np.fft.rfft(frames, axis=1).astype(np.complex64)      # transformers keeps the STFT in complex64
    power = np.abs(spec, dtype=np.float64) ** 2
    mel = np.maximum(1e-10, power @ _FB)
    db = 10.0 * np.log10(np.maximum(mel, 1e-10))
    return db.astype(np.float32)[None, :, :]


class Clap:
    """The two ONNX graphs + tokenizer from `path` (see embed_export.py)."""

    def __init__(self, path, threads=2):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        so = ort.SessionOptions()
        so.intra_op_num_threads, so.inter_op_num_threads = threads, 1
        self.info = json.load(open(os.path.join(path, "model.json")))
        self.audio = ort.InferenceSession(os.path.join(path, "audio.onnx"), so, providers=["CPUExecutionProvider"])
        self._text_path, self._so, self._text = os.path.join(path, "text.onnx"), so, None
        self.tok = Tokenizer.from_file(os.path.join(path, "processor", "tokenizer.json"))

    def audio_embed(self, clips):
        """[clip, ...] -> (n, 512) projected audio embeddings (not normalised)."""
        x = np.stack([features(c) for c in clips])                  # (n, 1, 1001, 64)
        feed = {"input_features": x, "is_longer": np.zeros((len(clips), 1), dtype=bool)}   # (unused without fusion:
        names = {i.name for i in self.audio.get_inputs()}                                  #  the export may drop it)
        return self.audio.run(None, {k: v for k, v in feed.items() if k in names})[0]

    def text_embed(self, q):
        """A text -> (512,) projected text embedding (not normalised). The text graph loads on first use."""
        import onnxruntime as ort
        if self._text is None:
            self._text = ort.InferenceSession(self._text_path, self._so, providers=["CPUExecutionProvider"])
        e = self.tok.encode(q)
        ids = np.array([e.ids[:512]], dtype=np.int64)
        return self._text.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0][0]
