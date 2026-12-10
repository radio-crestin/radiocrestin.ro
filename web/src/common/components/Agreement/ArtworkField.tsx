import React, { useEffect, useRef, useState } from "react";
import { CONTACT_COPY } from "@/components/Contact/copy";
import { fill } from "@/components/Contact/copyText";
import contactStyles from "@/components/Contact/styles.module.scss";
import { MusicIcon, PencilIcon, RadioIcon } from "@/components/Contact/icons";
import ArtworkEditor from "./ArtworkEditor";
import { MIN_SIDE, fileProblem } from "./artworkFrame";
import { ARTWORK_COPY as COPY } from "./copy";
import type { Kind } from "./fields";
import styles from "./artwork.module.scss";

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
  /** The tile's id, so a server error can focus it. */
  id: string;
  kind: Kind;
  name: string;
  /** What the apps show now ("" when there is no logo of its own). */
  currentUrl: string;
  /** The API's copies, sent with CORS so the editor can draw them. */
  editableUrl: (which: "current" | "pending") => string;
  choice: ArtworkChoice;
  onChange: (choice: ArtworkChoice) => void;
  error?: string;
}

export default function ArtworkField({ id, kind, name, currentUrl, editableUrl, choice, onChange, error }: Props) {
  const own = COPY[kind];
  const fileRef = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const objectUrls = useRef<string[]>([]);

  useEffect(() => () => objectUrls.current.forEach((url) => URL.revokeObjectURL(url)), []);

  const remember = (url: string) => {
    objectUrls.current.push(url);
    return url;
  };

  const shown =
    choice.kind === "new" ? choice.preview : choice.kind === "pending" ? editableUrl("pending") : currentUrl;
  const status =
    choice.kind === "new" ? own.statusNew : choice.kind === "pending" ? own.statusPending : currentUrl ? own.statusCurrent : own.statusNone;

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
    else setEditing(editableUrl(choice.kind === "pending" ? "pending" : "current"));
  }

  function onDone(logo: Blob) {
    onChange({ kind: "new", logo, preview: remember(URL.createObjectURL(logo)), source: editing! });
    setEditing(null);
  }

  const message = problem ?? error;
  // A field of the form like the others: its label, what the apps show now, then the logo and its buttons.
  return (
    <div className={contactStyles.field} data-invalid={message ? "" : undefined}>
      <span className={contactStyles.label} id={`${id}-label`}>
        {own.title}
        <span className={contactStyles.optional}> {CONTACT_COPY.common.optional}</span>
      </span>
      <p className={contactStyles.hint} id={`${id}-hint`}>
        {fill(status, { name })}
      </p>
      <div className={styles.box} role="group" aria-labelledby={`${id}-label`} aria-describedby={`${id}-hint`}>
        {/* The logo opens the editor; the pencil on its corner says so. */}
        <div className={styles.logo}>
          <button
            type="button"
            id={id}
            className={styles.tile}
            onClick={shown ? edit : () => fileRef.current?.click()}
            aria-label={shown ? own.viewLabel : own.upload}
          >
            {shown ? (
              <img src={shown} alt="" width={112} height={112} />
            ) : (
              <span className={styles.tile_empty} aria-hidden="true">
                {kind === "producer" ? <MusicIcon /> : <RadioIcon />}
              </span>
            )}
          </button>
          {shown && (
            <button type="button" className={styles.edit_badge} onClick={edit} aria-label={own.viewLabel} title={COPY.edit}>
              <PencilIcon />
            </button>
          )}
        </div>
        <div className={styles.actions}>
          <button type="button" className={styles.action} onClick={() => fileRef.current?.click()}>
            {shown ? own.replace : own.upload}
          </button>
          {choice.kind !== "current" && (
            <button type="button" className={styles.action_quiet} onClick={() => onChange({ kind: "current" })}>
              {own.discard}
            </button>
          )}
        </div>
      </div>
      {message && (
        <p className={contactStyles.error} role="alert">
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
