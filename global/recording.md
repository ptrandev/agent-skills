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

## Pointer and taps

- Keep the actual desktop pointer visible as it moves and clicks.
- Use a visible synthetic pointer when automation bypasses the desktop pointer. Move it to the actual click target.
- Keep the synthetic pointer from intercepting input.
- Mark actual phone taps with a brief ring at the touch point. Keep the tapped control readable.
- Add markers to existing footage only when interaction evidence verifies their timing and position.
- Check pointer and tap ring visibility in the rendered export at the viewer's device size.

**Read the [UI walkthrough cursor recipe](../skills/ui-walkthrough/opencap.md#3-show-a-cursor) before adding a synthetic pointer to a browser capture.**

## Narration and captions

- Use Kokoro-82M, the Heart voice (`af_heart`), and speed `0.95`.
- On Apple Silicon, use the MLX model `mlx-community/Kokoro-82M-bf16`.
- On Linux or Windows, use Kokoro ONNX with the same voice and speed.
- Write short narration cues that explain what changed or what the viewer needs to notice.
- Burn captions into the video pixels of every narrated review MP4.
- **Do not** put a subtitle track in the MP4. Deliver one video stream and one audio stream only.
- **Do not** deliver an SRT or WebVTT file next to the video. Use it only as a temporary input for burning in, and delete it after export.
- Show one short cue at a time. Prefer one line and use two lines at most.
- Keep captions in a narrow, high-contrast strip near the bottom. Move the strip above any controls it covers.
- Add a narrow footer below the product frame when the controls leave no clear space for captions.
- Play the exported MP4 with sound. Check timing, privacy, and the final state.
- Play it muted. Check that the burned-in captions remain legible at the viewer's device size.

**Read [narration.md](narration.md) before rendering narration or captions.** It owns local model setup and export commands.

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
