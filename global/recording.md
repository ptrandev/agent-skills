# Product recording rules

Read these rules before you record, narrate, or delegate a product demo.

## Capture

- Record one real product flow at the device size the viewer uses.
- Capture the app window or the simulator screen.
- Stop capture before anyone enters credentials, verification codes, account numbers, or payment details.
- Resume capture after the sensitive screen closes.
- Say whether the flow uses a live service or a test fixture.
- End the video at the last verified step and name any gate the viewer still needs to complete.
- Trim idle waits and repeat actions. Keep transitions that explain what happened.

## Narration and captions

- Use Kokoro-82M, the Heart voice (`af_heart`), and speed `0.95`.
- On Apple Silicon, use the MLX model `mlx-community/Kokoro-82M-bf16`.
- On Linux or Windows, use Kokoro ONNX with the same voice and speed.
- Write short narration cues that explain what changed or what the viewer needs to notice.
- Export an MP4 with narration and a separate SRT or WebVTT caption file.
- Show one caption cue at a time. Prefer one line and use two lines at most.
- Keep captions in a narrow, high-contrast strip near the bottom. Move the strip if it covers a control.
- Use the closed caption track when the player supports it. Burn in captions only when the destination needs them.
- Play the finished video with sound and then with captions. Check timing, readability, privacy, and the final state.

Read [narration.md](narration.md) for the local voice command and model setup.

## Phillip's personal MacBook
These personal preferences apply only when all three commands return the listed values:

| Command | Required value |
| --- | --- |
| `uname -s` | `Darwin` |
| `id -un` | `phillip` |
| `scutil --get LocalHostName` | `Phillips-MacBook-Pro-1577` |

**Do not apply these preferences on another machine or account.**
**Do not copy them into a project's `AGENTS.md`.**
If the machine identity is unavailable, do not assume that this rule applies.
Use the session's instructions on other machines.

On the matching personal MacBook:

- Identify the built-in display before opening a recording window.
- Do not assume that the primary display is built in.
- Open only windows needed for recording on the built-in display.
- Leave unrelated user windows alone.
- Keep the recording window inside the built-in display throughout recording.
- Capture the selected application window, never the whole display.
- Navigate and use the actual product for product walkthroughs.
- Do not substitute a screenshot deck for a product walkthrough.
- If display placement cannot be verified, stop before recording and report the limitation.
- Pass this file and its machine scope to every delegated agent, including Claude.
