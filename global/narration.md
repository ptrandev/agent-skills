# Local narration

Use the Heart voice at speed 0.95 for English demos. The [recording rules](recording.md) own the voice and caption standards.

On Apple Silicon, run the command below from the agent-skills checkout. The first run downloads the MLX model. Later runs use the local cache.

```sh
uv run --python 3.12 --script scripts/narrate-wav.py narration.txt narration.wav
```

On Linux or Windows, download the two ONNX assets from the [Kokoro release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0). Put `kokoro-v1.0.onnx` and `voices-v1.0.bin` under `~/.local/share/product-narration/models`. Run the same narration command.

Use one text file per narration cue when you need exact timings. Measure the WAV duration with `ffprobe` and set caption cues against the edited video. Keep the input text and caption file with the private recording evidence.

The voice runs on your computer. The first download fetches model weights. It requires no API key.
