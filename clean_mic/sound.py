"""Small measurements on 16 kHz mono float32 sound."""
import numpy as np

RATE = 16000
FRAME = 320  # 20 ms


def frame_db(x: np.ndarray) -> np.ndarray:
    """Loudness of each 20 ms frame, in dB below full scale."""
    n = len(x) // FRAME
    if n == 0:
        return np.full(1, -120.0)
    power = (x[: n * FRAME].reshape(n, FRAME).astype(np.float64) ** 2).mean(1)
    return 10 * np.log10(power + 1e-12)


def _speaking(db: np.ndarray) -> np.ndarray:
    return db > max(np.percentile(db, 95) - 25, -90)


def level_db(x: np.ndarray) -> float:
    """Loudness of the parts where something is happening, ignoring pauses."""
    db = frame_db(x)
    loud = db[_speaking(db)]
    return float(10 * np.log10((10 ** (loud / 10)).mean())) if len(loud) else -120.0


def voiced_fraction(x: np.ndarray) -> float:
    """Share of the non-silent frames with vocal tone: roughly half in speech, almost none in a whisper."""
    size = 2 * FRAME
    if len(x) < size:
        return 0.0
    frames = np.lib.stride_tricks.sliding_window_view(x, size)[::FRAME].astype(np.float64)
    db = 10 * np.log10((frames**2).mean(1) + 1e-12)
    frames = frames[_speaking(db)]
    if not len(frames):
        return 0.0
    frames = frames - frames.mean(1, keepdims=True)
    spectrum = np.fft.rfft(frames, 2 * size)
    corr = np.fft.irfft(np.abs(spectrum) ** 2)
    pitch = corr[:, RATE // 400 : RATE // 70].max(1)
    return float((pitch > 0.5 * corr[:, 0] + 1e-9).mean())


def simulate_whisper(x: np.ndarray, seed: int = 0) -> np.ndarray:
    """Replace vocal tone with breath noise, keeping the mouth shape. Same length and timing as `x`."""
    size, hop, order, nfft = 400, 100, 18, 1024
    if len(x) < size:
        return np.zeros_like(x)
    window = np.hanning(size + 1)[:size]
    frames = np.lib.stride_tricks.sliding_window_view(x, size)[::hop] * window
    corr = np.fft.irfft(np.abs(np.fft.rfft(frames, nfft)) ** 2)[:, : order + 1]
    corr[:, 0] = corr[:, 0] * 1.0001 + 1e-9
    lags = np.abs(np.subtract.outer(np.arange(order), np.arange(order)))
    weights = np.linalg.solve(corr[:, lags], corr[:, 1:, None])[..., 0]
    inverse = np.concatenate([np.ones((len(frames), 1)), -weights], 1)
    gain = np.sqrt(np.maximum((inverse * corr).sum(1), 1e-12) / (window**2).sum())
    freq = np.fft.rfftfreq(nfft, 1 / RATE)
    tilt = freq / np.sqrt(freq**2 + 500.0**2)  # whispers have little low end
    breath = np.random.default_rng(seed).standard_normal((len(frames), size)) * window
    shaped = np.fft.rfft(breath, nfft) * (gain[:, None] / np.abs(np.fft.rfft(inverse, nfft))) * tilt
    pieces = np.fft.irfft(shaped)
    out = np.zeros(len(x) + nfft)
    for i, piece in enumerate(pieces):
        out[i * hop : i * hop + nfft] += piece * 0.5
    return out[: len(x)].astype(np.float32)


def gain(db: float) -> float:
    return float(10 ** (db / 20))
