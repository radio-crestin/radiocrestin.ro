// The words around the form that depend on the page's data: its title, the hero's intro and the removal's texts.
// Shared by the server (the HTML's <title>) and the form.
import type { AgreementPage } from "@/services/agreement";
import { fill } from "@/components/Contact/copyText";
import { byCount, KIND_COPY, OWNER_COPY, stationCount } from "./copy";
import { isOwnerPage } from "./ownerFields";

/** The owner's name on its page; a single station's or producer's name otherwise. */
export const partyName = (page: AgreementPage) => (isOwnerPage(page) && page.owner?.name) || page.subject.title;

/** The placeholders an owner's texts use: {name}, {station} (its only one's) and {count}. */
export function ownerParams(page: AgreementPage): Record<string, string> {
  const stations = page.stations ?? [];
  return {
    name: partyName(page),
    station: stations[0]?.values.name || stations[0]?.title || partyName(page),
    count: stationCount(stations.length),
  };
}

/** "Actualizare date Aripi Spre Cer": the page's heading. */
export function pageHeading(page: AgreementPage): string {
  const kind = page.kind === "producer" ? "producer" : "station";
  return fill(isOwnerPage(page) ? OWNER_COPY.title : KIND_COPY[kind].title, { name: partyName(page) });
}

export const pageTitle = (page: AgreementPage) => `${pageHeading(page)} | Radio Creștin`;

/** One of the owner's texts for its number of stations, filled in. */
export const ownerText = (page: AgreementPage, texts: { one: string; many: string }, extra: Record<string, string> = {}) =>
  fill(byCount(texts, page.stations?.length ?? 1), { ...ownerParams(page), ...extra });
