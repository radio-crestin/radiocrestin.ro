import type { IStation } from "@/models/Station";
import { SITE_URL } from "@/constants/constants";
import { getValidImageUrl, roPlural, stationThumb2x } from "@/utils";
import { CONTACT_COPY, CONTACT_PATHS } from "@/components/Contact/copy";
import { STATION_TITLE_SUFFIX } from "@/utils/songShare";

export const DEFAULT_SHARE_IMAGE = `${SITE_URL}/favicon/android-chrome-512x512.png`;

/**
 * The text of a JSON-LD <script>. JSON keeps "<" as it is, so a review or a station text with
 * "</script>" in it would close the tag and run what follows. \u003c reads as the same character.
 */
export const jsonLd = (schema: object) => JSON.stringify(schema).replace(/</g, "\\u003c");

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
          `Ascultă gratuit ${station.title} în direct. ${station.description}`,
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
  `Recenzii pentru ${title || "Radio Creștin"} – Părerile ascultătorilor | Radio Creștin`;

// /{slug}/reviews/ is a modal deep-link over the station page. It is noindexed
// (not just canonicalized) so it never competes with the station root in
// search: the root already ships the newest reviews in its static HTML + JSON-LD.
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
        ? `Vezi ce spun ascultătorii despre ${station.title}. Nota medie este ${average}/5 (${roPlural(count, "recenzie", "recenzii")}). Scrie și tu o recenzie.`
        : `Ascultă gratuit ${station?.title} în direct. Scrie prima recenzie pentru ${station?.title}.`,
    ),
    fullURL: `${SITE_URL}/${station?.slug}/reviews/`,
    noindex: true,
  };
};

export const SEO_DEFAULT = {
  title: "Radio Creștin | Ascultă radiouri creștine online gratuit",
  description:
    "Ascultă gratuit peste 60 de posturi de radio creștine pe RadioCrestin.ro. Alege un post și ascultă muzică, predici și emisiuni în direct.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/`,
};

export const SEO_404 = {
  title: "Nu am găsit postul de radio | Radio Creștin",
  description:
    "Nu am găsit postul pe care îl cauți. Încearcă alt nume sau alege din lista de peste 60 de posturi creștine gratuite de pe RadioCrestin.ro.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/`,
  noindex: true,
};

export const seoInternalErrorPage = {
  title: `A apărut o eroare neașteptată`,
};

export const SEO_STATISTICI = {
  title: "Statistici de audiență | Radio Creștin",
  description:
    "Vezi câți oameni ascultă acum posturile de radio creștine, cum s-a ascultat azi și ieri, oră cu oră, și care sunt cele mai difuzate melodii.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/statistici/`,
};

export const SEO_FAQ = {
  title: "Întrebări frecvente | Radio Creștin",
  description:
    "Află cum asculți Radio Creștin pe telefon sau în mașină, cum recomanzi un post de radio și ce poți face dacă un post nu pornește.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/intrebari-frecvente/`,
};

export const SEO_MUZICA_CRESTINA = {
  title: "Muzică creștină online – Ascultă gratuit | Radio Creștin",
  description:
    "Ascultă gratuit muzică de închinare, gospel și cântări vechi și noi. Zeci de posturi difuzează muzică creștină non-stop. Fără cont și fără reclame.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/muzica-crestina/`,
};

export const SEO_PREDICI = {
  title: "Predici creștine – Ascultă online | Radio Creștin",
  description:
    "Ascultă online predici creștine, mesaje biblice și emisiuni de învățătură și zidire sufletească, gratuit, la orice oră.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/predici/`,
};

export const SEO_RADIO_COPII = {
  title: "Radio creștin pentru copii – Ascultă gratuit online",
  description:
    "Alege un post de radio creștin pentru copii. Ascultă gratuit cântece, povestiri din Biblie și emisiuni pe înțelesul celor mici.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/radio-crestin-pentru-copii/`,
};

export const SEO_CHURCH_HUB = {
  title: "Church Hub | Proiectează gratuit versuri și versete la biserică",
  description:
    "Church Hub este o alternativă gratuită cu sursă deschisă la EasyWorship. Proiectează versete și peste 40.000 de cântări la biserică, pe Windows și macOS.",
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

export const SEO_STORY_FALLBACK = {
  title: "Poveste | Radio Creștin",
  description:
    "Vezi poveștile Radio Creștin aici sau în aplicația Radio Creștin: peste 60 de radiouri creștine online, gratuit.",
  imageUrl: DEFAULT_SHARE_IMAGE,
  fullURL: `${SITE_URL}/story/`,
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
