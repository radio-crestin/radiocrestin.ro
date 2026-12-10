import React, { useEffect, useRef, useState } from "react";
import { fill } from "@/components/Contact/copyText";
import { MusicIcon, RadioIcon } from "@/components/Contact/icons";
import ArtworkEditor from "./ArtworkEditor";
import { MIN_SIDE, fileProblem } from "./artworkFrame";
import { ARTWORK_COPY as COPY } from "./copy";
import type { Kind } from "./fields";
import styles from "./form.module.scss";

/** What the answer says about the logo. */
export type ArtworkChoice =
  | { kind: "current" } // keep what the apps show: nothing is sent
  | { kind: "pending" } // keep the new logo sent before, not yet reviewed
  | { kind: "new"; logo: Blob; preview: string; source: string }; // framed here, from `source`

function naturalSide(url: string): Promise<number> {
  return new Promise((resolve) => {
    const image = new Image();
    image.onload = () => resolve(Math.min(image.naturalWidth, image.naturalHeight));
    image.onerror = () => resolve(0);
    image.src = url;
  });
}

interface Props {
  /** The picture's button id, so an error can focus it. */
  id: string;
  kind: Kind;
  name: string;
  /** What the apps show now ("" when there is no logo of its own, or for a station to add). */
  currentUrl: string;
  /** The API's copies, sent with CORS so the editor can draw them (none for a station to add). */
  editableUrl?: (which: "current" | "pending") => string;
  choice: ArtworkChoice;
  onChange: (choice: ArtworkChoice) => void;
  error?: string;
}

/** The logo as an inline row: its picture (opens the editor), what it should be, and "Schimbați sigla". */
export default function ArtworkField({ id, kind, name, currentUrl, editableUrl, choice, onChange, error }: Props) {
  const own = COPY[kind];
  const fileRef = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // A logo that doesn't load shows the icon, as a station without one.
  const [broken, setBroken] = useState("");
  const objectUrls = useRef<string[]>([]);

  useEffect(() => () => objectUrls.current.forEach((url) => URL.revokeObjectURL(url)), []);

  const remember = (url: string) => {
    objectUrls.current.push(url);
    return url;
  };

  const shown =
    choice.kind === "new" ? choice.preview : choice.kind === "pending" && editableUrl ? editableUrl("pending") : currentUrl;
  const status = choice.kind === "new" ? own.statusNew : choice.kind === "pending" ? own.statusPending : own.rule;
  const pick = () => fileRef.current?.click();

  async function onFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const found = fileProblem(file);
    if (found) {
      setProblem(COPY.problems[found]);
      return;
    }
    const url = remember(URL.createObjectURL(file));
    const side = await naturalSide(url);
    if (side === 0) setProblem(COPY.problems.not_image);
    else if (side < MIN_SIDE) setProblem(fill(COPY.problems.too_small, { min: MIN_SIDE }));
    else {
      setProblem(null);
      setEditing(url);
    }
  }

  function edit() {
    if (choice.kind === "new") setEditing(choice.source);
    else if (editableUrl) setEditing(editableUrl(choice.kind === "pending" ? "pending" : "current"));
    else pick();
  }

  function onDone(logo: Blob) {
    onChange({ kind: "new", logo, preview: remember(URL.createObjectURL(logo)), source: editing! });
    setEditing(null);
  }

  const message = problem ?? error;
  const hasPicture = Boolean(shown) && broken !== shown;
  return (
    <div>
      <div className={styles.sigla} role="group" aria-labelledby={`${id}-label`} data-invalid={message ? "" : undefined}>
        <button
          type="button"
          id={id}
          className={styles.sigla_thumb}
          onClick={hasPicture ? edit : pick}
          aria-label={hasPicture ? fill(own.viewLabel, { name }) : own.choose}
          aria-describedby={message ? `${id}-error` : `${id}-status`}
        >
          {hasPicture ? (
            <img src={shown} alt="" width={56} height={56} onError={() => setBroken(shown)} />
          ) : kind === "producer" ? (
            <MusicIcon />
          ) : (
            <RadioIcon />
          )}
        </button>
        <div className={styles.sigla_text}>
          <b id={`${id}-label`}>{own.title}</b>
          <span id={`${id}-status`}>{status}</span>
        </div>
        <div className={styles.sigla_actions}>
          {choice.kind !== "current" && (
            <button
              type="button"
              className={`${styles.btn} ${styles.btn_small}`}
              onClick={() => onChange({ kind: "current" })}
              aria-label={own.discardLabel}
            >
              {own.discard}
            </button>
          )}
          <button type="button" className={`${styles.btn} ${styles.btn_small}`} onClick={pick}>
            {hasPicture ? own.change : own.choose}
          </button>
        </div>
      </div>
      {message && (
        <p className={styles.error} id={`${id}-error`} role="alert">
          {message}
        </p>
      )}

      <input
        ref={fileRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        aria-labelledby={`${id}-label`}
        onChange={onFile}
      />

      {editing && (
        <ArtworkEditor
          source={editing}
          title={fill(own.editorTitle, { name })}
          onCancel={() => setEditing(null)}
          onDone={onDone}
        />
      )}
    </div>
  );
}
