import { seatsIn, type CrowdId, type ICrowd, type IGathering } from "./gathering";

export interface IScene {
  gathering: IGathering;
  people: Map<CrowdId, ICrowd>;
  /** The people a moment ago, to move from; null when they are only gathering now. */
  before: Map<CrowdId, ICrowd> | null;
  /** 0-1: how far the move from `before`, or the gathering, has come. */
  progress: number;
  /** The station being read: the others step back. */
  read: CrowdId | null;
  colours: { ours: string; direct: string };
}

const FULL = 2 * Math.PI;
const easeOut = (t: number) => 1 - (1 - t) ** 3;

/** Draws everyone as a dot; the first rings, clockwise from the top, are ours. */
export const drawCrowds = (context: CanvasRenderingContext2D, scene: IScene) => {
  const { gathering, people, before, progress, read, colours } = scene;
  const dot = gathering.pitch * 0.345;
  const dots: Record<"ours" | "direct", Path2D[]> = { ours: [new Path2D(), new Path2D()], direct: [new Path2D(), new Path2D()] };

  for (const { id, x, y, rings } of gathering.places) {
    const now = people.get(id);
    const listeners = now?.listeners ?? 0;
    const seated = seatsIn(rings, listeners);
    const seatedBefore = before ? seatsIn(rings, before.get(id)?.listeners ?? 0) : seated;
    const aside = read !== null && read !== id ? 1 : 0;
    let place = 0;
    rings.forEach(({ radius }, ring) => {
      const to = seated[ring];
      const from = seatedBefore[ring];
      // Every other ring half a seat on, so people sit between those in front of them
      const angle = (seat: number, seats: number) => ((seat + (ring % 2) / 2) / Math.max(1, seats)) * FULL - Math.PI / 2;
      for (let seat = 0; seat < Math.max(to, from); seat++) {
        let size = 1;
        let distance = radius;
        let at = angle(seat, to);
        if (!before) {
          // Gathering: the first ring sits down first, everyone from a little further out
          const come = easeOut(Math.min(1, Math.max(0, progress * 1.7 - (ring / rings.length) * 0.7)));
          size = come;
          distance = radius + (1 - come) * 14;
        } else if (to !== from) {
          const moved = easeOut(progress);
          if (seat >= to) {
            size = 1 - moved;
            at = angle(seat, from);
          } else if (seat >= from) {
            size = moved;
          } else {
            at = angle(seat, from) + (at - angle(seat, from)) * moved;
          }
        }
        if (size > 0.02) {
          const isOurs = seat < to && place + seat < (now?.ours ?? 0);
          const path = dots[isOurs ? "ours" : "direct"][aside];
          const dotX = x + Math.cos(at) * distance;
          const dotY = y + Math.sin(at) * distance;
          path.moveTo(dotX + dot * size, dotY);
          path.arc(dotX, dotY, dot * size, 0, FULL);
        }
      }
      place += to;
    });
  }

  context.clearRect(0, 0, gathering.width, gathering.height);
  for (const aside of [1, 0]) {
    context.globalAlpha = aside ? 0.35 : 1;
    context.fillStyle = colours.direct;
    context.fill(dots.direct[aside]);
    context.fillStyle = colours.ours;
    context.fill(dots.ours[aside]);
  }
  context.globalAlpha = 1;
};
