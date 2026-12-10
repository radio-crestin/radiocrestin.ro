import type { IStation } from "@/models/Station";
import { SITE_URL } from "@/constants/constants";
import { getValidImageUrl, stationThumb2x } from "@/utils";
import { CONTACT_COPY, CONTACT_PATHS } from "@/components/Contact/copy";
import { STATION_TITLE_SUFFIX } from "@/utils/songShare";

export const DEFAULT_SHARE_IMAGE = `${SITE_URL}/favicon/android-chrome-512x512.png`;

const absoluteImageUrl = (path: string) => {
  if (path.startsWith("http")) return path;
  return `${SITE_URL}${path}`;
};

// Meta descriptions must be a single line and fit in a SERP snippet;
// station descriptions arrive as multi-paragraph text with raw \r\n.
// Truncation prefers a complete sentence, then a clause boundary — Google
// discards descriptions that end mid-clause ("…relevant care își propune să…")
// and substitutes its own snippet.
export const metaDescription = (text: string, maxLength = 155) => {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= maxLength) return clean;
  // +1 so a boundary sitting exactly on the limit still has its trailing space.
  const head = clean.slice(0, maxLength + 1);
  // The required trailing space keeps decimals ("92.2 MHz") from matching.
  const sentenceEnd = Math.max(
    head.lastIndexOf(". "),
    head.lastIndexOf("! "),
    head.lastIndexOf("? "),
  );
  // 80-char floor: a lone lead-in ("Ascultă X live online, gratuit.") is too
  // thin for a snippet, so keep looking for a later break instead.
  if (sentenceEnd + 1 >= 80) return clean.slice(0, sentenceEnd + 1);
  const clauseEnd = Math.max(
    head.lastIndexOf(", "),
    head.lastIndexOf("; "),
    head.lastIndexOf(": "),
  );
  if (clauseEnd >= 110) return `${clean.slice(0, clauseEnd)}…`;
  const cut = clean.slice(0, maxLength - 1);
  return `${cut.slice(0, cut.lastIndexOf(" "))}…`;
};

// Single source of truth for the station title pattern — used by the SSR
// head (seoStation) and the client-side document.title update (RadioApp,
// CategoryApp). "Live" sits next to the station name because that is the
// query shape ("rve suceava live") and gets the exact phrase bolded in SERPs.
export const stationTitle = (title?: string | null) =>
  `${title || "Radio Creștin"}${STATION_TITLE_SUFFIX}`;

export const seoStation = (station: IStation) => {
  return {
    title: stationTitle(station?.title),
    description: station?.description
      ? metaDescription(
          `Ascultă ${station.title} live online, gratuit. ${station.description}`,
        )
      : SEO_DEFAULT.description,
    // Share scrapers want ≥400px — use the 512px thumbnail companion.
    imageUrl: absoluteImageUrl(
      stationThumb2x(station?.thumbnail_url) ??
        getValidImageUrl(
          station?.thumbnail_url,
          "/favicon/android-chrome-512x512.png",
        ),
    ),
    fullURL: station?.slug
      ? `${SITE_URL}/${station.slug}/`
      : SEO_DEFAULT.fullURL,
  };
};

export const stationReviewsTitle = (title?: string | null) =>
  `Recenzii ${title || "Radio Creștin"} – Părerile Ascultătorilor | Radio Creștin`;

// /{slug}/reviews/ is a modal deep-link over the station page. It is noindexed
// (not just canonicalized) so it never competes with the station root in
// search: the root already ships every review in its static HTML + JSON-LD.
// Its own title/description still matter for the browser tab and link shares.
export const seoStationReviews = (station: IStation) => {
  const count = station?.reviews_stats?.number_of_reviews ?? 0;
  const average = (station?.reviews_stats?.average_rating ?? 0)
    .toFixed(1)
    .replace(".", ",");
  return {
    ...seoStation(station),
    title: stationReviewsTitle(station?.title),
    description: metaDescription(
      count > 0
        ? `Citește ce spun ascultătorii despre ${station.title}: notă medie ${average}/5 (${count === 1 ? "o recenzie" : `${count} recenzii`}). Lasă și tu o recenzie!`
        : `Citește recenziile ascultătorilor pentru ${station?.title} și lasă și tu o recenzie. Ascultă ${station?.title} live online, gratuit.`,
    ),
    fullURL: `${SITE_URL}/${station?.slug}/reviews/`,
    noindex: true,
  };
};

export const SEO_DEFAULT = {
  title: "Radio Creștin | Ascultă Radiouri Creștine Online Gratuit",
  description:
    "Ascultă peste 60 de radiouri creștine online gratuit pe RadioCrestin.ro. Muzică creștină, predici, emisiuni live - toate la un click distanță!",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/`,
};

export const SEO_404 = {
  title: "Stația nu a fost găsită | Radio Creștin",
  description:
    "Stația radio căutată nu a fost găsită. Descoperă peste 60 de radiouri creștine online gratuit pe RadioCrestin.ro.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/`,
  noindex: true,
};

export const seoInternalErrorPage = {
  title: `A apărut o eroare neașteptată`,
};

export const SEO_STATISTICI = {
  title: "Statistici Ascultători Radiouri Creștine | Radio Creștin",
  description:
    "Vezi câți ascultători au radiourile creștine în timp real. Statistici live pentru toate stațiile radio creștine de pe RadioCrestin.ro.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/statistici/`,
};

export const SEO_FAQ = {
  title: "Întrebări Frecvente (FAQ) | Radio Creștin",
  description:
    "Răspunsuri la cele mai frecvente întrebări despre Radio Creștin. Află cum să asculți radiouri creștine online, cum să adaugi o stație și multe altele.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/intrebari-frecvente/`,
};

export const SEO_MUZICA_CRESTINA = {
  title: "Muzică Creștină Online – Ascultă Gratuit | Radio Creștin",
  description:
    "Ascultă muzică creștină online gratuit: worship, cântări vechi, gospel și muzică nouă, non-stop, pe zeci de radiouri creștine. Fără cont, fără reclame.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/muzica-crestina/`,
};

export const SEO_PREDICI = {
  title: "Predici Creștine Audio – Ascultă Online | Radio Creștin",
  description:
    "Ascultă predici creștine audio online: mesaje biblice, învățătură și emisiuni de zidire sufletească, non-stop, gratuit, pe radiourile creștine cu predici.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/predici/`,
};

export const SEO_RADIO_COPII = {
  title: "Radio Creștin pentru Copii – Ascultă Online Gratuit",
  description:
    "Radio creștin pentru copii: cântecele creștine, povestiri biblice și emisiuni pentru cei mici. Ascultă online gratuit stațiile creștine pentru copii.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/radio-crestin-pentru-copii/`,
};

export const SEO_CHURCH_HUB = {
  title: "Church Hub: Program Gratuit de Proiecție Versuri la Biserică",
  description:
    "Church Hub: program gratuit de proiecție versuri și versete pentru biserică — alternativă open-source la EasyWorship. 40.000+ cântări. Windows/macOS.",
  imageUrl: `${SITE_URL}/images/church-hub/control-room.png`,
  fullURL: `${SITE_URL}/church-hub/`,
};

const contactSeo = (page: keyof typeof CONTACT_PATHS) => ({
  title: CONTACT_COPY[page].seoTitle,
  description: CONTACT_COPY[page].seoDescription,
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}${CONTACT_PATHS[page]}`,
});

export const SEO_CONTACT = {
  hub: contactSeo("hub"),
  general: contactSeo("general"),
  feedback: contactSeo("feedback"),
  report: contactSeo("report"),
  station: contactSeo("station"),
  announcement: contactSeo("announcement"),
};

// A station's secret agreement page: kept out of search engines.
export const SEO_STATION_UPDATE = {
  title: "Actualizare date stație | Radio Creștin",
  description: "Verificați și actualizați datele stației din Radio Creștin.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/actualizare-radio/`,
  noindex: true,
};

export const SEO_PRODUCER_UPDATE = {
  title: "Actualizare date producător | Radio Creștin",
  description: "Verificați și actualizați datele pentru muzica la cerere din Radio Creștin.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/actualizare-producator/`,
  noindex: true,
};

export const SEO_STATION_TERMS = {
  title: "Termenii pentru stații | Radio Creștin",
  description:
    "Termenii în care Radio Creștin include și redă stațiile de radio: drepturile stației, permisiunea acordată, răspunderea și retragerea acordului.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/termeni-statii/`,
};

export const SEO_PRODUCER_TERMS = {
  title: "Termenii pentru producători | Radio Creștin",
  description:
    "Termenii în care Radio Creștin include melodiile producătorilor în muzica la cerere: drepturile producătorului, permisiunea acordată, răspunderea și retragerea acordului.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/termeni-producatori/`,
};
