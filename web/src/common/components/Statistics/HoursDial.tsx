import type { CSSProperties } from "react";
import { roPlural } from "@/utils";
import { formatNumber, scaleSteps, smoothPath } from "./chart";
import type { IDays } from "./days";
import useReading from "./useReading";
import styles from "./styles.module.scss";

const HOURS = 24;
const percent = (part: number) => `${(part * 100).toFixed(2)}%`;

/**
 * A radio dial of the day, for those who listen straight from the stations:
 * today up to the needle, which stands at the time in Romania, over
 * yesterday's whole curve.
 */
export default function HoursDial({
  hour,
  direct,
  days,
  failed,
}: {
  hour: number | null;
  /** How many listen straight from the stations now. */
  direct: number | null;
  days: IDays | null;
  failed: boolean;
}) {
  const yesterday = days?.yesterday ?? [];
  const today = days?.today ?? [];
  const { index, handlers } = useReading(HOURS, Math.floor(hour ?? 12));
  const steps = scaleSteps(Math.max(...[...yesterday, ...today, direct].map((n) => n ?? 0)) * 1.05);
  const top = steps[steps.length - 1];

  const at = (time: number, listeners: number) => ({ x: time * 10, y: 100 - (listeners / top) * 100 });
  const known = (values: (number | null)[]) => values.flatMap((n, i) => (n === null ? [] : [at(i, n)]));
  const before = known(yesterday);
  const sofar = known(today);
  if (sofar.length && hour !== null && direct !== null) sofar.push(at(hour, direct));

  const curve = smoothPath(before);
  const read = index ?? Math.floor(hour ?? 12);
  const values = [
    { day: "azi", listeners: today[read] ?? null },
    { day: "ieri", listeners: yesterday[read] ?? null },
  ].filter((value) => value.listeners !== null);

  return (
    <div className={styles.day}>
      <p className={styles.day_keys}>
        <span className={styles.key_today}>azi</span>
        <span className={styles.key_yesterday}>ieri</span>
      </p>
      <div
        className={styles.dial}
        role="slider"
        tabIndex={0}
        aria-label="Câți ascultau direct de la posturi, la fiecare oră"
        aria-valuemin={0}
        aria-valuemax={HOURS}
        aria-valuenow={read}
        aria-valuetext={`Ora ${read}: ${
          values
            .map(({ day, listeners }) => `${day} ${roPlural(listeners!, "ascultător", "ascultători")}`)
            .join(", ") || "fără date"
        }`}
        {...handlers}
      >
        <div className={styles.dial_plot}>
          {days ? (
            <>
              <svg viewBox="0 0 240 100" preserveAspectRatio="none" aria-hidden="true">
                {curve && (
                  <path className={styles.yesterday_area} d={`${curve}L${before.at(-1)!.x},100L${before[0].x},100Z`} />
                )}
                <path className={styles.yesterday} d={curve} />
                <path className={styles.today} d={smoothPath(sofar)} />
              </svg>
              {steps.map((step) => (
                <span key={step} className={styles.step} style={{ bottom: percent(step / top) }} aria-hidden="true">
                  <span>{formatNumber(step)}</span>
                </span>
              ))}
            </>
          ) : (
            failed && <p className={styles.dial_failed}>Nu am putut încărca ziua de ieri. Reîncarcă pagina.</p>
          )}
          {hour !== null && (
            <span
              className={`${styles.needle} ${hour > HOURS / 2 ? styles.on_left : ""}`}
              style={{ left: percent(hour / HOURS) }}
            >
              {days && direct !== null && (
                <span className={styles.needle_dot} style={{ bottom: percent(direct / top) }} />
              )}
              {index === null && <span className={styles.needle_label}>acum</span>}
            </span>
          )}
          {index !== null && values.length > 0 && (
            <span className={styles.reading} style={{ left: percent(index / HOURS) }}>
              {values.map(({ day, listeners }) => (
                <span
                  key={day}
                  className={day === "azi" ? styles.reading_today : styles.reading_yesterday}
                  style={{ bottom: percent(listeners! / top) }}
                />
              ))}
              {/* Slides back inside near the ends of the dial */}
              <span
                className={styles.readout}
                style={{ "--shift": percent(-index / HOURS) } as CSSProperties}
                aria-hidden="true"
              >
                {values.map(({ day, listeners }) => (
                  <span key={day}>
                    <strong>{formatNumber(listeners!)}</strong> {day},{" "}
                  </span>
                ))}
                la ora {index}
              </span>
            </span>
          )}
        </div>
        <div className={styles.dial_scale} aria-hidden="true">
          {Array.from({ length: HOURS / 3 + 1 }, (_, i) => (
            <span key={i} style={{ left: percent((i * 3) / HOURS) }}>
              {i * 3}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
