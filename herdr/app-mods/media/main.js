// Media viewer pane: one image, or a video as an animated preview.
// Props: {path, machine}. `herdr-show --prepare` copies the file into the app's cache (and turns a video
// into an animated GIF), then returns {file, name, origin, kind, width, height, open, note?, external?}.
// `file` is relative to the app folder (data/media/cache/...). `open` is a local path for the Mac's apps.
import { View, div, image } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { props, theme, exec, home, checking } from "herdr";

const STEP = 1.25; // Zoom factor for one click or one Cmd-scroll step.
const MAX_ZOOM = 8; // Largest zoom, in image pixels per logical pixel.

export default class Media extends View {
  init(_props, cx) {
    this.box = null; // The body's size in logical px, from on_size_change.
    this.zoom = null; // null: fit to the pane. Else logical px per image px.
    this.info = null; // What --prepare returned.
    this.error = null;
    const p = props() ?? {};
    if (checking() || !p.path) return;
    const args = ["--prepare", ...(p.machine ? ["--from", p.machine] : []), p.path];
    exec(`${home()}/.local/bin/herdr-show`, args, { timeout: 600000 }).then((res) => {
      if (res.code === 0) this.info = JSON.parse(res.stdout);
      else this.error = (res.stderr || res.stdout).trim() || `herdr-show exited ${res.code}`;
      cx.notify();
    });
  }

  fitScale(p) {
    if (!this.box || !p.width || !p.height) return 1;
    return Math.min((this.box.width - 16) / p.width, (this.box.height - 16) / p.height, 1);
  }

  setZoom(z, cx) {
    this.zoom = z === null ? null : Math.min(Math.max(z, 0.02), MAX_ZOOM);
    cx.notify();
  }

  button(id, label, onClick) {
    const t = theme();
    return div().id(id).flex_none().px(8).py(2).rounded(5).cursor_pointer().text_size(12).text_color(t.muted)
      .hover((s) => s.bg(t.hover).text_color(t.foreground))
      .on_click((_e, cx) => onClick(cx))
      .child(label);
  }

  render(cx) {
    const t = theme(), src = props() ?? {}, p = this.info ?? { name: src.path?.split("/").pop() };
    const scale = this.zoom ?? this.fitScale(p);
    const w = Math.max(1, Math.round((p.width || 400) * scale));
    const h = Math.max(1, Math.round((p.height || 300) * scale));
    const dims = p.width ? `${p.width}×${p.height}` : "";
    const header = h_flex().flex_none().items_center().gap(2).px(10).py(5).border_b_1().border_color(t.border)
      .child(div().flex_1().min_w(0).truncate().text_size(12.5).text_color(t.foreground).child(p.name ?? "No file"))
      .child(div().flex_none().px(6).text_size(11).text_color(t.dim).child(`${dims}  ${Math.round(scale * 100)}%`))
      .child(this.button("fit", "Fit", (cx) => this.setZoom(null, cx)))
      .child(this.button("out", "−", (cx) => this.setZoom(scale / STEP, cx)))
      .child(this.button("one", "1:1", (cx) => this.setZoom(1, cx)))
      .child(this.button("in", "+", (cx) => this.setZoom(scale * STEP, cx)))
      .when(Boolean(p.open), (e) => e.child(this.button("open", p.kind === "video" ? "QuickTime" : "Preview",
        () => exec("open", p.kind === "video" ? ["-a", "QuickTime Player", p.open] : [p.open]))));
    const body = div().id("media-body").flex_1().min_h(0).size_full().overflow_scroll()
      .on_size_change((size, cx) => {
        if (!this.box || this.box.width !== size.width || this.box.height !== size.height) {
          this.box = size;
          cx.notify();
        }
      })
      .on_scroll_wheel((e, cx) => {
        if (!e.modifiers?.platform && !e.modifiers?.control) return;
        cx.stop_propagation();
        this.setZoom(scale * (e.delta.y > 0 ? STEP : 1 / STEP), cx);
      });
    const message = (text) => div().p(16).text_color(t.dim).child(text);
    const content = this.error ? message(this.error)
      : !this.info ? message(src.path ? `Preparing ${src.machine ? `${src.machine}:` : ""}${src.path}…` : "No file")
      : p.external ? message(p.external)
      : h_flex().min_w_full().min_h_full().justify_center().items_center().p(8)
        .child(image(p.file).flex_none().w(w).h(h));
    const footer = p.note
      ? div().flex_none().px(10).py(4).border_t_1().border_color(t.border).text_size(11).text_color(t.dim).truncate().child(p.note)
      : null;
    return v_flex().id("media").size_full().min_h(0).overflow_hidden().bg(t.background)
      .child(header)
      .child(body.child(content))
      .when(Boolean(footer), (e) => e.child(footer));
  }
}
