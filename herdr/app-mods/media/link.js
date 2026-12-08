// Cmd-click on an image or video path in a terminal.
// Images open in a viewer pane to the right (herdr-show, Kitty graphics), on the clicked terminal's machine.
// Videos open in the Mac's default player. A file on another machine is copied to the laptop first.
import { exec, run, notify } from "herdr";

const VIDEO = /\.(mp4|mov|m4v|webm|mkv|avi)$/i;
const CACHE = "$HOME/Library/Caches/herdr-media";

// The file's path on its own machine. Herdr leaves link.path null for remote terminals.
function filePath(link, source) {
  if (link.path) return link.path;
  let raw = link.raw.replace(/^file:\/\/[^/]*/, "").replace(/(:\d+){1,2}$/, "");
  if (raw.startsWith("~/")) return raw; // the remote shell expands it
  if (!raw.startsWith("/") && source.cwd) raw = `${source.cwd.replace(/\/$/, "")}/${raw}`;
  return raw.startsWith("/") ? raw : null;
}

async function openVideo(path, machine) {
  if (!machine) return exec("open", [path]);
  const name = `${machine}-${path.split("/").pop()}`;
  const script = `set -e; mkdir -p "${CACHE}"; out="${CACHE}/$3"
    hc exec --on "$1" --timeout 600 -- cat "$2" > "$out.part"; mv "$out.part" "$out"; open "$out"`;
  return exec("sh", ["-c", script, "sh", machine, path, name], { timeout: 600000 });
}

export async function handleLink({ link, source }) {
  if (link.kind !== "file") return "pass";
  const path = filePath(link, source);
  if (!path) return "pass";
  if (VIDEO.test(path)) {
    const res = await openVideo(path, source.machine);
    if (res.code !== 0) {
      notify({ title: "Could not open the video", body: (res.stderr || res.stdout).trim() || path, level: "error" });
    }
    return "handled";
  }
  // Runs on the clicked terminal's machine, because a split stays on its space's machine.
  const argv = ["sh", "-c", 'exec "$HOME/.local/bin/herdr-show" --here "$1"', "herdr-show", path];
  if (source.pane) run("pane.split", { direction: "right", pane: source.pane, argv });
  else run("terminal.open", { place: "right", argv });
  return "handled";
}
