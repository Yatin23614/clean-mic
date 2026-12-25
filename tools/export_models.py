"""Developer tool: turn the public kNN-VC checkpoints into the two small ONNX files the app uses.

Needs torch, onnx and onnxruntime, a clone of github.com/bshall/knn-vc, and its v0.1 release files.
Usage: python tools/export_models.py KNN_VC_CLONE CHECKPOINT_FOLDER OUTPUT_FOLDER
"""
import json
import sys
import tempfile
from pathlib import Path

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic

WINDOW = 20 * 320 + 80  # must match clean_mic.rebuild.WINDOW


def main(clone: Path, checkpoints: Path, out: Path) -> None:
    sys.path.insert(0, str(clone))
    from hifigan.models import Generator
    from hifigan.utils import AttrDict
    from wavlm.WavLM import WavLM, WavLMConfig

    out.mkdir(parents=True, exist_ok=True)
    torch.set_grad_enabled(False)
    saved = torch.load(checkpoints / "WavLM-Large.pt", map_location="cpu", weights_only=False)
    wavlm = WavLM(WavLMConfig(saved["cfg"]))
    wavlm.load_state_dict(saved["model"])
    wavlm.eval()
    wavlm.encoder.layers = wavlm.encoder.layers[:6]  # kNN-VC only uses layer 6

    class Encoder(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.wavlm = wavlm

        def forward(self, wav):
            return self.wavlm.extract_features(wav, output_layer=6, ret_layer_results=False)[0]

    config = AttrDict(json.loads((clone / "hifigan/config_v1_wavlm.json").read_text()))
    vocoder = Generator(config)
    state = torch.load(checkpoints / "prematch_g_02500000.pt", map_location="cpu", weights_only=False)
    vocoder.load_state_dict(state["generator"])
    vocoder.eval()
    vocoder.remove_weight_norm()

    with tempfile.TemporaryDirectory() as tmp:
        full = Path(tmp) / "wavlm6.onnx"
        torch.onnx.export(Encoder().eval(), (torch.randn(1, WINDOW) * 0.05,), full, input_names=["wav"],
                          output_names=["feat"], opset_version=17, dynamo=False)
        quantize_dynamic(full, out / "encoder.int8.onnx", weight_type=QuantType.QInt8,
                         op_types_to_quantize=["MatMul", "Gemm"])
    torch.onnx.export(vocoder, (torch.randn(1, 28, 1024),), out / "vocoder.onnx", input_names=["feat"],
                      output_names=["wav"], dynamic_axes={"feat": {1: "t"}, "wav": {2: "n"}},
                      opset_version=17, dynamo=False)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:4]))
