#!/usr/bin/env python3
"""Build step for the kassetto-embed image: CLAP (PyTorch, from Hugging Face) -> two ONNX graphs, so the running
service needs ONNX Runtime instead of PyTorch.

  python embed_export.py OUT_DIR

OUT_DIR/audio.onnx   input_features [n, 1, 1001, 64], is_longer [n, 1] -> audio embedding [n, 512] (projected)
OUT_DIR/text.onnx    input_ids [n, t], attention_mask [n, t]            -> text embedding [n, 512] (projected)
OUT_DIR/processor/   the feature extractor (mel spectrogram, numpy) and the tokenizer
OUT_DIR/model.json   which model and revision these came from, and how the weights are stored

Then smaller (measured 2026-11-28 against the fp32 graphs, 154 fingerprints, 15 search texts):
- audio: weights stored as fp16, turned back into fp32 when the model loads (111 -> 56 MB). Fingerprints match the
  fp32 ones (cosine 1.000000), so fingerprints made before stay valid.
- text (vibe search only; its vectors are never stored): the matrix weights in 8 bits with a scale per 32 values
  (ONNX Runtime MatMulNBits, 8-bit arithmetic), the embedding tables as fp16 (478 -> 163 MB, memory 748 -> 460 MB,
  16 ms a query instead of 19). Vectors at cosine >= 0.997, vibe search's top 10 the same 97 % of the time.
  Not 4 bits (cosine 0.82-0.93) and not the plain 8-bit quantizer (0.96-0.98).
"""
import json, os, sys

import numpy as np
import onnx
import torch
from onnx import TensorProto, helper, numpy_helper
from transformers import ClapModel, ClapProcessor

MODEL = os.environ.get("CLAP_MODEL", "laion/clap-htsat-unfused")
REVISION = os.environ.get("CLAP_REVISION", "8fa0f1c6d0433df6e97c127f64b2a1d6c0dcda8a")


class Audio(torch.nn.Module):
    def __init__(self, m):
        super().__init__(); self.m = m

    def forward(self, input_features, is_longer):
        return self.m.audio_projection(self.m.audio_model(input_features=input_features, is_longer=is_longer).pooler_output)


class Text(torch.nn.Module):
    def __init__(self, m):
        super().__init__(); self.m = m

    def forward(self, input_ids, attention_mask):
        return self.m.text_projection(self.m.text_model(input_ids=input_ids, attention_mask=attention_mask).pooler_output)


def fp16_storage(m, min_size=4096):
    """Large fp32 weights stored as fp16, each followed by a Cast back to fp32 (ONNX Runtime folds it at load)."""
    g = m.graph
    inits, casts = [], []
    for t in g.initializer:
        a = numpy_helper.to_array(t)
        if a.dtype == np.float32 and a.size >= min_size:
            h = numpy_helper.from_array(a.astype(np.float16), t.name + "__f16")
            inits.append(h)
            casts.append(helper.make_node("Cast", [h.name], [t.name], to=TensorProto.FLOAT))
        else:
            inits.append(t)
    del g.initializer[:]; g.initializer.extend(inits)
    nodes = casts + list(g.node)
    del g.node[:]; g.node.extend(nodes)
    return m


def int8_weights(m):
    """MatMul weights -> 8 bits, symmetric, a scale per block of 32 (MatMulNBits, 8-bit arithmetic)."""
    from onnxruntime.quantization.matmul_nbits_quantizer import DefaultWeightOnlyQuantConfig, MatMulNBitsQuantizer
    cfg = DefaultWeightOnlyQuantConfig(block_size=32, is_symmetric=True, bits=8, op_types_to_quantize=("MatMul",),
                                       accuracy_level=4)
    q = MatMulNBitsQuantizer(m, algo_config=cfg)
    q.process()
    return q.model.model


def main(out):
    os.makedirs(out, exist_ok=True)
    proc = ClapProcessor.from_pretrained(MODEL, revision=REVISION)
    model = ClapModel.from_pretrained(MODEL, revision=REVISION).eval()
    proc.save_pretrained(os.path.join(out, "processor"))
    import numpy as np
    a = proc(audio=[np.zeros(480000, dtype=np.float32)] * 2, sampling_rate=48000, return_tensors="pt")
    t = proc(text=["a quiet piano", "loud drums"], return_tensors="pt", padding=True)
    with torch.inference_mode():
        torch.onnx.export(Audio(model), (a["input_features"], a["is_longer"]), os.path.join(out, "audio.onnx"),
                          input_names=["input_features", "is_longer"], output_names=["embedding"],
                          dynamic_axes={"input_features": {0: "n"}, "is_longer": {0: "n"}, "embedding": {0: "n"}},
                          opset_version=17, dynamo=False)
        torch.onnx.export(Text(model), (t["input_ids"], t["attention_mask"]), os.path.join(out, "text.onnx"),
                          input_names=["input_ids", "attention_mask"], output_names=["embedding"],
                          dynamic_axes={"input_ids": {0: "n", 1: "t"}, "attention_mask": {0: "n", 1: "t"},
                                        "embedding": {0: "n"}},
                          opset_version=17, dynamo=False)
    a, t = os.path.join(out, "audio.onnx"), os.path.join(out, "text.onnx")
    onnx.save(fp16_storage(onnx.load(a)), a)
    onnx.save(fp16_storage(int8_weights(onnx.load(t))), t)
    json.dump({"model": MODEL, "revision": REVISION, "audio": "fp16 storage", "text": "8-bit weights (MatMulNBits)"},
              open(os.path.join(out, "model.json"), "w"))
    print("exported", MODEL, REVISION[:8], "->", out)


if __name__ == "__main__":
    main(sys.argv[1])
