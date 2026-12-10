import React, { useCallback, useEffect, useRef, useState } from "react";
import { ARTWORK_COPY as COPY } from "./copy";
import { BACKGROUNDS, START, VIEW, clamped, fillingZoom, scaleOf, type Frame } from "./artworkFrame";
import styles from "./artwork.module.scss";

const OUTPUT_SIDE = 1024;
const ARROW_STEP = 8;
const FILL = { white: "#ffffff", black: "#000000" } as const;

function draw(context: CanvasRenderingContext2D, side: number, image: HTMLImageElement, frame: Frame) {
  const unit = side / VIEW;
  const scale = scaleOf(image, frame) * unit;
  context.clearRect(0, 0, side, side);
  if (frame.background !== "transparent") {
    context.fillStyle = FILL[frame.background];
    context.fillRect(0, 0, side, side);
  }
  context.save();
  context.translate(side / 2 + frame.x * unit, side / 2 + frame.y * unit);
  context.rotate((frame.rotation * Math.PI) / 180);
  context.imageSmoothingQuality = "high";
  const w = image.naturalWidth * scale;
  const h = image.naturalHeight * scale;
  context.drawImage(image, -w / 2, -h / 2, w, h);
  context.restore();
}

function exported(image: HTMLImageElement, frame: Frame): Promise<Blob | null> {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = OUTPUT_SIDE;
  const context = canvas.getContext("2d");
  if (!context) return Promise.resolve(null);
  draw(context, OUTPUT_SIDE, image, frame);
  return new Promise((resolve) => {
    try {
      canvas.toBlob(resolve, "image/png");
    } catch {
      resolve(null); // a picture from another site without CORS taints the canvas
    }
  });
}

interface Props {
  /** The picture to frame: an object URL of the chosen file, or the API's copy of a logo (sent with CORS). */
  source: string;
  title: string;
  onCancel: () => void;
  onDone: (logo: Blob) => void;
}

/** Frames a picture as a square logo: move it, zoom, turn it, pick what fills the empty corners. */
export default function ArtworkEditor({ source, title, onCancel, onDone }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [frame, setFrame] = useState<Frame>(START);
  const drag = useRef<{ pointer: number; x: number; y: number; frame: Frame } | null>(null);

  useEffect(() => {
    dialogRef.current?.showModal();
    const picture = new Image();
    picture.crossOrigin = "anonymous";
    picture.decoding = "async";
    picture.onload = () => {
      setImage(picture);
      setFrame({ ...START, zoom: fillingZoom(picture, 0) });
    };
    picture.onerror = () => setFailed(true);
    picture.src = source;
  }, [source]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context || !image) return;
    const side = Math.round(VIEW * Math.min(window.devicePixelRatio || 1, 2));
    if (canvas.width !== side) canvas.width = canvas.height = side;
    draw(context, side, image, frame);
  }, [image, frame]);

  const change = useCallback(
    (next: Partial<Frame>) => setFrame((current) => (image ? clamped(image, { ...current, ...next }) : current)),
    [image],
  );

  function rotate() {
    if (!image) return;
    const rotation = ((frame.rotation + 90) % 360) as Frame["rotation"];
    setFrame(clamped(image, { ...frame, rotation, zoom: Math.max(frame.zoom, 0), x: 0, y: 0 }));
  }

  /** Layout units per screen pixel: the square shrinks on small screens. */
  function unitsPerPixel() {
    const width = canvasRef.current?.getBoundingClientRect().width || VIEW;
    return VIEW / width;
  }

  function onPointerDown(event: React.PointerEvent<HTMLCanvasElement>) {
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointer: event.pointerId, x: event.clientX, y: event.clientY, frame };
  }

  function onPointerMove(event: React.PointerEvent<HTMLCanvasElement>) {
    const start = drag.current;
    if (!start || start.pointer !== event.pointerId || !image) return;
    const unit = unitsPerPixel();
    setFrame(clamped(image, {
      ...start.frame,
      x: start.frame.x + (event.clientX - start.x) * unit,
      y: start.frame.y + (event.clientY - start.y) * unit,
    }));
  }

  function onPointerUp(event: React.PointerEvent<HTMLCanvasElement>) {
    if (drag.current?.pointer === event.pointerId) drag.current = null;
  }

  function onWheel(event: React.WheelEvent<HTMLCanvasElement>) {
    change({ zoom: Math.max(0, Math.min(1, frame.zoom - event.deltaY / 1500)) });
  }

  function onKeyDown(event: React.KeyboardEvent<HTMLCanvasElement>) {
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [-ARROW_STEP, 0],
      ArrowRight: [ARROW_STEP, 0],
      ArrowUp: [0, -ARROW_STEP],
      ArrowDown: [0, ARROW_STEP],
    };
    const move = moves[event.key];
    if (move) {
      event.preventDefault();
      change({ x: frame.x + move[0], y: frame.y + move[1] });
    } else if (event.key === "+" || event.key === "=") {
      change({ zoom: Math.min(1, frame.zoom + 0.05) });
    } else if (event.key === "-") {
      change({ zoom: Math.max(0, frame.zoom - 0.05) });
    }
  }

  async function save() {
    if (!image) return;
    setSaving(true);
    const logo = await exported(image, frame);
    setSaving(false);
    if (logo) onDone(logo);
    else setFailed(true);
  }

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      aria-labelledby="artwork-editor-title"
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <h2 className={styles.dialog_title} id="artwork-editor-title">
        {title}
      </h2>
      <p className={styles.dialog_hint}>{COPY.editorHint}</p>

      <div className={styles.stage} data-background={frame.background}>
        {failed ? (
          <p className={styles.stage_message} role="alert">
            {COPY.openFailed}
          </p>
        ) : !image ? (
          <p className={styles.stage_message} role="status">
            {COPY.opening}
          </p>
        ) : null}
        <canvas
          ref={canvasRef}
          className={styles.canvas}
          hidden={!image || failed}
          tabIndex={0}
          role="img"
          aria-label={COPY.canvasLabel}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onWheel={onWheel}
          onKeyDown={onKeyDown}
        />
      </div>

      <div className={styles.controls}>
        <label className={styles.zoom}>
          <span>{COPY.zoom}</span>
          <input
            type="range"
            min={0}
            max={1}
            step={0.01}
            value={Math.max(0, frame.zoom)}
            disabled={!image}
            onChange={(event) => change({ zoom: Number(event.target.value) })}
          />
        </label>
        <button type="button" className={styles.tool} onClick={rotate} disabled={!image}>
          ↻ {COPY.rotate}
        </button>
      </div>

      <fieldset className={styles.backgrounds} disabled={!image}>
        <legend>{COPY.background}</legend>
        {BACKGROUNDS.map((background) => (
          <label key={background} className={styles.swatch} data-background={background}>
            <input
              type="radio"
              name="artwork-background"
              checked={frame.background === background}
              onChange={() => change({ background })}
            />
            <span>{COPY.backgrounds[background]}</span>
          </label>
        ))}
      </fieldset>

      <div className={styles.dialog_actions}>
        <button type="button" className={styles.secondary} onClick={onCancel}>
          {COPY.cancel}
        </button>
        <button type="button" className={styles.primary} onClick={save} disabled={!image || failed || saving}>
          {COPY.use}
        </button>
      </div>
    </dialog>
  );
}
