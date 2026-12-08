// Cmd-click on an image or video path in a terminal.
// Images open in a viewer pane to the right (herdr-show, Kitty graphics), on the clicked terminal's machine.
// Videos open in the Mac's default player. A file on another machine is copied to the laptop first.
// Without herdr-show on that machine, the image opens in Preview with a warning.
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

// A local copy of the file: the path itself, or a copy from another machine in the laptop's cache.
async function localCopy(path, machine) {
  if (!machine) return { code: 0, stdout: path, stderr: "" };
  const name = `${machine}-${path.split("/").pop()}`;
  const script = `set -e; mkdir -p "${CACHE}"; out="${CACHE}/$3"
    hc exec --on "$1" --timeout 600 -- cat "$2" > "$out.part"; mv "$out.part" "$out"; printf %s "$out"`;
  return exec("sh", ["-c", script, "sh", machine, path, name], { timeout: 600000 });
}

// Opens the file in the Mac's default app (Preview, QuickTime).
async function openOnMac(path, machine) {
  const copy = await localCopy(path, machine);
  const res = copy.code === 0 ? await exec("open", [copy.stdout]) : copy;
  if (res.code !== 0) {
    notify({ title: "Could not open the file", body: (res.stderr || res.stdout).trim() || path, level: "error" });
  }
}

export async function handleLink({ link, source }) {
  if (link.kind !== "file") return "pass";
  const path = filePath(link, source);
  if (!path) return "pass";
  if (VIDEO.test(path)) {
    await openOnMac(path, source.machine);
    return "handled";
  }
  // The viewer runs on the clicked terminal's machine, because a split stays on its space's machine.
  const viewer = await exec("sh", ["-c", 'test -x "$HOME/.local/bin/herdr-show"'], { on: source.machine });
  if (viewer.code !== 0) {
    notify({
      title: `herdr-show is not installed on ${source.machine ?? "this computer"}`,
      body: "Opened the image in Preview. To view images in Herdr, pull agent-skills there and run herdr/install.",
      level: "warning",
    });
    await openOnMac(path, source.machine);
    return "handled";
  }
  const argv = ["sh", "-c", 'exec "$HOME/.local/bin/herdr-show" --here "$1"', "herdr-show", path];
  if (source.pane) run("pane.split", { direction: "right", pane: source.pane, argv });
  else run("terminal.open", { place: "right", argv });
  return "handled";
}
