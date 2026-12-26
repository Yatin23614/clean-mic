"""Removes everything except one learned voice (VoxLock), as sound streams in."""
import numpy as np
import sherpa_onnx

from . import models
from .sound import RATE

LAG = 384  # samples the output runs behind the input


class Isolator:
    def __init__(self, sample_wav: str):
        voxlock = sherpa_onnx.OfflineSpeechDenoiserVoxLockModelConfig(
            enroll_model=models.path("enroll.onnx"), chunk_model=models.path("chunk_int8.onnx"),
            voice_sample=str(sample_wav))
        model = sherpa_onnx.OfflineSpeechDenoiserModelConfig(voxlock=voxlock, num_threads=2)
        self._stream = sherpa_onnx.OnlineSpeechDenoiser(sherpa_onnx.OnlineSpeechDenoiserConfig(model=model))

    def reset(self) -> None:
        self._stream.reset()

    def push(self, x: np.ndarray) -> np.ndarray:
        """Returns the samples that are ready. In total, always LAG fewer than were pushed."""
        return np.array(self._stream.run(x, RATE).samples, np.float32)
