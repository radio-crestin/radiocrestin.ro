import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchSharedSong,
  parseSongLink,
  parseSongPath,
  songFromPageData,
  songFromResponse,
  songPageData,
  songPath,
  songQueryUrl,
  songShareTitle,
  songYoutubeLink,
  stationTitleFromPageTitle,
  youtubeSearchUrl,
  youtubeVideoUrl,
  type SharedSong,
} from "./songShare";
import { stationTitle } from "./seo";
import { appLink, platformOf } from "./appLink";

const song: SharedSong = {
  id: 12345,
  name: "Chiar dacă munții",
  artist: "Diana Scridon",
  artworkUrl: "https://cdn/x.webp",
  youtubeUrl: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
};

describe("parseSongPath", () => {
  it("reads the station and the song, with or without the trailing slash", () => {
    expect(parseSongPath("/radio-gosen/melodie/12345/")).toEqual({ stationSlug: "radio-gosen", songId: 12345 });
    expect(parseSongPath("/radio-gosen/melodie/12345")).toEqual({ stationSlug: "radio-gosen", songId: 12345 });
  });

  it("takes no other path", () => {
    for (const path of [
      "/radio-gosen/",
      "/radio-gosen/melodie/",
      "/radio-gosen/melodie/0/",
      "/radio-gosen/melodie/12a/",
      "/radio-gosen/melodie/1/extra/",
      "/radio-gosen/recent-songs/",
      "/a%20b/melodie/1/",
    ]) {
      expect(parseSongPath(path)).toBeNull();
    }
  });

  it("is the inverse of songPath", () => {
    const link = { stationSlug: "rve-timisoara", songId: 7 };
    expect(parseSongPath(songPath(link))).toEqual(link);
  });
});

describe("parseSongLink", () => {
  it("also takes ?song= on the station's own page", () => {
    expect(parseSongLink("/radio-gosen/", "?song=42&ref=share")).toEqual({ stationSlug: "radio-gosen", songId: 42 });
    expect(parseSongLink("/radio-gosen/", "?ref=share")).toBeNull();
    expect(parseSongLink("/", "?song=42")).toBeNull();
    expect(parseSongLink("/radio-gosen/reviews/", "?song=42")).toBeNull();
  });
});

describe("youtubeSearchUrl", () => {
  it("searches for title and artist, like the apps", () => {
    expect(youtubeSearchUrl("Chiar dacă munții", "Diana Scridon")).toBe(
      "https://www.youtube.com/results?search_query=Chiar%20dac%C4%83%20mun%C8%9Bii%20Diana%20Scridon",
    );
    expect(youtubeSearchUrl("Aleluia", "")).toBe("https://www.youtube.com/results?search_query=Aleluia");
  });
});

describe("songYoutubeLink", () => {
  it("opens the song's own video when the API sends one", () => {
    expect(songYoutubeLink("Aleluia", "Grup", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")).toEqual({
      url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
      isVideo: true,
    });
  });

  it("searches without one, or for a link that does not go to YouTube over https", () => {
    const search = { url: youtubeSearchUrl("Aleluia", "Grup"), isVideo: false };
    expect(songYoutubeLink("Aleluia", "Grup")).toEqual(search);
    expect(songYoutubeLink("Aleluia", "Grup", null)).toEqual(search);
    expect(songYoutubeLink("Aleluia", "Grup", "")).toEqual(search);
    expect(songYoutubeLink("Aleluia", "Grup", "http://www.youtube.com/watch?v=dQw4w9WgXcQ")).toEqual(search);
    expect(songYoutubeLink("Aleluia", "Grup", "https://youtube.com.evil.example/watch?v=x")).toEqual(search);
    expect(songYoutubeLink("Aleluia", "Grup", "javascript:alert(1)")).toEqual(search);
  });

  it("takes YouTube's other hosts", () => {
    expect(youtubeVideoUrl("https://youtu.be/dQw4w9WgXcQ")).toBe("https://youtu.be/dQw4w9WgXcQ");
    expect(youtubeVideoUrl("https://music.youtube.com/watch?v=dQw4w9WgXcQ")).not.toBeNull();
    expect(youtubeVideoUrl(42)).toBeNull();
  });
});

describe("songShareTitle", () => {
  it("names the song, its artist and the station", () => {
    expect(songShareTitle(song, "Radio Gosen")).toBe("Chiar dacă munții – Diana Scridon pe Radio Gosen");
    expect(songShareTitle({ ...song, artist: "" }, "Radio Gosen")).toBe("Chiar dacă munții pe Radio Gosen");
    expect(songShareTitle(song, "")).toBe("Chiar dacă munții – Diana Scridon");
  });
});

describe("stationTitleFromPageTitle", () => {
  it("reads back the station's name from its page title", () => {
    expect(stationTitleFromPageTitle(stationTitle("Radio Gosen"))).toBe("Radio Gosen");
    expect(stationTitleFromPageTitle("Întrebări frecvente | Radio Creștin")).toBe("");
  });
});

describe("song data", () => {
  it("reads a songs_by_pk answer, the artist's picture standing in for missing artwork", () => {
    const body = {
      data: {
        songs_by_pk: { id: 5, name: " Aleluia ", thumbnail_url: null, artist: { name: "Grup", thumbnail_url: "https://a.webp" } },
      },
    };
    expect(songFromResponse(body)).toEqual({
      id: 5,
      name: "Aleluia",
      artist: "Grup",
      artworkUrl: "https://a.webp",
      youtubeUrl: null,
    });
  });

  it("keeps the song's YouTube video, only when it is a YouTube link", () => {
    const answer = (youtube_url: unknown) => ({
      data: { songs_by_pk: { id: 5, name: "Aleluia", thumbnail_url: null, artist: null, youtube_url } },
    });
    expect(songFromResponse(answer("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))?.youtubeUrl).toBe(
      "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    );
    expect(songFromResponse(answer("https://evil.example/watch?v=x"))?.youtubeUrl).toBeNull();
  });

  it("has no song for an unknown id or a nameless song", () => {
    expect(songFromResponse({ data: { songs_by_pk: null } })).toBeNull();
    expect(songFromResponse({ data: { songs_by_pk: { id: 5, name: "" } } })).toBeNull();
    expect(songFromResponse({ errors: [{ message: "x" }] })).toBeNull();
  });

  it("round-trips the Worker's page data, which cannot close its script element", () => {
    const tricky = { ...song, name: "</script><b>" };
    const json = songPageData(tricky);
    expect(json).not.toContain("</script>");
    expect(songFromPageData(json, tricky.id)).toEqual(tricky);
    expect(songFromPageData(json, 999)).toBeNull();
    expect(songFromPageData("{", 1)).toBeNull();
  });

  it("asks the API for one song by id", () => {
    expect(decodeURIComponent(songQueryUrl(12))).toContain("songs_by_pk(id: 12)");
    expect(decodeURIComponent(songQueryUrl(12))).toContain("youtube_url");
    expect(decodeURIComponent(songQueryUrl(12, false))).not.toContain("youtube_url");
  });
});

describe("fetchSharedSong", () => {
  const found = { data: { songs_by_pk: { id: 5, name: "Aleluia", artist: null, youtube_url: null } } };
  // What the API answered before it had the field
  const unknownField = {
    data: null,
    errors: [{ message: "Cannot query field 'youtube_url' on type 'SongType'." }],
  };
  const fakeApi = (...answers: unknown[]) => {
    const urls: string[] = [];
    const getJson = async (url: string) => {
      urls.push(decodeURIComponent(url));
      return answers[urls.length - 1];
    };
    return { urls, getJson };
  };

  it("asks once when the API knows youtube_url", async () => {
    const api = fakeApi(found);
    expect((await fetchSharedSong(5, api.getJson))?.name).toBe("Aleluia");
    expect(api.urls).toHaveLength(1);
    expect(api.urls[0]).toContain("youtube_url");
  });

  it("asks again without youtube_url when the API does not know it", async () => {
    const api = fakeApi(unknownField, found);
    expect(await fetchSharedSong(5, api.getJson)).toMatchObject({ id: 5, youtubeUrl: null });
    expect(api.urls).toHaveLength(2);
    expect(api.urls[1]).not.toContain("youtube_url");
  });

  it("does not ask again for any other answer", async () => {
    const api = fakeApi({ errors: [{ message: "boom" }] });
    expect(await fetchSharedSong(5, api.getJson)).toBeNull();
    expect(api.urls).toHaveLength(1);
    const unreachable = fakeApi(null);
    expect(await fetchSharedSong(5, unreachable.getJson)).toBeNull();
    expect(unreachable.urls).toHaveLength(1);
  });

  describe("the API it asks", () => {
    afterEach(() => {
      vi.unstubAllEnvs();
      vi.resetModules();
    });

    it("is production's, unless PUBLIC_GRAPHQL_URL names a local one", async () => {
      const api = fakeApi(found, found);
      await fetchSharedSong(5, api.getJson);
      vi.stubEnv("PUBLIC_GRAPHQL_URL", "http://127.0.0.1:3006/v1/graphql");
      vi.resetModules();
      await (await import("./songShare")).fetchSharedSong(5, api.getJson);
      expect(api.urls[0]).toMatch(/^https:\/\/api\.radiocrestin\.ro\/v1\/graphql\?/);
      expect(api.urls[1]).toMatch(/^http:\/\/127\.0\.0\.1:3006\/v1\/graphql\?/);
    });
  });
});

describe("appLink", () => {
  it("opens the app on the station, with the store as the fallback", () => {
    const android = appLink("radio-gosen", "android");
    expect(android.href).toMatch(/^intent:\/\/radio-gosen#Intent;scheme=radiocrestin;package=com\.radiocrestin\.radio_crestin;/);
    expect(android.href).toContain("S.browser_fallback_url=https%3A%2F%2Fplay.google.com");
    expect(android.storeFallback).toBeNull();

    const ios = appLink("radio-gosen", "ios");
    expect(ios.href).toBe("radiocrestin://radio-gosen");
    expect(ios.storeFallback).toContain("apps.apple.com");

    expect(appLink("radio-gosen", "other").href).toBe("/descarca-aplicatia-radio-crestin/");
  });

  it("tells the phones apart, iPadOS included", () => {
    expect(platformOf("Mozilla/5.0 (Linux; Android 14)")).toBe("android");
    expect(platformOf("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)")).toBe("ios");
    expect(platformOf("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5)).toBe("ios");
    expect(platformOf("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0)).toBe("other");
  });
});
