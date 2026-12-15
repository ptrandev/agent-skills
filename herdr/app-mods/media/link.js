// Cmd-click on an image or video path in a terminal opens the media viewer pane to its right.
// The pane copies the file from the clicked terminal's machine, so this handler answers at once.
import { run } from "herdr";

// The file's path on its own machine. Herdr leaves link.path null for remote terminals.
function filePath(link, source) {
  if (link.path) return link.path;
  let raw = link.raw.replace(/^file:\/\/[^/]*/, "").replace(/(:\d+){1,2}$/, "");
  if (!raw.startsWith("/") && !raw.startsWith("~/") && source.cwd) raw = `${source.cwd.replace(/\/$/, "")}/${raw}`;
  return raw.startsWith("/") || raw.startsWith("~/") ? raw : null;
}

export async function handleLink({ link, source }) {
  if (link.kind !== "file") return "pass";
  const path = filePath(link, source);
  if (!path) return "pass";
  const props = { path, machine: source.machine };
  if (source.pane) run("pane.split", { direction: "right", pane: source.pane, mod: "media", props });
  else run("tab.new", { name: path.split("/").pop(), mod: "media", props });
  return "handled";
}
