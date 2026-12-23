import type { IStation } from "@/models/Station";
import { getStationsMetadata, type IStationMetadata } from "@/services/getStations";
import { romanianHour } from "./chart";

const HOUR = 3600;
// The API adds our own listeners to an answer about the last minute, and none
// to an older one: an hour is asked for only once it is older than that.
const SETTLED_AFTER = 90;

/** The listeners the stations' own servers reported at each hour; null where the API couldn't tell. */
export interface IDays {
  /** 25 values: from midnight to the next midnight. */
  yesterday: (number | null)[];
  /** From midnight to the last full hour. */
  today: (number | null)[];
}

const ROMANIAN_DATE = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Bucharest" });

/** The midnight in Romania that began the day of `moment`, or an earlier day (Unix seconds). */
export const romanianMidnight = (moment: Date, daysBack = 0): number => {
  const [year, month, day] = ROMANIAN_DATE.format(moment).split("-").map(Number);
  const utcMidnight = Date.UTC(year, month - 1, day - daysBack) / 1000;
  // Two hours ahead of UTC in winter, three in summer
  const winter = utcMidnight - 2 * HOUR;
  return romanianHour(new Date(winter * 1000)) === 0 ? winter : winter - HOUR;
};

/**
 * All the listeners in the stations' metadata of a past moment. The API keeps
 * about four days; for a station it no longer has then, it answers with what
 * plays now, a song that started after the moment asked for. Null when that
 * is most of them.
 */
export const listenersAt = (metadata: IStationMetadata[], moment: number): number | null => {
  const then = metadata.filter((station) => Date.parse(station.now_playing?.timestamp ?? "") <= moment * 1000);
  if (then.length <= metadata.length / 2) return null;
  return then.reduce(
    (total, { now_playing }) => total + ((now_playing as IStation["now_playing"] & { listeners?: number })?.listeners || 0),
    0,
  );
};

const asked = new Map<number, Promise<number | null>>();

/** Asked once per hour of the day: the past doesn't change (and the CDN keeps the answer). */
const askListenersAt = (moment: number): Promise<number | null> => {
  const known = asked.get(moment);
  if (known) return known;
  const answer = getStationsMetadata(undefined, moment).then((metadata) => metadata && listenersAt(metadata, moment));
  asked.set(moment, answer);
  answer.then((listeners) => listeners === null && asked.delete(moment));
  return answer;
};

/** Yesterday and today so far, hour by hour; null when the API gave nothing of yesterday. */
export const loadDays = async (now: Date): Promise<IDays | null> => {
  const settled = now.getTime() / 1000 - SETTLED_AFTER;
  const hoursFrom = (midnight: number) =>
    Promise.all(
      Array.from({ length: 24 }, (_, hour) => midnight + hour * HOUR)
        .filter((moment) => moment <= settled)
        .map(askListenersAt),
    );
  const [yesterday, today] = await Promise.all([
    hoursFrom(romanianMidnight(now, 1)),
    hoursFrom(romanianMidnight(now)),
  ]);
  if (yesterday.every((listeners) => listeners === null)) return null;
  return { yesterday: [...yesterday, today[0] ?? null], today };
};
