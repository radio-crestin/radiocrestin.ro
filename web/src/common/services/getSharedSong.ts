import { songFromResponse, songQueryUrl, type SharedSong } from "@/utils/songShare";

const TIMEOUT_MS = 6000;

/** The song `id` from the public API; null when it is unknown or unreachable. */
export const getSharedSong = async (id: number): Promise<SharedSong | null> => {
  try {
    const response = await fetch(songQueryUrl(id), { signal: AbortSignal.timeout(TIMEOUT_MS) });
    if (!response.ok) return null;
    return songFromResponse(await response.json());
  } catch {
    return null;
  }
};
