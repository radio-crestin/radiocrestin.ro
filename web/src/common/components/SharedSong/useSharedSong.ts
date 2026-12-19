import { useEffect, useState } from "react";
import { getSharedSong } from "@/services/getSharedSong";
import {
  parseSongLink,
  songFromPageData,
  SONG_DATA_ELEMENT_ID,
  type SharedSong,
  type SongLink,
} from "@/utils/songShare";

export type SharedSongState =
  | { status: "none" }
  | { status: "loading"; link: SongLink }
  | { status: "ready"; link: SongLink; song: SharedSong };

const currentLink = () => parseSongLink(window.location.pathname, window.location.search);

/** The song in the Worker's page data, which saves the API request. */
const songInPage = (id: number) =>
  songFromPageData(document.getElementById(SONG_DATA_ELEMENT_ID)?.textContent, id);

/**
 * The song this page was opened with (`/<slug>/melodie/<id>/`), followed
 * through Back and Forward. "none" without one, or when the API does not
 * know it: the station's page then shows as usual.
 */
export default function useSharedSong(): SharedSongState {
  const [link, setLink] = useState<SongLink | null>(null);
  const [song, setSong] = useState<SharedSong | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const sync = () => setLink(currentLink());
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);

  const songId = link?.songId;
  useEffect(() => {
    if (!songId || song?.id === songId) return;
    const inPage = songInPage(songId);
    if (inPage) {
      setSong(inPage);
      return;
    }
    let cancelled = false;
    setFailed(false);
    getSharedSong(songId).then((fetched) => {
      if (cancelled) return;
      if (fetched) setSong(fetched);
      else setFailed(true);
    });
    return () => {
      cancelled = true;
    };
  }, [songId, song?.id]);

  if (!link || failed) return { status: "none" };
  if (song?.id !== link.songId) return { status: "loading", link };
  return { status: "ready", link, song };
}
