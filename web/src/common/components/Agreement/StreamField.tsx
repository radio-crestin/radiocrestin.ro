import { useEffect, useRef, useState } from "react";
import { FieldShell, inputId } from "@/components/Contact/Field";
import type { FieldCopy } from "@/components/Contact/copyText";
import { isHttpUrl, withScheme, type FieldDef } from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import { STREAM_COPY as COPY } from "./copy";
import { openStream, type StreamTest } from "./streamTest";
import styles from "./stream.module.scss";

/** How long after the last keystroke the address is checked. */
export const CHECK_DELAY_MS = 3000;

type Status = "idle" | "checking" | "ok" | "failed" | "insecure" | "loading" | "playing";

interface Props {
  field: FieldDef;
  copy: FieldCopy;
  value: string;
  error?: string;
  required: boolean;
  onChange: (value: string) => void;
}

/** The stream's address, a play button to hear it, and a check that it plays, 3 s after the typing stops. */
export default function StreamField({ field, copy, value, error, required, onChange }: Props) {
  const id = inputId(field.name);
  const [status, setStatus] = useState<Status>("idle");
  const test = useRef<StreamTest | null>(null);
  const pendingCheck = useRef<number | undefined>(undefined);
  const address = withScheme(value.trim());
  const isAddress = Boolean(value.trim()) && isHttpUrl(address);

  /** Stops what plays or loads, and a check still waiting for the typing to stop. */
  function stop() {
    window.clearTimeout(pendingCheck.current);
    test.current?.stop();
    test.current = null;
  }

  /** Opens the stream; reports its result unless another test replaced it meanwhile. */
  function run(audible: boolean, waiting: Status, onOk: Status) {
    stop();
    const current = openStream(address, { audible });
    test.current = current;
    setStatus(waiting);
    current.ready.then((result) => {
      if (test.current !== current) return;
      setStatus(result === "ok" ? onOk : result);
      if (!audible || result !== "ok") stop();
    });
  }

  // The check: 3 s after the address last changed (and once for the address we filled in).
  useEffect(() => {
    stop();
    setStatus("idle");
    if (!isAddress) return;
    pendingCheck.current = window.setTimeout(() => run(false, "checking", "ok"), CHECK_DELAY_MS);
    return () => window.clearTimeout(pendingCheck.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [address, isAddress]);

  useEffect(() => stop, []);

  const isPlaying = status === "playing" || status === "loading";
  const togglePlay = () => (isPlaying ? (stop(), setStatus("idle")) : run(true, "loading", "playing"));
  const statusText = status === "idle" ? "" : COPY.status[status];
  const describedBy = [copy.hint && `${id}-hint`, error && `${id}-error`, statusText && `${id}-status`]
    .filter(Boolean)
    .join(" ");

  return (
    <FieldShell field={field} copy={copy} error={error} required={required}>
      <div className={styles.row}>
        <input
          id={id}
          name={field.name}
          type="url"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          className={contactStyles.input}
          maxLength={field.maxLength}
          placeholder={copy.placeholder}
          value={value}
          aria-invalid={error ? true : undefined}
          aria-required={required || undefined}
          aria-describedby={describedBy || undefined}
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          className={styles.play}
          data-playing={isPlaying ? "" : undefined}
          disabled={!isAddress}
          onClick={togglePlay}
          aria-label={isPlaying ? COPY.stop : COPY.play}
          title={isPlaying ? COPY.stop : COPY.play}
        >
          {status === "loading" ? (
            <span className={styles.spinner} aria-hidden="true" />
          ) : isPlaying ? (
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
              <path d="M8 5.5v13a1 1 0 0 0 1.5.9l10.4-6.5a1 1 0 0 0 0-1.8L9.5 4.6A1 1 0 0 0 8 5.5Z" fill="currentColor" />
            </svg>
          )}
        </button>
      </div>
      {statusText && (
        <p className={styles.status} id={`${id}-status`} data-status={status} role="status">
          {statusText}
        </p>
      )}
    </FieldShell>
  );
}
