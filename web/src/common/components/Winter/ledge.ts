// The snow on top of one button or card: it builds up slowly, falls off when touched, and builds up again.

const STEP = 2;

export interface Crumb {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  age: number;
}

export class Ledge {
  readonly heights: Float32Array;
  readonly max: number;
  readonly crumbs: Crumb[] = [];
  private readonly limits: Float32Array;

  constructor(
    readonly width: number,
    height: number,
    readonly radius: number,
    private readonly seed = 0,
  ) {
    this.max = height > 120 ? 15 : 9;
    const n = Math.max(2, Math.round(width / STEP) + 1);
    this.heights = new Float32Array(n);
    // Never the same height everywhere, and thin where the corner curves away
    this.limits = Float32Array.from({ length: n }, (_, i) => {
      const x = i * STEP;
      const edge = Math.min(x, width - x);
      const corner = Math.min(
        1,
        Math.max(0, (edge - radius * 0.28) / (radius * 0.55 + 8)),
      );
      const waves =
        0.72 +
        0.17 * Math.sin(x * 0.031 + seed) +
        0.11 * Math.sin(x * 0.079 + seed * 2.3);
      return this.max * waves * corner ** 0.6;
    });
  }

  /** How far below the element's top the edge is at x: the rounded corners */
  edgeAt(x: number): number {
    const e = Math.min(x, this.width - x);
    if (e >= this.radius) return 0;
    return (
      this.radius -
      Math.sqrt(Math.max(0, this.radius ** 2 - (this.radius - e) ** 2))
    );
  }

  /** The top of the snow at x, from the element's top (up is negative) */
  surfaceAt(x: number): number {
    const i = Math.min(
      this.heights.length - 1,
      Math.max(0, Math.round(x / STEP)),
    );
    return this.edgeAt(x) - this.heights[i];
  }

  /** A flake of radius r lands at x and leaves a small soft heap */
  land(x: number, r: number): void {
    const middle = Math.round(x / STEP);
    const reach = Math.round(9 + r * 3);
    for (let k = -reach; k <= reach; k++) {
      const i = middle + k;
      if (i >= 0 && i < this.heights.length)
        this.add(i, 0.5 * r * (1 - (k / reach) ** 2) ** 2);
    }
  }

  /** Fine snow, everywhere at once */
  grow(px: number): void {
    for (let i = 0; i < this.heights.length; i++) this.add(i, px);
  }

  private add(i: number, px: number) {
    this.heights[i] = Math.min(this.limits[i], this.heights[i] + px);
  }

  /** Touched: most of the snow falls off in crumbs */
  shake(random: () => number = Math.random): void {
    for (let i = 0; i < this.heights.length; i++) {
      const h = this.heights[i];
      if (h > 0.8 && random() < 0.62) {
        const x = i * STEP;
        this.crumbs.push({
          x,
          y: this.edgeAt(x) - h * 0.6,
          vx: random() * 52 - 26,
          vy: random() * 54 - 46,
          r: 1.2 + random() * 2.4,
          age: 0,
        });
      }
      this.heights[i] = h * 0.12;
    }
  }

  static readonly CRUMB_LIFE = 1.1;

  /** Moves the falling crumbs and lets go of those that are gone */
  fall(dt: number): void {
    for (let i = this.crumbs.length; i--;) {
      const c = this.crumbs[i];
      c.age += dt;
      c.vy += 190 * dt;
      c.x += c.vx * dt;
      c.y += c.vy * dt;
      if (c.age >= Ledge.CRUMB_LIFE) this.crumbs.splice(i, 1);
    }
  }

  /** Draws the snow with the element's top left corner at 0,0 */
  draw(
    ctx: OffscreenCanvasRenderingContext2D,
    look: { snow: [string, string, string]; shadow: string },
  ): void {
    const h = this.heights;
    let from = 0;
    let to = h.length - 1;
    while (from < to && h[from] <= 0.4) from++;
    while (to > from && h[to] <= 0.4) to--;
    if (to > from) {
      const x = (i: number) => i * STEP;
      ctx.beginPath();
      ctx.moveTo(x(from), this.edgeAt(x(from)) + 1);
      for (let i = from; i <= to; i++)
        ctx.lineTo(x(i), this.edgeAt(x(i)) - h[i]);
      ctx.lineTo(x(to), this.edgeAt(x(to)) + 1);
      for (let i = to; i >= from; i--) {
        const hang =
          Math.min(3.4, h[i] * 0.34) *
          (0.55 + 0.45 * Math.sin(i * 0.16 + this.seed));
        ctx.lineTo(x(i), this.edgeAt(x(i)) + 1.5 + hang);
      }
      ctx.closePath();
      const fill = ctx.createLinearGradient(0, -this.max, 0, 5);
      look.snow.forEach((colour, i) => fill.addColorStop(i * 0.5, colour));
      ctx.save();
      ctx.shadowColor = look.shadow;
      ctx.shadowBlur = 5;
      ctx.shadowOffsetY = 2;
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.restore();
    }
    ctx.fillStyle = look.snow[0];
    for (const c of this.crumbs) {
      ctx.globalAlpha = 1 - c.age / Ledge.CRUMB_LIFE;
      ctx.beginPath();
      ctx.arc(c.x, c.y, c.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
}
