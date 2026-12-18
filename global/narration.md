# Local narration and caption rendering

The [recording rules](recording.md) own the voice, caption, and review standards.

## Narration

On Apple Silicon, run the command below from the agent-skills checkout. The first run downloads the MLX model. Later runs use the local cache.

```sh
uv run --python 3.12 --script scripts/narrate-wav.py narration.txt narration.wav
```

On Linux or Windows, download the two ONNX assets from the [Kokoro release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0).
Put `kokoro-v1.0.onnx` and `voices-v1.0.bin` under `~/.local/share/product-narration/models`.
Run the same narration command.

Use one text file per narration cue when you need exact timings.
Measure each WAV duration with `ffprobe`. Set caption cues against the edited video.

The voice runs on your computer. The first download fetches model weights. It requires no API key.

## Burn in captions

Run the export in the private evidence directory. Keep the source video, narration, caption files, and temporary images there.
Use the final edit with narration as `edited.mp4`. Save its timed cues as `captions.srt`, a temporary build input.
Convert WebVTT with `ffmpeg -i captions.vtt captions.srt` when WebVTT is the source.

Run `ffmpeg -hide_banner -filters` to check for the `subtitles` filter. Use this command when it is listed.
Raise `MarginV` to clear controls. Adjust `FontSize` for the viewer's device.
For a separate black footer, prefix the video filter with `pad=iw:ih+120:0:0:black,`.
Adjust the footer height and `MarginV` to fit the tallest cue below the product frame.
Keep `-map 0:v:0 -map 0:a:0` and `-sn` so that `review.mp4` holds one video stream and one audio stream.

```sh
ffmpeg -n -i edited.mp4 -map 0:v:0 -map 0:a:0 \
  -vf "subtitles=captions.srt:force_style='Alignment=2,FontName=Arial,FontSize=12,PrimaryColour=&H00FFFFFF,OutlineColour=&H19000000,BorderStyle=3,Outline=2,Shadow=0,MarginL=20,MarginR=20,MarginV=12'" \
  -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a copy -sn -movflags +faststart review.mp4
```

### macOS without the subtitles filter

Use Swift with AppKit to render one PNG per cue. Use FFmpeg's `overlay` filter to place the PNGs on the video.
Save this snippet as `caption.swift` in the private evidence directory.

```swift
import AppKit

let lines = String(decoding: FileHandle.standardInput.readDataToEndOfFile(), as: UTF8.self)
    .split(whereSeparator: \.isNewline)
guard (1...2).contains(lines.count) else {
    FileHandle.standardError.write(Data("Use one or two lines per cue.\n".utf8))
    exit(1)
}
let fontSize = CGFloat(Double(CommandLine.arguments[1])!)
let font = NSFont.systemFont(ofSize: fontSize, weight: .semibold)
let attributes: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor.white]
let labels = lines.map { NSAttributedString(string: String($0), attributes: attributes) }
let padding = ceil(fontSize / 4)
let lineHeight = ceil(labels.map { $0.size().height }.max()!)
let width = Int(ceil(labels.map { $0.size().width }.max()! + 2 * padding))
let height = Int(lineHeight * CGFloat(labels.count) + 2 * padding)
let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height,
    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
    colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)
NSColor(white: 0, alpha: 0.9).setFill()
NSBezierPath(rect: NSRect(x: 0, y: 0, width: width, height: height)).fill()
for (index, label) in labels.enumerated() {
    let x = (CGFloat(width) - label.size().width) / 2
    let y = CGFloat(height) - padding - CGFloat(index + 1) * lineHeight
    label.draw(at: NSPoint(x: x, y: y))
}
FileHandle.standardOutput.write(image.representation(using: .png, properties: [:])!)
```

Copy each cue's text into its own UTF-8 text file. Adjust the font size in pixels for the video resolution.
Shorten a cue if its PNG exceeds the video width.

```sh
swift caption.swift 36 < cue-1.txt > cue-1.png
swift caption.swift 36 < cue-2.txt > cue-2.png
```

Use each cue's start and end times in seconds from the SRT. Add one PNG input and one overlay per cue.
The example shows cues from 0.8 to 2.4 seconds and from 2.4 to 4.8 seconds.
The `pad` filter adds a black footer below the product frame.
Set `footer_height` to an even number of pixels that fits the tallest PNG with room for padding.
To place captions inside clear space, remove the `pad` filter, replace `[base]` with `[0:v]`, and use `y=H-h-24` in both overlays.
Increase the 24-pixel margin to clear controls.

```sh
footer_height=120
ffmpeg -n -i edited.mp4 -i cue-1.png -i cue-2.png \
  -filter_complex "
    [0:v]pad=iw:ih+${footer_height}:0:0:black[base];
    [base][1:v]overlay=x=(W-w)/2:y=H-(${footer_height}+h)/2:enable='gte(t,0.8)*lt(t,2.4)'[v1];
    [v1][2:v]overlay=x=(W-w)/2:y=H-(${footer_height}+h)/2:enable='gte(t,2.4)*lt(t,4.8)'[video]" \
  -map "[video]" -map 0:a:0 -c:v libx264 -crf 18 -pix_fmt yuv420p \
  -c:a copy -sn -movflags +faststart review.mp4
```

## Check the export

Run this command on `review.mp4`:

```sh
ffprobe -v error -show_streams review.mp4 | grep codec_type=
```

Make sure that the output shows exactly `codec_type=video` and `codec_type=audio`, one line each.
If the output shows `codec_type=subtitle`, export again without the subtitle stream.
After the check passes, delete `captions.srt`, any `captions.vtt`, and the cue PNG and text files.
Deliver `review.mp4` alone.
