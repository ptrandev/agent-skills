# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#   "kokoro-mlx==0.1.4; sys_platform == 'darwin' and platform_machine == 'arm64'",
#   "en-core-web-sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl#sha256=1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85 ; sys_platform == 'darwin' and platform_machine == 'arm64'",
#   "kokoro-onnx==0.6.1; sys_platform != 'darwin' or platform_machine != 'arm64'",
#   "soundfile==0.14.0",
# ]
# ///
"""Render the standard narration voice to a WAV file on this computer."""
import argparse
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import soundfile

CACHE = Path.home() / ".local/share/product-narration"
VOICE = "af_heart"
SPEED = 0.95
SAMPLE_RATE = 24_000


def speech_chunks(text):
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        os.environ.setdefault("HF_HOME", str(CACHE / "hf"))
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        from kokoro_mlx import KokoroTTS

        engine = KokoroTTS.from_pretrained("mlx-community/Kokoro-82M-bf16")
        try:
            yield from engine.generate_stream(text, voice=VOICE, speed=SPEED)
        finally:
            engine.close()
    else:
        from kokoro_onnx import Kokoro

        model_dir = CACHE / "models"
        engine = Kokoro(str(model_dir / "kokoro-v1.0.onnx"), str(model_dir / "voices-v1.0.bin"))
        samples, rate = engine.create(text, voice=VOICE, speed=SPEED, lang="en-us")
        if rate != SAMPLE_RATE:
            raise RuntimeError(f"Unexpected sample rate: {rate}")
        yield samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    text = args.text.read_text(encoding="utf-8").strip()
    if not text:
        parser.error("The narration text is empty.")

    with TemporaryDirectory(dir=args.output.parent, prefix=".narration-") as temp:
        rendered = Path(temp) / "narration.wav"
        with soundfile.SoundFile(rendered, "w", samplerate=SAMPLE_RATE, channels=1) as audio:
            for chunk in speech_chunks(text):
                audio.write(chunk)
            frames = len(audio)
        if not frames:
            raise RuntimeError("The voice engine returned no audio.")
        rendered.replace(args.output)
    print(f"{args.output} ({frames / SAMPLE_RATE:.2f} s)")


if __name__ == "__main__":
    main()
