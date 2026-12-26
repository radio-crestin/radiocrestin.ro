// The site's Worker (`main` in wrangler.jsonc). The site is static assets; this runs only for
// the paths in `run_worker_first`: a shared song's link, `/<station-slug>/melodie/<song-id>/`,
// answered here, and the pages Astro renders on the Worker (the old update links), passed on to it.
// A song's link serves the station's page with the song's title, description and
// artwork in its Open Graph and Twitter tags, so a shared link previews as
// the song, and puts the song in the page for SharedSong to show at once.
// Without the song (unknown id, API down) the station's page goes out as is,
// and the page asks the API itself.

import { handle as astroPage } from "@astrojs/cloudflare/handler";
import {
  fetchSharedSong,
  parseSongPath,
  songPageData,
  songPath,
  songShareDescription,
  songShareTitle,
  stationTitleFromPageTitle,
  SONG_DATA_ELEMENT_ID,
  type SharedSong,
} from "../src/common/utils/songShare";

type AstroPage = typeof astroPage;
type Env = Parameters<AstroPage>[1] & {
  ASSETS: { fetch: (request: Request) => Promise<Response> };
};

// The Workers runtime's streaming HTML rewriter, with the parts used here
interface RewriterElement {
  setAttribute(name: string, value: string): void;
  remove(): void;
  append(content: string, options?: { html: boolean }): void;
}
interface RewriterText {
  text: string;
  lastInTextNode: boolean;
  remove(): void;
  replace(content: string): void;
}
declare class HTMLRewriter {
  on(
    selector: string,
    handlers: { element?: (el: RewriterElement) => void; text?: (text: RewriterText) => void },
  ): HTMLRewriter;
  transform(response: Response): Response;
}

const SONG_TIMEOUT_MS = 2500;
const SONG_CACHE_SECONDS = 24 * 60 * 60;

export default {
  async fetch(request: Request, env: Env, context: Parameters<AstroPage>[2]): Promise<Response> {
    const url = new URL(request.url);
    const link = parseSongPath(url.pathname);
    if (!link) return (await astroPage(request, env, context)) as Response;

    const canonicalPath = songPath(link);
    if (url.pathname !== canonicalPath) {
      return Response.redirect(`${url.origin}${canonicalPath}${url.search}`, 308);
    }

    const page = await env.ASSETS.fetch(
      new Request(new URL(`/${link.stationSlug}/`, url), { headers: request.headers }),
    );
    if (!page.ok) return page;

    const song = await fetchSong(link.songId);
    return song ? withSong(page, song, url.toString()) : page;
  },
};

async function fetchSong(id: number): Promise<SharedSong | null> {
  try {
    return await fetchSharedSong(id, getJson);
  } catch {
    return null;
  }
}

async function getJson(url: string): Promise<unknown> {
  const response = await fetch(url, {
    signal: AbortSignal.timeout(SONG_TIMEOUT_MS),
    // Songs don't change: the edge keeps the answer for a day
    cf: { cacheTtl: SONG_CACHE_SECONDS, cacheEverything: true },
  } as RequestInit);
  return response.ok ? response.json() : null;
}

/** The station's page, previewing as `song`. */
function withSong(page: Response, song: SharedSong, pageUrl: string): Response {
  // <title> comes first in the head: its text names the station the later
  // tags need
  let pageTitle = "";
  let stationTitle = "";
  const title = () => songShareTitle(song, stationTitle);
  const description = () => songShareDescription(stationTitle);
  const setContent = (value: () => string) => ({
    element: (el: RewriterElement) => el.setAttribute("content", value()),
  });
  const artwork = song.artworkUrl;

  let rewriter = new HTMLRewriter()
    .on("title", {
      text: (chunk) => {
        pageTitle += chunk.text;
        if (!chunk.lastInTextNode) {
          chunk.remove();
          return;
        }
        stationTitle = stationTitleFromPageTitle(decodeEntities(pageTitle));
        // As text: the runtime escapes it
        chunk.replace(title());
      },
    })
    .on('meta[property="og:title"]', setContent(title))
    .on('meta[name="twitter:title"]', setContent(title))
    .on('meta[name="description"]', setContent(description))
    .on('meta[property="og:description"]', setContent(description))
    .on('meta[name="twitter:description"]', setContent(description))
    .on('meta[property="og:url"]', setContent(() => pageUrl))
    .on('meta[name="twitter:url"]', setContent(() => pageUrl))
    .on("head", {
      element: (el) =>
        el.append(
          `<script type="application/json" id="${SONG_DATA_ELEMENT_ID}">${songPageData(song)}</script>`,
          { html: true },
        ),
    });

  if (artwork) {
    rewriter = rewriter
      .on('meta[property="og:image"]', setContent(() => artwork))
      .on('meta[name="twitter:image"]', setContent(() => artwork))
      // The station logo's size; the artwork's is not known
      .on('meta[property="og:image:width"]', { element: (el) => el.remove() })
      .on('meta[property="og:image:height"]', { element: (el) => el.remove() });
  }

  const response = rewriter.transform(page);
  const headers = new Headers(response.headers);
  headers.set("Cache-Control", "public, max-age=300");
  // They describe the station's page, not this one
  headers.delete("ETag");
  headers.delete("Content-Length");
  return new Response(response.body, { status: 200, headers });
}

function decodeEntities(text: string) {
  return text
    .replace(/&#(\d+);/g, (_, code) => String.fromCharCode(Number(code)))
    .replace(/&#x([0-9a-f]+);/gi, (_, code) => String.fromCharCode(parseInt(code, 16)))
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
}
