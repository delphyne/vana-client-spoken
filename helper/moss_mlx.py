"""MOSS-TTS-Local on Apple silicon, through mlx-audio, for the helper's moss-mlx backend.

The same model the moss backend runs under torch on an NVIDIA card (helper/moss.py): text into audio codes,
continuing a reference clip's codes so the line comes out in that clip's voice. Here the model and the codec sit in
the Mac's unified memory together, so there are no two passes and no codes on disk: a line goes in and samples come
out. Needs .venv-mlx (`make venv-mlx`); nothing here is imported until something loads.
"""

import time

import moss  # beside this file: the repo names, the settings, the log

MLX_TAG = "mlx"


def voice_key(voice, clip_sha, settings):
    """As moss.voice_key, with this engine named and only the settings that apply to it (the temperature and the
    codec depth), so a line rendered here never shares a cache file with torch's: moss:V:<sha8>:t1:q32:mlx."""
    return f"moss:{voice}:{clip_sha[:8]}:t{settings.temperature:g}:q{settings.n_vq}:{MLX_TAG}"


def record(settings):
    """The settings as a pack's manifest records them."""
    return {"temperature": settings.temperature, "n_vq": settings.n_vq}


class Engine:
    """The model with its codec, loaded once."""

    device = "mlx"

    def __init__(self, settings):
        self.settings = settings
        self.model = None
        self.rate = None

    def load(self):
        if self.model is not None:
            return
        try:
            from mlx_audio.tts.utils import load
        except ImportError as e:
            raise RuntimeError("mlx-audio is not installed; run make venv-mlx") from e
        t0 = time.perf_counter()
        self.model = load(moss.MODEL_REPO, lazy=True)
        self.rate = int(self.model.sample_rate)
        moss.log(f"moss    model on mlx in {time.perf_counter() - t0:.0f}s")

    def load_model(self):
        """moss.Engine's name for it, so what drives that engine drives this one (helper/moss_say.py)."""
        self.load()

    def decode(self, generated):
        """generate() already gives samples: there is nothing left to decode."""
        return generated

    def encode(self, clip):
        """A reference clip's codes, to pass to generate() as often as the voice speaks."""
        self.load()
        return self.model.encode_reference_audio(str(clip), num_quantizers=self.model.config.n_vq)

    def generate(self, text, ref_codes, ref_text, seed):
        """One line's samples (float32 numpy), continuing the clip: the user turn is the clip's transcript and the
        line, the assistant turn starts with the clip's codes, and what comes back is the line alone."""
        import mlx.core as mx
        import numpy as np
        self.load()
        mx.random.seed(int(seed))
        parts = [np.array(r.audio, dtype="float32").reshape(-1)
                 for r in self.model.generate(text=text, prompt_audio_codes=ref_codes, ref_text=f"{ref_text} ",
                                              mode="continuation", max_tokens=1024,
                                              audio_temperature=self.settings.temperature,
                                              n_vq_for_inference=self.settings.n_vq)]
        if not parts or not sum(len(p) for p in parts):
            raise RuntimeError("MOSS produced no audio for this line")
        return np.concatenate(parts)
