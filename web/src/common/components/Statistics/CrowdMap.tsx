import { useEffect, useMemo, useRef, useState, type MouseEvent, type RefObject } from "react";
import type { IStation } from "@/models/Station";
import { getValidImageUrl, roPlural, stationThumbSmallImgProps, stepImageFallback } from "@/utils";
import { formatNumber } from "./chart";
import { drawCrowds } from "./drawCrowds";
import {
  arrange,
  seatCrowds,
  stillFits,
  type CrowdId,
  type ICrowd,
  type IGathering,
  type IPlace,
} from "./gathering";
import { logoFit, type ILogoFit } from "./logoFit";
import styles from "./styles.module.scss";

const PHONE = 560;
const GATHER_MS = 1100;
const CHANGE_MS = 600;

/** The element's size in whole pixels; null until it is on screen. */
const useSize = (ref: RefObject<HTMLElement | null>) => {
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => {
      const width = Math.floor(entry.contentRect.width);
      const height = Math.floor(entry.contentRect.height);
      // Hidden for a moment: the map stays as it is
      if (!width || !height) return;
      setSize((before) => (before?.width === width && before.height === height ? before : { width, height }));
    });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return size;
};

/** Changes with the page's theme, whose colours the canvas has to read again. */
const useThemeName = () => {
  const [theme, setTheme] = useState("");
  useEffect(() => {
    const root = document.documentElement;
    const update = () => setTheme(root.dataset.theme ?? "");
    update();
    const observer = new MutationObserver(update);
    observer.observe(root, { attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);
  return theme;
};

/**
 * Everyone who listens now, one dot each, seated around their station's logo:
 * in the first rings those on the website or in the app. The stations keep
 * their places while the numbers change. The table further down has the same
 * stations as text, so readers of screens and keyboards skip the map.
 */
export default function CrowdMap({ stations }: { stations: IStation[] }) {
  const mapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const size = useSize(mapRef);
  const theme = useThemeName();
  const [gathering, setGathering] = useState<IGathering | null>(null);
  const [read, setRead] = useState<CrowdId | null>(null);
  const isTouch = useRef(false);
  const drawn = useRef<{ gathering: IGathering; people: Map<CrowdId, ICrowd> } | null>(null);

  const crowds = useMemo(
    () =>
      stations.map((station): ICrowd => {
        const listeners = station.total_listeners || 0;
        return {
          id: station.id,
          name: station.title,
          listeners,
          ours: Math.min(listeners, station.radio_crestin_listeners || 0),
        };
      }),
    [stations],
  );
  const people = useMemo(() => gathering && seatCrowds(gathering, crowds), [gathering, crowds]);

  useEffect(() => {
    if (!size) return;
    const isSameSpace = gathering?.width === size.width && gathering.height === size.height;
    if (gathering && people && isSameSpace && stillFits(gathering, people)) return;
    const detail = size.width < PHONE ? { stations: 22, names: 4 } : { stations: 38, names: 11 };
    setGathering(arrange(crowds, size.width, size.height, detail));
    setRead(null);
  }, [size, crowds]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context || !gathering || !people) return;
    const density = Math.min(3, window.devicePixelRatio || 1);
    canvas.width = gathering.width * density;
    canvas.height = gathering.height * density;
    context.scale(density, density);
    const style = getComputedStyle(canvas);
    const colours = { ours: style.getPropertyValue("--ours"), direct: style.getPropertyValue("--direct") };

    const before = drawn.current?.gathering === gathering ? drawn.current.people : null;
    drawn.current = { gathering, people };
    const isStill = before === people || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const start = performance.now();
    let frame = 0;
    const draw = (now: number) => {
      const progress = isStill ? 1 : Math.min(1, Math.max(0, now - start) / (before ? CHANGE_MS : GATHER_MS));
      drawCrowds(context, { gathering, people, before, progress, read, colours });
      if (progress < 1) frame = requestAnimationFrame(draw);
    };
    draw(start);
    return () => cancelAnimationFrame(frame);
  }, [gathering, people, read, theme]);

  // A finger's station stays read until it touches elsewhere
  useEffect(() => {
    if (read === null) return;
    const close = (event: globalThis.PointerEvent) => {
      if (!(event.target as Element).closest?.("[data-crowd]")) setRead(null);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [read]);

  /** With a finger, the first touch reads a station and the second opens it. */
  const openOrRead = (event: MouseEvent, id: CrowdId) => {
    if (!isTouch.current || read === id) return;
    event.preventDefault();
    setRead(id);
  };

  const stationOf = new Map(stations.map((station) => [station.id as CrowdId, station]));
  const readPlace = gathering?.places.find((place) => place.id === read);

  return (
    <div className={styles.map} ref={mapRef} aria-hidden="true">
      {gathering && people && (
        <>
          <canvas ref={canvasRef} style={{ width: gathering.width, height: gathering.height }} />
          {gathering.places.map((place) => {
            const station = stationOf.get(place.id);
            const crowd = people.get(place.id);
            return (
              <a
                key={place.id}
                data-crowd
                href={station ? `/${station.slug}/` : "#posturi"}
                tabIndex={-1}
                draggable={false}
                className={`${styles.crowd} ${read !== null && read !== place.id ? styles.crowd_aside : ""}`}
                style={{
                  left: place.x - place.radius,
                  top: place.y - place.radius,
                  width: place.radius * 2,
                  height: place.radius * 2,
                }}
                onPointerDown={(event) => (isTouch.current = event.pointerType !== "mouse")}
                onPointerEnter={(event) => event.pointerType === "mouse" && setRead(place.id)}
                onPointerLeave={(event) => event.pointerType === "mouse" && setRead(null)}
                onClick={(event) => openOrRead(event, place.id)}
              >
                {station ? (
                  <Logo station={station} size={place.logoRadius * 2} />
                ) : (
                  <span
                    className={styles.crowd_more}
                    style={{ width: place.logoRadius * 2, height: place.logoRadius * 2, fontSize: place.logoRadius * 0.68 }}
                  >
                    +{stations.filter((s) => s.total_listeners > 0 && !gathering.places.some((p) => p.id === s.id)).length}
                  </span>
                )}
                {place.label && crowd && <Label place={place} crowd={crowd} />}
              </a>
            );
          })}
          {readPlace && (
            <Card
              place={readPlace}
              gathering={gathering}
              crowd={people.get(readPlace.id)}
              station={stationOf.get(readPlace.id)}
              isTouch={isTouch.current}
            />
          )}
        </>
      )}
    </div>
  );
}

function Logo({ station, size }: { station: IStation; size: number }) {
  // Undefined until the logo is loaded and measured: it shows only then
  const [fit, setFit] = useState<ILogoFit | null | undefined>(undefined);
  const part = (n: number) => `${n * 100}%`;
  return (
    <span
      className={styles.crowd_logo}
      style={{ width: size, height: size, background: fit?.background, opacity: fit === undefined ? 0 : 1 }}
    >
      <img
        src={getValidImageUrl(station.thumbnail_url)}
        {...stationThumbSmallImgProps(station.thumbnail_url, `${Math.ceil(size)}px`)}
        alt=""
        draggable={false}
        style={fit ? { left: part(fit.left), top: part(fit.top), width: part(fit.width), height: part(fit.width) } : undefined}
        ref={(image) => {
          if (image?.complete && image.naturalWidth && fit === undefined) setFit(logoFit(image));
        }}
        onLoad={(event) => setFit(logoFit(event.currentTarget))}
        onError={(event) => stepImageFallback(event.currentTarget)}
      />
    </span>
  );
}

function Label({ place, crowd }: { place: IPlace; crowd: ICrowd }) {
  const { lines, fontSize } = place.label!;
  // The small stations' group is named for how many they are now
  const shown = place.id === "rest" ? [crowd.name] : lines;
  return (
    <span className={styles.crowd_label} style={{ fontSize }}>
      {shown.map((line, i) => (
        <span key={line}>
          {line}
          {i === shown.length - 1 && <span> {formatNumber(crowd.listeners)}</span>}
        </span>
      ))}
    </span>
  );
}

function Card({
  place,
  gathering,
  crowd,
  station,
  isTouch,
}: {
  place: IPlace;
  gathering: IGathering;
  crowd: ICrowd | undefined;
  station: IStation | undefined;
  isTouch: boolean;
}) {
  if (!crowd) return null;
  const song = station?.now_playing?.song;
  const isBelow = place.y - place.radius < 130;
  return (
    <div
      className={styles.crowd_card}
      style={{
        left: place.x,
        ...(isBelow
          ? { top: place.y + place.radius + 8 + (place.label?.height ?? 0) }
          : { bottom: gathering.height - place.y + place.radius + 8 }),
        // Slides back inside near the edges of the map
        transform: `translateX(${(-place.x / gathering.width) * 100}%)`,
      }}
    >
      <strong>{crowd.name}</strong>
      <span>
        {crowd.listeners === 1 ? "Un om ascultă" : `${roPlural(crowd.listeners, "om", "oameni")} ascultă`}
        {crowd.ours > 0 && `, ${formatNumber(crowd.ours)} prin Radio Creștin`}
      </span>
      {song?.name && <span>{[song.name, song.artist?.name].filter(Boolean).join(", ")}</span>}
      {isTouch && <em>{station ? "Atinge din nou ca să deschizi postul" : "Atinge din nou ca să le vezi pe toate"}</em>}
    </div>
  );
}
