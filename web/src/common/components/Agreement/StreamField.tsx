import { useEffect, useRef, useState } from "react";
import { isHttpUrl, withScheme } from "@/components/Contact/schema";
import { STREAM_COPY as COPY } from "./copy";
import { describedBy as fieldDescribedBy, FieldShell, fieldId, type FieldProps } from "./FormField";
import formStyles from "./form.module.scss";
import { openStream, type StreamTest } from "./streamTest";
import styles from "./stream.module.scss";

/** How long after the last keystroke the address is checked. */
export const CHECK_DELAY_MS = 3000;

type Status = "idle" | "checking" | "ok" | "failed" | "insecure" | "loading" | "playing";

/** The stream's address, a play button to hear it, and a check that it plays, 3 s after the typing stops. */
export default function StreamField(props: FieldProps) {
  const { field, copy, value, error, required, onChange } = props;
  const id = fieldId(field.name);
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
  const describedBy = fieldDescribedBy(field.name, copy, error, statusText ? `${id}-status` : undefined);

  return (
    <FieldShell {...props}>
      <div className={styles.row}>
        <input
          id={id}
          name={field.name}
          type="url"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          className={formStyles.input}
          maxLength={field.maxLength}
          placeholder={copy.placeholder}
          value={value}
          aria-invalid={error ? true : undefined}
          aria-required={required || undefined}
          aria-describedby={describedBy}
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
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
              <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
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
