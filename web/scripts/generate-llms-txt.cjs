const fs = require("fs");
const path = require("path");

const fallbackData = require("../src/common/data/fallback-stations.json");

const SITE_URL = "https://www.radiocrestin.ro";
const API_URL = "https://api.radiocrestin.ro/api/v1/stations";

async function generateLlmsTxt() {
  console.log("Generating llms.txt...");

  let stations = [];

  try {
    const response = await fetch(API_URL, {
      signal: AbortSignal.timeout(5000),
    });

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const data = await response.json();
    // The stations the site shows, as isShownOnWeb (src/common/services/getStations.ts): the others have no page.
    stations = (data.data?.stations || []).filter((s) => !Array.isArray(s.platforms) || s.platforms.includes("web"));

    if (stations.length === 0) {
      throw new Error("Empty stations list from API");
    }

    console.log(`Found ${stations.length} stations from API`);
  } catch (err) {
    console.warn(`API unavailable (${err.message}), using fallback stations`);
    stations = fallbackData?.data?.stations || [];
    console.log(`Using ${stations.length} fallback stations`);
  }

  const stationEntries = stations
    .sort((a, b) => a.order - b.order)
    .map((station) => {
      const lines = [];
      lines.push(`### ${station.title}`);
      lines.push("");
      lines.push(`- [Ascultă ${station.title} în direct](${SITE_URL}/${station.slug}/)`);
      if (station.website) {
        lines.push(`- [Site-ul oficial al postului ${station.title}](${station.website})`);
      }
      if (station.description) {
        const desc = station.description.replace(/\r\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
        lines.push("");
        lines.push(desc);
      }
      return lines.join("\n");
    })
    .join("\n\n");

  const content = `# RadioCrestin.ro

> Ascultă gratuit posturi de radio creștine din România (${stations.length} în total). Găsești muzică creștină non-stop, predici și emisiuni în direct, în browser sau în aplicația mobilă. Nu ai nevoie de cont.

RadioCrestin.ro reunește cele mai importante posturi de radio creștine românești pentru ascultătorii din țară și din diaspora. Interfața și programele sunt în limba română.

Vezi câți oameni ascultă fiecare post și, dacă postul transmite aceste informații, titlul melodiei și numele artistului. Poți adăuga posturi la favorite, le poți da note, poți scrie recenzii și poți distribui posturile pe WhatsApp și pe rețelele sociale.

Ca să asculți, apasă pe un post din listă. Îl poți căuta după nume sau după melodia pe care o difuzează.

## Pagini principale

- [Radio creștin online – toate posturile](${SITE_URL}/): ascultă gratuit toate posturile de radio creștine românești, direct în browser
- [Muzică creștină online](${SITE_URL}/muzica-crestina/): muzică de închinare, gospel și cântări creștine vechi și noi, la orice oră
- [Predici creștine audio](${SITE_URL}/predici/): predici, învățătură biblică și emisiuni de zidire sufletească, online gratuit
- [Radio creștin pentru copii](${SITE_URL}/radio-crestin-pentru-copii/): cântece creștine și povestiri biblice pentru cei mici
- [Întrebări frecvente](${SITE_URL}/intrebari-frecvente/): răspunsuri despre ascultarea radioului creștin online
- [Descarcă aplicația Radio Creștin](${SITE_URL}/descarca-aplicatia-radio-crestin/): aplicația mobilă gratuită pentru Android și iOS
- [Church Hub](${SITE_URL}/church-hub/): program gratuit pentru proiectarea versurilor la biserică, o alternativă la EasyWorship
- [Contact](${SITE_URL}/contact/): trimite un mesaj echipei Radio Creștin, recomandă un post sau propune un anunț pentru aplicație și site

## Aplicația mobilă

Aplicația Radio Creștin este gratuită pe Android și iOS. Are o notă medie de 4,9 din 5 și peste 2.340 de recenzii. În mașină poți asculta prin Apple CarPlay.

- [Radio Creștin pe Google Play (Android)](https://play.google.com/store/apps/details?id=com.radiocrestin.radio_crestin)
- [Radio Creștin pe App Store (iOS)](https://apps.apple.com/ro/app/radio-crestin/id6451270471)

## Posturi de radio creștine disponibile (${stations.length})

${stationEntries}
`;

  const publicDir = path.join(__dirname, "..", "public");
  fs.writeFileSync(path.join(publicDir, "llms.txt"), content);

  console.log(`llms.txt generated with ${stations.length} stations`);
}

generateLlmsTxt().catch((err) => {
  console.error("Failed to generate llms.txt:", err);
  process.exit(1);
});
