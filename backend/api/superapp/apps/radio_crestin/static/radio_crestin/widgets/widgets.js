/* The partner widgets' behaviour (radio_crestin/widgets/, templates/radio_crestin/widgets/), as Alpine components
 * for its CSP build (the templates only call methods):
 *   rcLogoField     the logo's row and its editor: frame a picture in the square, send it as a 1024 px PNG
 *   rcStreamField   a stream address: checked 3 s after the typing stops, played from its button
 *   rcWhatsAppField WhatsApp on the phone's number
 * Each marks its root data-ready when it starts (widgets.css then shows its buttons); until then, or without this
 * script, the plain inputs work. The website's update page does the same in React (web/src/common/components/Agreement/).
 * Loaded before Alpine starts ({{ form.media }}), it registers on "alpine:init"; loaded after, at once. */
(function () {
  "use strict";

  // The logo's frame (artworkFrame.ts) ---------------------------------------------------------------------------
  // The square the person frames, in layout units; the saved logo is drawn larger.
  const VIEW = 320;
  const MAX_ZOOM = 4;
  const ARROW_STEP = 8;
  const ZOOM_STEP = 0.05;
  const PREVIEW_SIDE = 112; // the row's picture (56 px) on a sharp screen
  const START = { rotation: 0, zoom: -1, x: 0, y: 0, background: "transparent" };

  function turned(image, rotation) {
    const sideways = rotation % 180 !== 0;
    return { w: sideways ? image.h : image.w, h: sideways ? image.w : image.h };
  }

  /* Layout units per image pixel: from the whole picture in view (zoom 0) to 4× filling it (zoom 1). */
  function scaleOf(image, frame) {
    const { w, h } = turned(image, frame.rotation);
    const whole = VIEW / Math.max(w, h);
    const most = (VIEW / Math.min(w, h)) * MAX_ZOOM;
    return whole * Math.pow(most / whole, frame.zoom);
  }

  /* The zoom at which the picture just fills the square: where a picture starts. */
  function fillingZoom(image, rotation) {
    const { w, h } = turned(image, rotation);
    const whole = VIEW / Math.max(w, h);
    const fills = VIEW / Math.min(w, h);
    return Math.log(fills / whole) / Math.log((fills * MAX_ZOOM) / whole);
  }

  /* Keeps the picture's edges outside the square when it is bigger, and inside it when smaller. */
  function clamped(image, frame) {
    const zoom = Math.max(0, Math.min(1, frame.zoom));
    const scale = scaleOf(image, { ...frame, zoom });
    const { w, h } = turned(image, frame.rotation);
    const limitX = Math.abs(w * scale - VIEW) / 2;
    const limitY = Math.abs(h * scale - VIEW) / 2;
    return {
      ...frame,
      zoom,
      x: Math.max(-limitX, Math.min(limitX, frame.x)),
      y: Math.max(-limitY, Math.min(limitY, frame.y)),
    };
  }

  function draw(context, side, image, frame) {
    const unit = side / VIEW;
    const scale = scaleOf(image, frame) * unit;
    context.clearRect(0, 0, side, side);
    if (frame.background !== "transparent") {
      context.fillStyle = frame.background; // "white" or "black": the logo's own pixels, not the page's colours
      context.fillRect(0, 0, side, side);
    }
    context.save();
    context.translate(side / 2 + frame.x * unit, side / 2 + frame.y * unit);
    context.rotate((frame.rotation * Math.PI) / 180);
    context.imageSmoothingQuality = "high";
    const w = image.w * scale;
    const h = image.h * scale;
    context.drawImage(image.source, -w / 2, -h / 2, w, h);
    context.restore();
  }

  function canvasOf(side, image, frame) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = side;
    const context = canvas.getContext("2d");
    if (!context) return null;
    draw(context, side, image, frame);
    return canvas;
  }

  /* The framed logo as a PNG, or null (a picture from another site without CORS taints the canvas). */
  function exported(image, frame, side) {
    const canvas = canvasOf(side, image, frame);
    if (!canvas) return Promise.resolve(null);
    return new Promise((resolve) => {
      try {
        canvas.toBlob(resolve, "image/png");
      } catch (error) {
        resolve(null);
      }
    });
  }

  /* A small copy for the row, as a data: URL (the policy's img-src takes data:, not blob:). */
  function previewOf(image, frame) {
    try {
      return canvasOf(PREVIEW_SIDE, image, frame)?.toDataURL("image/png") || "";
    } catch (error) {
      return "";
    }
  }

  /* A chosen file's pixels, turned as its EXIF says; null when it isn't a picture the browser can read. */
  async function decodeFile(file) {
    for (const options of [{ imageOrientation: "from-image" }, undefined]) {
      try {
        const bitmap = await createImageBitmap(file, options);
        return { source: bitmap, w: bitmap.width, h: bitmap.height };
      } catch (error) {
        // an older browser refuses the option: try without it; then it isn't a picture
      }
    }
    return null;
  }

  /* A logo already on a server, read with CORS so the canvas can export it again; null when it can't. */
  function decodeUrl(url) {
    return new Promise((resolve) => {
      const picture = new Image();
      picture.crossOrigin = "anonymous";
      picture.decoding = "async";
      picture.onload = () => resolve({ source: picture, w: picture.naturalWidth, h: picture.naturalHeight });
      picture.onerror = () => resolve(null);
      picture.src = url;
    });
  }

  /* Why a chosen file can't be a logo, from what the browser sees before opening it ("NotImage", "TooLarge"). */
  function fileProblem(file, maxBytes) {
    if (!file.type.startsWith("image/") || file.type === "image/svg+xml") return "NotImage";
    if (file.size > maxBytes) return "TooLarge";
    return "";
  }

  /* Puts `file` in the file input (what the form posts); false where the browser can't. */
  function setFiles(input, file) {
    try {
      const transfer = new DataTransfer();
      if (file) transfer.items.add(file);
      input.files = transfer.files;
      return input.files.length === (file ? 1 : 0);
    } catch (error) {
      return false;
    }
  }

  const isMac = () => /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

  function logoField() {
    // Outside Alpine's reactivity: pictures, the frame and the drag.
    const state = {
      image: null, // the picture in the editor: { source, w, h }
      frame: START,
      drag: null,
      origin: "", // what the editor opened: "file" (just chosen), "new", "pending", "current"
      framed: null, // the PNG the form sends (a File), or null
      framedFrom: null, // ...the picture it was framed from, and how
      framedFrame: null,
      preview: "",
      dropped: false, // the pending logo dropped
      broken: "", // a shown URL that didn't load
    };

    return {
      init() {
        const data = this.$root.dataset;
        state.side = Number(data.side) || 1024;
        state.minSide = Number(data.minSide) || 200;
        state.maxBytes = Number(data.maxBytes) || 20 * 1024 * 1024;
        state.dropped = Boolean(this.$refs.dropBox?.checked);
        const picture = this.$refs.picture;
        if (picture.getAttribute("src") && picture.complete && !picture.naturalWidth) state.broken = picture.getAttribute("src");
        if (!isMac()) this.$refs.kbd.textContent = "Ctrl ↵";
        // A reset form (a reset button, the leave guard's Cancel) empties the file input: start over from it.
        this.$root.closest("form")?.addEventListener("reset", () => setTimeout(() => this.sync()));
        this.$refs.thumb.disabled = false;
        this.$root.dataset.ready = "";
        this.paint();
      },

      /* The row: the picture that will show, what happens to it, and the buttons that apply. */
      paint() {
        const data = this.$root.dataset;
        const pending = Boolean(data.pending) && !state.dropped;
        const shown = state.framed ? state.preview : pending ? data.pending : data.current;
        const hasPicture = Boolean(shown) && state.broken !== shown;
        const picture = this.$refs.picture;
        if (hasPicture && picture.getAttribute("src") !== shown) picture.src = shown;
        picture.hidden = !hasPicture;
        this.$refs.none.hidden = hasPicture;
        this.$refs.status.textContent = state.framed ? data.textNew : pending ? data.textPending : data.textRule;
        this.$refs.discard.hidden = !(state.framed || pending);
        this.$refs.pick.textContent = hasPicture ? data.textChange : data.textChoose;
        // The picture frames itself again when the canvas may read it; else it chooses a file, as the button does.
        const framable = state.framed ? Boolean(state.framedFrom) : Boolean(pending ? data.pendingSource : data.currentSource);
        this.$refs.thumb.setAttribute("aria-label", hasPicture && framable ? data.textView : this.$refs.pick.textContent);
        if (this.$refs.dropBox) this.$refs.dropBox.checked = state.dropped;
      },

      /* What the form holds now (after a reset). */
      sync() {
        if (!this.$refs.file.files?.length) {
          state.framed = state.framedFrom = state.framedFrame = null;
          state.preview = "";
        }
        state.dropped = Boolean(this.$refs.dropBox?.checked);
        this.paint();
      },

      say(message) {
        this.$refs.problemText.textContent = message || "";
        this.$refs.problem.hidden = !message;
      },

      broken() {
        state.broken = this.$refs.picture.getAttribute("src") || "";
        this.paint();
      },

      pick() {
        this.$refs.file.click();
      },

      /* Back to the framed PNG (or nothing) after a chosen file is refused or its framing cancelled. */
      restore() {
        if (!setFiles(this.$refs.file, state.framed)) this.$refs.file.value = "";
      },

      async chosen(event) {
        const file = event.target.files?.[0];
        if (!file) {
          this.sync(); // emptied by a reset (choosing nothing fires "cancel", not "change")
          return;
        }
        const data = this.$root.dataset;
        const problem = fileProblem(file, state.maxBytes);
        const image = problem ? null : await decodeFile(file);
        const message = problem ? data[`text${problem}`]
          : !image ? data.textNotImage
          : Math.min(image.w, image.h) < state.minSide ? data.textTooSmall : "";
        if (message) {
          this.restore();
          this.say(message);
          return;
        }
        this.say("");
        this.edit(image, "file", null);
      },

      /* The row's picture: the new logo framed again from its picture, or the logo shown, else a file to choose. */
      async reframe() {
        const data = this.$root.dataset;
        if (state.framed && state.framedFrom) {
          this.edit(state.framedFrom, "new", state.framedFrame);
          return;
        }
        const pending = Boolean(data.pending) && !state.dropped;
        const shown = pending ? data.pending : data.current;
        const source = pending ? data.pendingSource : data.currentSource;
        if (!source || state.broken === shown) {
          this.pick();
          return;
        }
        state.image = null;
        state.origin = pending ? "pending" : "current";
        this.open();
        const image = await decodeUrl(source);
        if (!this.$refs.dialog.open || state.origin === "file") return; // closed, or another picture meanwhile
        if (image) this.edit(image, state.origin, null);
        else this.failed();
      },

      /* The editor on `image`, from `frame` (default: the picture just filling the square). */
      edit(image, origin, frame) {
        state.image = image;
        state.origin = origin;
        state.frame = frame || { ...START, zoom: fillingZoom(image, 0) };
        this.open();
        this.ready(true);
        this.render();
        this.$refs.canvas.focus();
      },

      open() {
        const dialog = this.$refs.dialog;
        if (!dialog.open) dialog.showModal();
        if (!state.image) this.ready(false);
      },

      /* The stage shows the picture (on) or "opening" (off); the controls work only with a picture. */
      ready(on) {
        const message = this.$refs.message;
        message.textContent = this.$root.dataset.textOpening;
        message.setAttribute("role", "status");
        message.hidden = on;
        this.$refs.canvas.hidden = !on;
        for (const control of [this.$refs.zoom, this.$refs.rotate, this.$refs.use, ...this.swatches()]) control.disabled = !on;
      },

      failed() {
        state.image = null;
        this.ready(false);
        const message = this.$refs.message;
        message.textContent = this.$root.dataset.textOpenFailed;
        message.setAttribute("role", "alert");
      },

      swatches() {
        return [...this.$root.querySelectorAll(".rc-swatch")];
      },

      render() {
        if (!state.image) return;
        const canvas = this.$refs.canvas;
        const side = Math.round(VIEW * Math.min(window.devicePixelRatio || 1, 2));
        if (canvas.width !== side) canvas.width = canvas.height = side;
        const context = canvas.getContext("2d");
        if (context) draw(context, side, state.image, state.frame);
        this.$refs.zoom.value = String(state.frame.zoom);
        this.$refs.stage.dataset.background = state.frame.background;
        for (const swatch of this.swatches()) {
          swatch.setAttribute("aria-pressed", String(swatch.dataset.background === state.frame.background));
        }
      },

      change(next) {
        if (!state.image) return;
        state.frame = clamped(state.image, { ...state.frame, ...next });
        this.render();
      },

      grab(event) {
        if (!state.image) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        state.drag = { pointer: event.pointerId, x: event.clientX, y: event.clientY, frame: state.frame };
      },

      drag(event) {
        const start = state.drag;
        if (!start || start.pointer !== event.pointerId) return;
        const unit = VIEW / (this.$refs.canvas.getBoundingClientRect().width || VIEW); // the square shrinks on phones
        this.change({
          x: start.frame.x + (event.clientX - start.x) * unit,
          y: start.frame.y + (event.clientY - start.y) * unit,
        });
      },

      release(event) {
        if (state.drag?.pointer === event.pointerId) state.drag = null;
      },

      wheel(event) {
        if (!state.image) return;
        event.preventDefault();
        this.change({ zoom: state.frame.zoom - event.deltaY / 1500 });
      },

      key(event) {
        const moves = { ArrowLeft: [-ARROW_STEP, 0], ArrowRight: [ARROW_STEP, 0], ArrowUp: [0, -ARROW_STEP], ArrowDown: [0, ARROW_STEP] };
        const move = moves[event.key];
        if (move) this.change({ x: state.frame.x + move[0], y: state.frame.y + move[1] });
        else if (event.key === "+" || event.key === "=") this.change({ zoom: state.frame.zoom + ZOOM_STEP });
        else if (event.key === "-" || event.key === "_") this.change({ zoom: state.frame.zoom - ZOOM_STEP });
        else return;
        event.preventDefault();
      },

      zoomed(event) {
        this.change({ zoom: Number(event.target.value) });
      },

      rotate() {
        if (!state.image) return;
        const rotation = (state.frame.rotation + 90) % 360;
        this.change({ rotation, zoom: Math.max(state.frame.zoom, 0), x: 0, y: 0 });
      },

      background(event) {
        this.change({ background: event.currentTarget.dataset.background });
      },

      dialogKey(event) {
        if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
          event.preventDefault();
          this.use();
        }
      },

      async use() {
        if (!state.image || this.$refs.use.disabled) return;
        this.$refs.use.disabled = true;
        const blob = await exported(state.image, state.frame, state.side);
        this.$refs.use.disabled = false;
        const file = blob && new File([blob], "logo.png", { type: "image/png" });
        if (!file || !setFiles(this.$refs.file, file)) {
          this.failed();
          return;
        }
        state.framed = file;
        state.framedFrom = state.image;
        state.framedFrame = state.frame;
        state.preview = previewOf(state.image, state.frame);
        this.$refs.file.dispatchEvent(new Event("input", { bubbles: true })); // the leave guard sees the change
        this.close();
        this.say("");
        this.paint();
      },

      cancel() {
        if (state.origin === "file") this.restore();
        this.close();
      },

      /* Esc: as Cancel. */
      escape(event) {
        event.preventDefault();
        this.cancel();
      },

      close() {
        state.image = null;
        state.drag = null;
        state.origin = "";
        if (this.$refs.dialog.open) this.$refs.dialog.close();
        // Focus goes back to what opened the editor; the hidden file input can't hold it.
        const focused = document.activeElement;
        if (!focused || focused === document.body || focused === this.$refs.file) this.$refs.pick.focus();
      },

      /* "Renunțați": the new logo goes (back to the one waiting for review, or the current one); then the waiting one. */
      discard() {
        if (state.framed) {
          state.framed = state.framedFrom = state.framedFrame = null;
          state.preview = "";
          this.$refs.file.value = "";
          this.$refs.file.dispatchEvent(new Event("input", { bubbles: true }));
          this.paint();
        } else {
          state.dropped = true;
          this.paint(); // ticks the box the form posts
          this.$refs.dropBox?.dispatchEvent(new Event("input", { bubbles: true }));
        }
        this.$refs.pick.focus(); // the button pressed is gone
      },
    };
  }

  // The stream address (streamTest.ts, StreamField.tsx) --------------------------------------------------------------

  const withScheme = (value) => (/^[a-z][a-z0-9+.-]*:/i.test(value) ? value : `https://${value}`);

  /* The address to try, or "" while what's typed isn't one. */
  function addressOf(value) {
    const typed = value.trim();
    if (!typed) return "";
    try {
      const url = new URL(withScheme(typed));
      return (url.protocol === "https:" || url.protocol === "http:") && url.hostname.includes(".") ? url.href : "";
    } catch (error) {
      return "";
    }
  }

  function isHls(url) {
    try {
      return new URL(url).pathname.toLowerCase().endsWith(".m3u8");
    } catch (error) {
      return false;
    }
  }

  let hlsLoading = null;

  /* hls.js (static/radio_crestin/vendor/hls/), loaded the first time an HLS address is tried. */
  function loadHls(src) {
    if (window.Hls) return Promise.resolve(window.Hls);
    if (!hlsLoading) {
      hlsLoading = new Promise((resolve) => {
        const script = document.createElement("script");
        script.src = src;
        script.async = true;
        script.onload = () => resolve(window.Hls || null);
        script.onerror = () => {
          hlsLoading = null;
          resolve(null);
        };
        document.head.append(script);
      });
    }
    return hlsLoading;
  }

  /* Opens a stream: to check it, muted and only until it could play; from the button, out loud. `ready` gives "ok",
   * "failed" (an error, or nothing after `timeout` ms) or "insecure" (an http:// address the page may not play: the
   * policy's media-src takes https: only, and an https page no http:// at all). */
  function openStream(url, { audible, timeout, hlsSrc }) {
    const audio = new Audio();
    audio.muted = !audible;
    audio.preload = "auto";
    let destroyHls = null;
    let stopped = false;
    let finish = () => {};
    const ready = new Promise((resolve) => {
      const timer = setTimeout(() => finish("failed"), timeout);
      finish = (result) => {
        clearTimeout(timer);
        resolve(result === "failed" && url.toLowerCase().startsWith("http://") ? "insecure" : result);
      };
    });
    audio.addEventListener(audible ? "playing" : "canplay", () => finish("ok"), { once: true });
    audio.addEventListener("error", () => finish("failed"), { once: true });

    (async () => {
      if (isHls(url) && !audio.canPlayType("application/vnd.apple.mpegurl")) {
        const Hls = await loadHls(hlsSrc);
        if (stopped) return;
        if (!Hls || !Hls.isSupported()) {
          finish("failed");
          return;
        }
        const hls = new Hls({ enableWorker: false }); // a worker would start from a blob: URL, which worker-src refuses
        destroyHls = () => hls.destroy();
        hls.on(Hls.Events.ERROR, (_event, data) => data.fatal && finish("failed"));
        hls.loadSource(url);
        hls.attachMedia(audio);
      } else {
        audio.src = url;
        audio.load();
      }
      if (audible) audio.play().catch(() => {}); // a failed load rejects play(): the "error" event or the timeout decides
    })();

    return {
      ready,
      stop() {
        stopped = true;
        audio.pause();
        destroyHls?.();
        audio.removeAttribute("src");
        audio.load();
      },
    };
  }

  function streamField() {
    let test = null;
    let pending = 0;
    let status = "idle";

    function stop() {
      clearTimeout(pending);
      test?.stop();
      test = null;
    }

    return {
      init() {
        this.$root.dataset.ready = "";
        // The address filled in already is checked too, once.
        this.typed();
      },

      destroy() {
        stop();
      },

      address() {
        return addressOf(this.$refs.input.value);
      },

      /* The check: 3 s after the address last changed. */
      typed() {
        stop();
        this.show("idle");
        const address = this.address();
        this.$refs.play.disabled = !address;
        if (address) pending = setTimeout(() => this.run(false, "checking", "ok"), Number(this.$root.dataset.delay) || 3000);
      },

      toggle() {
        if (status === "playing" || status === "loading") {
          stop();
          this.show("idle");
        } else {
          this.run(true, "loading", "playing");
        }
      },

      /* Opens the stream; its result shows unless another test took its place meanwhile. */
      run(audible, waiting, onOk) {
        const address = this.address();
        if (!address) return;
        stop();
        const data = this.$root.dataset;
        const current = openStream(address, { audible, timeout: Number(data.timeout) || 10000, hlsSrc: data.hls });
        test = current;
        this.show(waiting);
        current.ready.then((result) => {
          if (test !== current) return;
          this.show(result === "ok" ? onOk : result);
          if (!audible || result !== "ok") stop();
        });
      },

      show(next) {
        status = next;
        const data = this.$root.dataset;
        const words = { checking: data.textChecking, ok: data.textOk, failed: data.textFailed, insecure: data.textInsecure, loading: data.textLoading, playing: data.textPlaying };
        const line = this.$refs.status;
        line.dataset.status = next;
        line.textContent = words[next] || "";
        const play = this.$refs.play;
        const busy = next === "playing" || next === "loading";
        play.dataset.state = busy ? next : "idle";
        const label = busy ? data.textStop : data.textPlay;
        play.setAttribute("aria-label", label);
        play.title = label;
      },
    };
  }

  // WhatsApp on the phone's number (WhatsAppField.tsx) ------------------------------------------------------------------

  // Rights and licences (rights.py) -------------------------------------------------------------------------------
  /* A ticked choice shows its detail (a licence's number, "Altele"'s text); a choice that goes alone (data-alone:
   * "Difuzăm doar conținut propriu") and the others exclude each other, ticking one unticking the other side, as the
   * server checks. */
  function rights() {
    return {
      ticked: [],
      alone: [],
      init() {
        this.alone = (this.$root.dataset.alone || "").split(" ").filter(Boolean);
        this.read();
      },
      boxes() {
        return Array.from(this.$root.querySelectorAll('input[type="checkbox"]'));
      },
      read() {
        this.ticked = this.boxes().filter((box) => box.checked).map((box) => box.value);
      },
      has(value) {
        return this.ticked.includes(value);
      },
      toggled(event) {
        const box = event.target;
        if (box.checked) {
          const goesAlone = this.alone.includes(box.value);
          for (const other of this.boxes()) {
            if (other !== box && (goesAlone || this.alone.includes(other.value))) other.checked = false;
          }
        }
        this.read();
      },
    };
  }

  function whatsAppField() {
    let phone = null;
    let own = ""; // what was typed before the box was ticked
    let follow = null;

    return {
      init() {
        const form = this.$root.closest("form");
        const name = this.$root.dataset.phone;
        const found = name && form ? form.elements.namedItem(name) : null;
        phone = found instanceof HTMLInputElement ? found : null;
        const box = this.$refs.same;
        if (!phone) {
          box.closest("label").hidden = true; // no phone beside it: nothing to be the same as
          return;
        }
        own = this.$refs.input.value;
        follow = () => {
          if (box.checked) this.$refs.input.value = phone.value;
        };
        phone.addEventListener("input", follow);
        form.addEventListener("reset", () => setTimeout(() => this.apply()));
        this.$root.dataset.ready = "";
        this.apply();
      },

      destroy() {
        if (phone && follow) phone.removeEventListener("input", follow);
      },

      toggled() {
        const input = this.$refs.input;
        if (this.$refs.same.checked) own = input.value;
        else input.value = own;
        this.apply();
      },

      /* Ticked: the phone's number, locked; else the number typed for WhatsApp. */
      apply() {
        const input = this.$refs.input;
        const same = this.$refs.same.checked && Boolean(phone);
        if (same) input.value = phone.value;
        input.disabled = same;
      },
    };
  }

  function register(Alpine) {
    Alpine.data("rcLogoField", logoField);
    Alpine.data("rcStreamField", streamField);
    Alpine.data("rcWhatsAppField", whatsAppField);
    Alpine.data("rcRights", rights);
  }

  if (window.Alpine) register(window.Alpine);
  else document.addEventListener("alpine:init", () => register(window.Alpine));
})();
