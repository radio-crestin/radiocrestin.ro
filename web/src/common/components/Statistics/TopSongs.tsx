import { useEffect, useRef, useState } from "react";
import { getValidImageUrl, roPlural, stepImageFallback } from "@/utils";
import { loadYesterdaySongs, type IPlayedSong } from "./songs";
import styles from "./styles.module.scss";

const PLACES = Array.from({ length: 10 }, (_, i) => i);

/**
 * Yesterday's most played songs on `stations` (slugs; null until they are
 * known). Their histories weigh some 250 KB, so they load only when the
 * visitor comes near; the list keeps its ten places meanwhile.
 */
export default function TopSongs({ stations }: { stations: string[] | null }) {
  const listRef = useRef<HTMLOListElement>(null);
  const [isNear, setIsNear] = useState(false);
  const [songs, setSongs] = useState<IPlayedSong[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!listRef.current) return;
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && setIsNear(true), {
      rootMargin: "500px",
    });
    observer.observe(listRef.current);
    return () => observer.disconnect();
  }, []);

  const isReady = isNear && stations !== null;
  useEffect(() => {
    // Once: the stations' order changes with every poll, yesterday doesn't
    if (!isReady) return;
    loadYesterdaySongs(stations, new Date()).then((loaded) => {
      setSongs(loaded);
      setFailed(!loaded?.length);
    });
  }, [isReady]);

  if (failed) return <p className={styles.intro}>Nu am putut încărca melodiile. Reîncarcă pagina.</p>;

  return (
    <ol className={styles.songs} ref={listRef} aria-busy={!songs}>
      {(songs ?? PLACES).map((song, i) =>
        typeof song === "number" ? (
          <li key={song} className={styles.song_wait} />
        ) : (
          <li key={song.id}>
            <span className={styles.rank}>{i + 1}</span>
            <img
              src={getValidImageUrl(song.thumbnail_url)}
              alt=""
              width={56}
              height={56}
              loading="lazy"
              onError={(e) => stepImageFallback(e.currentTarget)}
            />
            <div className={styles.song}>
              <p className={styles.song_name}>{song.name}</p>
              <p className={styles.song_artist}>{song.artist}</p>
            </div>
            <p className={styles.song_plays}>
              <strong>{roPlural(song.stations, "post", "posturi")}</strong>{" "}
              <span>{roPlural(song.plays, "difuzare", "difuzări")}</span>
            </p>
          </li>
        ),
      )}
    </ol>
  );
}
