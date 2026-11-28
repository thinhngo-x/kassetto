#!/usr/bin/env python3
"""Build step for the kassetto-embed image: CLAP (PyTorch, from Hugging Face) -> two ONNX graphs, so the running
service needs ONNX Runtime instead of PyTorch.

  python embed_export.py OUT_DIR

OUT_DIR/audio.onnx   input_features [n, 1, 1001, 64], is_longer [n, 1] -> audio embedding [n, 512] (projected)
OUT_DIR/text.onnx    input_ids [n, t], attention_mask [n, t]            -> text embedding [n, 512] (projected)
OUT_DIR/processor/   the feature extractor (mel spectrogram, numpy) and the tokenizer
OUT_DIR/model.json   which model and revision these came from
Same model, same weights (fp32): the vectors match PyTorch's, so existing fingerprints stay valid.
"""
import json, os, sys

import torch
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
    json.dump({"model": MODEL, "revision": REVISION}, open(os.path.join(out, "model.json"), "w"))
    print("exported", MODEL, REVISION[:8], "->", out)


if __name__ == "__main__":
    main(sys.argv[1])
