"""Pretrained models for the "pro" engine, loaded lazily and downloaded on first use.

  * Beat This (CPJKU, MIT code + weights)        beats and downbeats ("where's the 1")
  * BTC (Park et al. 2019, MIT code; weights are
    shared for research / non-commercial use)    chord probabilities over 170 chord types
  * HTDemucs (Meta / A. Defossez, MIT code)      separates the bass so slash chords are cleaner

Weights live in NUMBERCHART_MODELS (the Mac app points this at
~/Library/Application Support/Number Chart/models). Everything degrades gracefully: if torch or
a model is missing, analysis falls back to the classic engine.
"""
from __future__ import annotations

import os
import threading
import urllib.request
from pathlib import Path

MODELS_DIR = Path(os.environ.get("NUMBERCHART_MODELS", Path.home() / ".numberchart" / "models"))
MODELS_DIR.mkdir(parents=True, exist_ok=True)
# Make the libraries cache their downloads next to ours, not somewhere in ~/.cache
os.environ.setdefault("TORCH_HOME", str(MODELS_DIR / "torch"))
os.environ.setdefault("HF_HOME", str(MODELS_DIR / "hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

BTC_URL = "https://raw.githubusercontent.com/jayg996/BTC-ISMIR19/master/test/btc_model_large_voca.pt"
BTC_PATH = MODELS_DIR / "btc_model_large_voca.pt"
BEAT_THIS_CKPT = "final0"
DEMUCS_MODEL = "htdemucs"

BTC_QUALITIES = ['min', 'maj', 'dim', 'aug', 'min6', 'maj6', 'min7', 'minmaj7', 'maj7', '7',
                 'dim7', 'hdim7', 'sus2', 'sus4']
# BTC quality -> this app's quality names (numberchart.theory.QUALITIES)
BTC_TO_APP = {'min': 'min', 'maj': 'maj', 'dim': 'dim', 'aug': 'aug', 'min6': 'm6', 'maj6': '6',
              'min7': 'm7', 'minmaj7': 'min', 'maj7': 'maj7', '7': '7', 'dim7': 'dim7',
              'hdim7': 'm7b5', 'sus2': 'sus2', 'sus4': 'sus4'}
N_BTC = 170  # 12 roots x 14 qualities + X (unknown) + N (no chord)

_lock = threading.Lock()
_cache: dict = {}


def torch_available() -> bool:
    try:
        import torch  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _download(url: str, dest: Path, log=print):
    log(f"Downloading {dest.name}…")
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def _best_device() -> str:
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


# ---------------- BTC chords ----------------
BTC_CONFIG = dict(feature_size=144, timestep=108, num_chords=N_BTC, input_dropout=0.2, layer_dropout=0.2,
                  attention_dropout=0.2, relu_dropout=0.2, num_layers=8, num_heads=4, hidden_size=128,
                  total_key_depth=128, total_value_depth=128, filter_size=128, loss='ce', probs_out=False)
BTC_SR, BTC_HOP, BTC_BINS, BTC_BPO, BTC_INST = 22050, 2048, 144, 24, 10.0


def btc(log=print):
    with _lock:
        if "btc" not in _cache:
            import torch
            from .vendor.btc.btc_model import BTC_model
            if not BTC_PATH.exists():
                _download(BTC_URL, BTC_PATH, log)
            ckpt = torch.load(BTC_PATH, map_location="cpu", weights_only=False)
            model = BTC_model(config=BTC_CONFIG)
            model.load_state_dict(ckpt["model"])
            model.eval()
            _cache["btc"] = (model, float(ckpt["mean"]), float(ckpt["std"]))
        return _cache["btc"]


def btc_probs(y, log=print):
    """Frame-wise chord probabilities (frames x 170) and the frame duration in seconds.
    y: mono float audio at 22050 Hz."""
    import numpy as np
    import librosa
    import torch
    model, mean, std = btc(log)
    seg = int(BTC_SR * BTC_INST)
    parts = [librosa.cqt(y[i:i + seg], sr=BTC_SR, n_bins=BTC_BINS, bins_per_octave=BTC_BPO, hop_length=BTC_HOP)
             for i in range(0, len(y), seg)]
    feat = np.log(np.abs(np.concatenate(parts, axis=1)) + 1e-6).T
    feat = (feat - mean) / std
    n = feat.shape[0]
    T = BTC_CONFIG["timestep"]
    pad = (-n) % T
    feat = np.pad(feat, ((0, pad), (0, 0)))
    x = torch.tensor(feat, dtype=torch.float32).unsqueeze(0)
    out = []
    with torch.no_grad():
        for t in range(feat.shape[0] // T):
            h, _ = model.self_attn_layers(x[:, t * T:(t + 1) * T, :])
            logits = model.output_layer.output_projection(h)
            out.append(torch.softmax(logits, -1).squeeze(0).numpy())
    probs = np.concatenate(out)[:n]
    frame_sec = BTC_INST / T  # BTC's own frame-time convention
    return probs.astype("float32"), frame_sec


# ---------------- Beat This ----------------
def beat_tracker(log=print):
    with _lock:
        if "beats" not in _cache:
            from beat_this.inference import Audio2Beats
            log("Loading beat tracker…")
            _cache["beats"] = Audio2Beats(checkpoint_path=BEAT_THIS_CKPT, device="cpu", dbn=False)
        return _cache["beats"]


def beats_and_downbeats(y, sr, log=print):
    import numpy as np
    b, d = beat_tracker(log)(y, sr)
    return np.asarray(b, dtype=float), np.asarray(d, dtype=float)


# ---------------- Demucs ----------------
def separator(log=print):
    with _lock:
        if "demucs" not in _cache:
            from demucs.api import Separator
            log("Loading stem separator…")
            dev = _best_device()
            try:
                _cache["demucs"] = Separator(model=DEMUCS_MODEL, device=dev, progress=False)
            except Exception:  # noqa: BLE001
                _cache["demucs"] = Separator(model=DEMUCS_MODEL, device="cpu", progress=False)
        return _cache["demucs"]


def separate(path: str, log=print) -> dict:
    """{'bass': mono np.array @22050, 'drums': ..., 'other': ..., 'vocals': ...}"""
    import numpy as np
    import librosa
    import torch
    from .analyze import load_audio_stereo
    sep = separator(log)
    wav, sr = load_audio_stereo(path, sep.samplerate)
    try:
        _, stems = sep.separate_tensor(torch.tensor(wav, dtype=torch.float32), sr)
    except Exception:  # noqa: BLE001  (an MPS op can be missing; CPU always works)
        sep.update_parameter(device="cpu")
        _, stems = sep.separate_tensor(torch.tensor(wav, dtype=torch.float32), sr)
    out = {}
    for name, t in stems.items():
        mono = t.mean(0).cpu().numpy()
        out[name] = librosa.resample(mono, orig_sr=sr, target_sr=22050)
    return out


# ---------------- status / prefetch ----------------
def status() -> dict:
    s = {"torch": torch_available(), "btc": BTC_PATH.exists()}
    s["beat_this"] = any((MODELS_DIR / "torch").rglob("*final0*")) if (MODELS_DIR / "torch").exists() else False
    s["demucs"] = any((MODELS_DIR / "hf").rglob("*.safetensors")) if (MODELS_DIR / "hf").exists() else False
    for mod in ("beat_this", "demucs"):
        try:
            __import__(mod)
            s[mod + "_installed"] = True
        except Exception:  # noqa: BLE001
            s[mod + "_installed"] = False
    s["ready"] = s["torch"] and s["beat_this_installed"]
    return s


def prefetch(log=print, stems=True):
    """Download/load every model once, e.g. in the background at app launch."""
    for name, fn in (("chords", btc), ("beats", beat_tracker)) + ((("stems", separator),) if stems else ()):
        try:
            fn(log)
            log(f"{name} model ready")
        except Exception as e:  # noqa: BLE001
            log(f"{name} model unavailable: {e}")
