import { fetchSharedSong, type SharedSong } from "@/utils/songShare";

const TIMEOUT_MS = 6000;

const getJson = async (url: string): Promise<unknown> => {
  const response = await fetch(url, { signal: AbortSignal.timeout(TIMEOUT_MS) });
  return response.ok ? response.json() : null;
};

/** The song `id` from the public API; null when it is unknown or unreachable. */
export const getSharedSong = async (id: number): Promise<SharedSong | null> => {
  try {
    return await fetchSharedSong(id, getJson);
  } catch {
    return null;
  }
};
