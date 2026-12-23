import { describe, expect, it } from "vitest";
import {
  arrange,
  chooseCrowds,
  gapBetween,
  seatCrowds,
  seatsIn,
  stillFits,
  type ICrowd,
  type IGathering,
} from "./gathering";

const crowd = (id: number, listeners: number, ours = 0): ICrowd => ({ id, name: `Radio Post ${id}`, listeners, ours });
// An evening's listeners, a night's and a crowded one's
const EVENING = [494, 143, 92, 77, 60, 58, 57, 44, 28, 25, 25, 20, 20, 19, 18, 18, 17, 16, 15, 15, 14, 13, 13, 12, 12, 11, 10, 10, 9, 9, 8, 8, 8, 7, 7, 6, 6, 6, 6, 5, 5, 4, 4, 4, 4, 3, 3, 3, 3, 3, 3, 2, 2, 2, 2, 1, 1, 1, 1, 1];
const crowdsOf = (listeners: number[], times = 1) =>
  listeners.map((n, i) => crowd(i, Math.max(1, Math.round(n * times)), Math.floor((n * times) / 5)));
const COMPUTER = { stations: 38, names: 11 };
const total = (crowds: ICrowd[]) => crowds.reduce((sum, { listeners }) => sum + listeners, 0);
const sumOf = (numbers: number[]) => numbers.reduce((sum, n) => sum + n, 0);

const smallestGap = ({ places }: IGathering) =>
  Math.min(...places.flatMap((a, i) => places.slice(0, i).map((b) => gapBetween(a, b))));

describe("chooseCrowds", () => {
  it("keeps the large stations and gathers the others, losing nobody", () => {
    const chosen = chooseCrowds(crowdsOf(EVENING), 38);
    expect(chosen).toHaveLength(39);
    expect(chosen.at(-1)).toMatchObject({ id: "rest", name: "alte 22 de posturi" });
    expect(total(chosen)).toBe(sumOf(EVENING));
  });

  it("agrees the group's name, and makes none for one station", () => {
    expect(chooseCrowds([crowd(1, 50), crowd(2, 3), crowd(3, 1)], 38).at(-1)!.name).toBe("alte 2 posturi");
    expect(chooseCrowds([crowd(1, 50), crowd(2, 3)], 38).map(({ id }) => id)).toEqual([1, 2]);
  });
});

describe("seatsIn", () => {
  it("seats everyone, whatever the number", () => {
    const rings = [{ radius: 30, capacity: 18 }, { radius: 40, capacity: 25 }, { radius: 50, capacity: 31 }];
    for (const people of [0, 1, 7, 40, 74, 80]) expect(sumOf(seatsIn(rings, people))).toBe(people);
  });
});

describe("arrange", () => {
  it("keeps the small stations' name in one line, as it is drawn", () => {
    const { places } = arrange(crowdsOf(EVENING), 840, 590, COMPUTER)!;
    expect(places.find(({ id }) => id === "rest")!.label!.lines).toEqual(["alte 22 de posturi"]);
  });

  it.each([
    ["a computer in the evening", 840, 590, 38, 11, 1],
    ["a computer at night", 840, 590, 38, 11, 0.4],
    ["a computer on a crowded day", 840, 590, 38, 11, 3],
    ["a small window", 600, 590, 38, 11, 1],
    ["a phone", 350, 480, 22, 4, 1],
    ["a small phone on a crowded day", 280, 480, 22, 4, 3],
  ])("finds everyone a place on %s", (_, width, height, stations, names, times) => {
    const crowds = crowdsOf(EVENING, times);
    const gathering = arrange(crowds, width, height, { stations, names })!;

    expect(total([...seatCrowds(gathering, crowds).values()])).toBe(total(crowds));
    expect(smallestGap(gathering)).toBeGreaterThanOrEqual(7.99);
    for (const { x, y, radius } of gathering.places) {
      expect(x - radius).toBeGreaterThanOrEqual(-0.01);
      expect(x + radius).toBeLessThanOrEqual(width + 0.01);
      expect(y - radius).toBeGreaterThanOrEqual(-0.01);
      expect(y + radius).toBeLessThanOrEqual(height + 0.01);
    }
    expect(stillFits(gathering, seatCrowds(gathering, crowds))).toBe(true);
  });

  it("gives the same map for the same listeners", () => {
    const again = () => arrange(crowdsOf(EVENING), 840, 590, COMPUTER);
    expect(again()).toEqual(again());
  });

  it("has nothing to show without listeners or space", () => {
    expect(arrange([crowd(1, 0)], 840, 590, COMPUTER)).toBeNull();
    expect(arrange(crowdsOf(EVENING), 60, 590, COMPUTER)).toBeNull();
  });
});

describe("a map while the listeners change", () => {
  const gathering = arrange(crowdsOf(EVENING), 840, 590, COMPUTER)!;

  it("keeps everyone counted: a station without a place joins the group", () => {
    const people = seatCrowds(gathering, [...crowdsOf(EVENING), crowd(99, 7, 2)]);
    expect(total([...people.values()])).toBe(sumOf(EVENING) + 7);
    expect(people.get("rest")!.name).toBe("alte 23 de posturi");
  });

  it("stands for a few more listeners, not for twice as many", () => {
    const more = EVENING.map((n, i) => (i === 0 ? n + 5 : n));
    expect(stillFits(gathering, seatCrowds(gathering, crowdsOf(more)))).toBe(true);
    expect(stillFits(gathering, seatCrowds(gathering, crowdsOf(EVENING, 2)))).toBe(false);
  });
});
