// Where the people sit: every station's logo with its listeners in rings
// around it, one dot each, and the stations packed into one map. Only the
// geometry, apart from what draws it (CrowdMap.tsx).
import { roPlural } from "@/utils";

export type CrowdId = number | "rest";

/** The listeners of one station, or of the small ones together ("rest"). */
export interface ICrowd {
  id: CrowdId;
  name: string;
  listeners: number;
  /** Those of them on the website or in the app; they sit in the first rings. */
  ours: number;
}

export interface ILabel {
  lines: string[];
  fontSize: number;
  width: number;
  height: number;
}

export interface IPlace {
  id: CrowdId;
  x: number;
  y: number;
  logoRadius: number;
  /** The rings' radii, and how many dots each holds without crowding. */
  rings: { radius: number; capacity: number }[];
  /** Of the whole circle, the people included. */
  radius: number;
  label: ILabel | null;
}

export interface IGathering {
  width: number;
  height: number;
  /** From a dot's centre to the next one's. */
  pitch: number;
  places: IPlace[];
}

/** How many stations stand on their own, and how many of them have their name under them. */
export interface IDetail {
  stations: number;
  names: number;
}

const PITCH_MAX = 11.5;
const PITCH_MIN = 2.2;
const LOGO_RADIUS_MIN = 10;
const FEWEST_LISTENERS = 5;
/** Between two stations' dots or names: never less than GAP, about COMFORT once settled. */
const GAP = 8;
const COMFORT = 13;
const LABEL_OFFSET = 5;
const LINE_HEIGHT = 1.2;
/** Rings take this many more dots than their capacity before the map has to be arranged again. */
const SQUEEZE = 1.12;

const sum = (values: number[]) => values.reduce((total, n) => total + n, 0);

/** The stations that stand on their own, then the others as one crowd. */
export const chooseCrowds = (crowds: ICrowd[], stations: number): ICrowd[] => {
  const sorted = crowds.filter((crowd) => crowd.listeners > 0).sort((a, b) => b.listeners - a.listeners);
  const large = sorted.filter((crowd, i) => i < stations && crowd.listeners >= FEWEST_LISTENERS);
  const small = sorted.slice(large.length);
  // One small station needs no group
  return small.length < 2 ? sorted : [...large, restOf(small)];
};

/** The small stations as one crowd. */
export const restOf = (small: ICrowd[]): ICrowd => ({
  id: "rest",
  name: `alte ${roPlural(small.length, "post", "posturi")}`,
  listeners: sum(small.map((crowd) => crowd.listeners)),
  ours: sum(small.map((crowd) => crowd.ours)),
});

const capacityOf = (radius: number, pitch: number) => Math.floor((2 * Math.PI * radius) / (pitch * 0.97));

/** Rings for this many people; the logo gives a little, so that they come out nearly full. */
const ringsFor = (listeners: number, pitch: number) => {
  const ideal = Math.max(LOGO_RADIUS_MIN, pitch * (1.15 + 0.152 * Math.sqrt(listeners)));
  let best: { cost: number; logoRadius: number; rings: IPlace["rings"] } | null = null;
  for (let logoRadius = ideal * 0.88; logoRadius <= ideal * 1.25; logoRadius += ideal * 0.03) {
    const rings: IPlace["rings"] = [];
    let seats = 0;
    while (seats < listeners) {
      const radius = logoRadius + pitch * (0.9 + rings.length * 0.965);
      rings.push({ radius, capacity: capacityOf(radius, pitch) });
      seats += rings[rings.length - 1].capacity;
    }
    const cost = (Math.abs(logoRadius - ideal) / ideal) * 1.6 + (1 - listeners / seats) * (rings.length > 1 ? 3 : 0.8);
    if (!best || cost < best.cost) best = { cost, logoRadius, rings };
  }
  return best!;
};

/** How many people sit in each ring, spread so that all rings are as full. */
export const seatsIn = (rings: IPlace["rings"], listeners: number): number[] => {
  let people = listeners;
  let room = sum(rings.map((ring) => ring.capacity));
  return rings.map(({ capacity }) => {
    const seated = Math.round((people * capacity) / room);
    people -= seated;
    room -= capacity;
    return seated;
  });
};

const textWidth = (text: string, fontSize: number) => text.length * fontSize * 0.56;

/** The name and count under a station, in two lines when one would be much wider than its circle. */
const labelFor = ({ id, name, listeners }: ICrowd, radius: number, small: boolean): ILabel => {
  const fontSize = small ? 12 : listeners > 400 ? 17 : listeners > 100 ? 15 : 13.5;
  const count = ` ${listeners}`;
  const words = name.split(" ");
  const widest = (lines: string[]) =>
    Math.max(...lines.map((line, i) => textWidth(i === lines.length - 1 ? line + count : line, fontSize)));
  let lines = [name];
  // The small stations' group stays in one line: its name changes with how many they are
  if (id !== "rest" && words.length > 2 && widest(lines) > Math.max(2 * radius + 34, 104)) {
    for (let i = 1; i < words.length; i++) {
      const split = [words.slice(0, i).join(" "), words.slice(i).join(" ")];
      if (widest(split) < widest(lines)) lines = split;
    }
  }
  return { lines, fontSize, width: widest(lines) + 4, height: lines.length * fontSize * LINE_HEIGHT };
};

interface IBox {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

const labelBox = ({ x, y, radius, label }: IPlace): IBox | null =>
  label && {
    left: x - label.width / 2,
    right: x + label.width / 2,
    top: y + radius + LABEL_OFFSET,
    bottom: y + radius + LABEL_OFFSET + label.height,
  };

const boxToCircle = (box: IBox, { x, y, radius }: IPlace) =>
  Math.hypot(Math.max(box.left - x, 0, x - box.right), Math.max(box.top - y, 0, y - box.bottom)) - radius;

const boxToBox = (a: IBox, b: IBox) => {
  const dx = Math.max(a.left - b.right, b.left - a.right);
  const dy = Math.max(a.top - b.bottom, b.top - a.bottom);
  return dx > 0 && dy > 0 ? Math.hypot(dx, dy) : Math.max(dx, dy);
};

/** The free space between two stations, their names included; negative when they overlap. */
export const gapBetween = (a: IPlace, b: IPlace): number => {
  const circles = Math.hypot(a.x - b.x, a.y - b.y) - a.radius - b.radius;
  // Too far apart for their names to meet
  if (circles > 160) return circles;
  const boxA = labelBox(a);
  const boxB = labelBox(b);
  return Math.min(
    circles,
    boxA ? boxToCircle(boxA, b) : Infinity,
    boxB ? boxToCircle(boxB, a) : Infinity,
    boxA && boxB ? boxToBox(boxA, boxB) : Infinity,
  );
};

const boundsOf = (place: IPlace): IBox => {
  const { x, y, radius } = place;
  const box = labelBox(place);
  return {
    left: Math.min(x - radius, box?.left ?? Infinity),
    right: Math.max(x + radius, box?.right ?? -Infinity),
    top: y - radius,
    bottom: box?.bottom ?? y + radius,
  };
};

const isInside = (place: IPlace, width: number, height: number) => {
  const { left, right, top, bottom } = boundsOf(place);
  return left >= 0 && right <= width && top >= 0 && bottom <= height;
};

/** The same numbers each time (mulberry32), so the same listeners give the same map. */
const steadyRandom = () => {
  let state = 371;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
};

/** Whether the circles alone leave each other room: the quick answer for most spots. */
const circlesClear = (place: IPlace, other: IPlace) => {
  const dx = place.x - other.x;
  const dy = place.y - other.y;
  const apart = place.radius + other.radius + GAP;
  return dx * dx + dy * dy >= apart * apart;
};

/** Largest first, each at the free spot nearest to the middle; null when one finds none. */
const pack = (places: IPlace[], spots: { x: number; y: number }[], width: number, height: number) => {
  const placed: IPlace[] = [];
  for (const place of places) {
    const spot = spots.find(({ x, y }) => {
      place.x = x;
      place.y = y;
      return (
        placed.every((other) => circlesClear(place, other)) &&
        isInside(place, width, height) &&
        placed.every((other) => gapBetween(place, other) >= GAP)
      );
    });
    if (!spot) return null;
    placed.push(place);
  }
  return placed;
};

/** Small moves that even out the gaps and draw everything gently to the middle. */
const settle = (places: IPlace[], width: number, height: number) => {
  const random = steadyRandom();
  const ratio = width / height;
  const ROUNDS = 30;
  const tension = (place: IPlace) => {
    if (!isInside(place, width, height)) return Infinity;
    let total = Math.hypot((place.x - width / 2) / ratio, place.y - height / 2) * 0.5;
    for (const other of places) {
      if (other === place) continue;
      const gap = gapBetween(place, other);
      if (gap < GAP) return Infinity;
      if (gap < COMFORT) total += (COMFORT - gap) ** 2;
    }
    return total;
  };
  for (let round = 0; round < ROUNDS; round++) {
    const reach = 9 * (1 - round / ROUNDS) + 0.5;
    for (const place of places) {
      let { x, y } = place;
      let least = tension(place);
      for (let i = 0; i < 3; i++) {
        const angle = random() * 2 * Math.PI;
        const step = reach * random();
        place.x = x + Math.cos(angle) * step;
        place.y = y + Math.sin(angle) * step;
        const now = tension(place);
        if (now < least) {
          least = now;
          ({ x, y } = place);
        }
      }
      place.x = x;
      place.y = y;
    }
  }
  const bounds = places.map(boundsOf);
  const dx = (width - Math.max(...bounds.map((b) => b.right)) - Math.min(...bounds.map((b) => b.left))) / 2;
  const dy = (height - Math.max(...bounds.map((b) => b.bottom)) - Math.min(...bounds.map((b) => b.top))) / 2;
  for (const place of places) {
    place.x += dx;
    place.y += dy;
  }
};

/** Moves the stations apart until they reach the edges of the map. */
const spread = (places: IPlace[], width: number, height: number) => {
  const bounds = places.map(boundsOf);
  const stretch = (at: "x" | "y", size: number, from: "left" | "top", to: "right" | "bottom") => {
    const first = bounds.reduce((a, b) => (b[from] < a[from] ? b : a));
    const last = bounds.reduce((a, b) => (b[to] > a[to] ? b : a));
    const start = places[bounds.indexOf(first)][at];
    const end = places[bounds.indexOf(last)][at];
    const room = size - (last[to] - first[from]);
    const factor = end > start ? Math.max(1, 1 + room / (end - start)) : 1;
    for (const place of places) place[at] = start - first[from] + (place[at] - start) * factor;
  };
  stretch("x", width, "left", "right");
  stretch("y", height, "top", "bottom");
};

const isClear = (places: IPlace[], width: number, height: number) =>
  places.every(
    (place, i) => isInside(place, width, height) && places.slice(0, i).every((other) => gapBetween(place, other) >= GAP),
  );

/** The part of the space that stations and their names may take: more than this never packs. */
const FULLEST = 0.8;
/** How much larger the dots get at a time, while everyone still fits. */
const GROWTH = 1.03;

const arrangeWith = (
  crowds: ICrowd[],
  width: number,
  height: number,
  names: number,
  spots: { x: number; y: number }[],
): IGathering | null => {
  const named = new Set(crowds.slice(0, names).map((crowd) => crowd.id));
  // The small stations' crowd is large but not a large station: it goes nearer to the edge
  const weight = ({ id, listeners }: ICrowd) => listeners * (id === "rest" ? 0.4 : 1);
  const order = [...crowds].sort((a, b) => weight(b) - weight(a));

  const seat = (pitch: number, at?: IPlace[]) =>
    order.map((crowd, i): IPlace => {
      const { logoRadius, rings } = ringsFor(crowd.listeners, pitch);
      const radius = rings[rings.length - 1].radius + pitch * 0.36;
      const label = named.has(crowd.id) || crowd.id === "rest" ? labelFor(crowd, radius, width < 560) : null;
      return { id: crowd.id, x: at?.[i].x ?? 0, y: at?.[i].y ?? 0, logoRadius, rings, radius, label };
    });

  for (let pitch = PITCH_MAX; pitch >= PITCH_MIN; pitch *= 0.95) {
    let places = seat(pitch);
    const taken = sum(
      places.map(({ radius, label }) => Math.PI * (radius + GAP / 2) ** 2 + (label ? label.width * label.height : 0)),
    );
    if (taken > width * height * FULLEST || !pack(places, spots, width, height)) continue;
    settle(places, width, height);
    // Packed from the middle, they leave room at the edges: they move apart and grow into it
    for (let larger = pitch * GROWTH; larger <= PITCH_MAX; larger *= GROWTH) {
      const grown = seat(larger, places);
      spread(grown, width, height);
      settle(grown, width, height);
      if (!isClear(grown, width, height)) break;
      places = grown;
      pitch = larger;
    }
    return { width, height, pitch, places };
  }
  return null;
};

/**
 * The map of these listeners in this space, with dots as large as fit. A space
 * too small for all the stations asked for shows fewer on their own. Null
 * without listeners or space.
 */
export const arrange = (crowds: ICrowd[], width: number, height: number, detail: IDetail): IGathering | null => {
  if (width < 120 || height < 120) return null;
  const step = width < 560 ? 4 : 6;
  const spots: { x: number; y: number; far: number }[] = [];
  for (let x = step; x < width; x += step) {
    for (let y = step; y < height; y += step) {
      spots.push({ x, y, far: Math.hypot(((x - width / 2) * height) / width, y - height / 2) });
    }
  }
  spots.sort((a, b) => a.far - b.far);

  for (let { stations, names } = detail; stations >= 1; stations = Math.floor(stations / 2), names = Math.ceil(names / 2)) {
    const chosen = chooseCrowds(crowds, stations);
    const gathering = chosen.length ? arrangeWith(chosen, width, height, names, spots) : null;
    if (gathering) return gathering;
  }
  return null;
};

/**
 * Whether the people of now still fit in the map as it is arranged: stations
 * keep their places while they do, and the crowd of the small ones is whoever
 * has no place of their own.
 */
export const stillFits = (gathering: IGathering, people: Map<CrowdId, ICrowd>): boolean =>
  gathering.places.every(
    ({ id, rings }) => (people.get(id)?.listeners ?? 0) <= sum(rings.map((ring) => ring.capacity)) * SQUEEZE,
  );

/** The crowds of now at the places of the map. */
export const seatCrowds = (gathering: IGathering, crowds: ICrowd[]): Map<CrowdId, ICrowd> => {
  const standing = new Set(gathering.places.map((place) => place.id));
  const people = new Map<CrowdId, ICrowd>(
    crowds.filter((crowd) => standing.has(crowd.id)).map((crowd) => [crowd.id, crowd]),
  );
  const others = crowds.filter((crowd) => !standing.has(crowd.id) && crowd.listeners > 0);
  if (others.length) people.set("rest", restOf(others));
  return people;
};
