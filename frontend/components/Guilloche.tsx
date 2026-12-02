import type { JSX } from "react";

const CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const CACHE_LIMIT = 512;

interface SealGeometry {
  code: string;
  rings: string[];
  ticksPath: string;
}

const sealCache = new Map<string, SealGeometry>();

function sealInputKey(
  rule: string | null,
  confidence: number | null,
  seed: string,
): string {
  return `${rule ?? "none"}|${confidence !== null ? confidence.toFixed(2) : "na"}|${seed}`;
}

function fnv1a32(input: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

function encodeCrockford32(hash: number): string {
  // Fold top 2 bits into lower 30 bits so all 32 bits influence the 6-char code.
  const folded = (hash ^ (hash >>> 30)) >>> 0;
  let out = "";
  for (let i = 5; i >= 0; i--) {
    out += CROCKFORD[(folded >>> (i * 5)) & 31];
  }
  return out;
}

function buildRingPath(r0: number, lobes: number, phaseRad: number): string {
  const samples = 96;
  let d = "";
  for (let k = 0; k < samples; k++) {
    const theta = (2 * Math.PI * k) / samples;
    const r = r0 + 1.6 * Math.sin(lobes * theta + phaseRad);
    const x = 50 + r * Math.cos(theta);
    const y = 50 + r * Math.sin(theta);
    d += `${k === 0 ? "M" : "L"}${x.toFixed(2)} ${y.toFixed(2)}`;
  }
  return `${d}Z`;
}

function buildTicksPath(ticks: number, phaseRad: number): string {
  let d = "";
  for (let k = 0; k < ticks; k++) {
    const theta = (2 * Math.PI * k) / ticks + phaseRad;
    const cos = Math.cos(theta);
    const sin = Math.sin(theta);
    const x1 = 50 + 41.5 * cos;
    const y1 = 50 + 41.5 * sin;
    const x2 = 50 + 45.5 * cos;
    const y2 = 50 + 45.5 * sin;
    d += `M${x1.toFixed(2)} ${y1.toFixed(2)}L${x2.toFixed(2)} ${y2.toFixed(2)}`;
  }
  return d;
}

function computeSealGeometry(key: string): SealGeometry {
  const cached = sealCache.get(key);
  if (cached) {
    return cached;
  }

  const h = fnv1a32(key);
  const ringCount = 4 + (h & 3);
  const lobes = 6 + ((h >>> 3) & 7);
  const phaseDeg = (h >>> 6) % 360;
  const phaseRad = (phaseDeg * Math.PI) / 180;
  const tickCount = 24 + ((h >>> 12) & 31);

  const rings: string[] = [];
  for (let i = 0; i < ringCount; i++) {
    const r0 = 10 + i * 4.4;
    rings.push(buildRingPath(r0, lobes, phaseRad));
  }

  const geometry: SealGeometry = {
    code: encodeCrockford32(h),
    rings,
    ticksPath: buildTicksPath(tickCount, phaseRad),
  };

  if (sealCache.size >= CACHE_LIMIT) {
    const oldest = sealCache.keys().next().value;
    if (oldest !== undefined) {
      sealCache.delete(oldest);
    }
  }
  sealCache.set(key, geometry);
  return geometry;
}

/** Deterministic 6-character Crockford base32 seal code for a decision. */
export function sealCode(
  rule: string | null,
  confidence: number | null,
  seed: string,
): string {
  return computeSealGeometry(sealInputKey(rule, confidence, seed)).code;
}

const TONE_STROKE: Record<"structure" | "hold" | "void", string> = {
  structure: "var(--guilloche)",
  hold: "var(--hold)",
  void: "var(--void)",
};

export interface GuillocheProps {
  rule: string | null;
  confidence: number | null;
  seed: string;
  size?: number;
  tone?: "structure" | "hold" | "void";
  focusable?: boolean;
  className?: string;
}

/** Deterministic engraved guilloche seal derived from rule, confidence, and identity. */
export function Guilloche({
  rule,
  confidence,
  seed,
  size = 40,
  tone = "structure",
  focusable = false,
  className,
}: GuillocheProps): JSX.Element {
  const key = sealInputKey(rule, confidence, seed);
  const { code, rings, ticksPath } = computeSealGeometry(key);
  const stroke = TONE_STROKE[tone];
  const isCompact = size === 16;
  const clampedSize = Math.max(12, size);
  const smallBoost = Math.max(0, Math.min(1, (48 - clampedSize) / 32));
  const ringWidth = Number((0.8 + 1.1 * smallBoost).toFixed(2));
  const outerWidth = Number((0.6 + 0.4 * smallBoost).toFixed(2));
  const tickWidth = Number((0.7 + 0.5 * smallBoost).toFixed(2));
  const confLabel =
    confidence !== null ? `${(confidence * 100).toFixed(1)}%` : "n/a";
  const baseClass = focusable
    ? "shrink-0 rounded-[2px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-structure"
    : "shrink-0";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="none"
      role="img"
      aria-label={`Decision seal ${code}`}
      tabIndex={focusable ? 0 : undefined}
      className={className ? `${baseClass} ${className}` : baseClass}
    >
      <title>{`Seal ${code} · rule: ${rule ?? "none"} · confidence: ${confLabel}`}</title>
      {rings.map((d, i) => {
        const baseOpacity = Math.min(0.38, 0.26 + 0.03 * i);
        const opacity = Number(
          Math.min(0.72, baseOpacity + 0.34 * smallBoost).toFixed(2),
        );
        return (
          <path
            key={`ring-${i}`}
            d={d}
            stroke={stroke}
            strokeWidth={ringWidth}
            strokeOpacity={opacity}
          />
        );
      })}
      {!isCompact && (
        <>
          <circle
            cx="50"
            cy="50"
            r="40.5"
            stroke={stroke}
            strokeWidth={outerWidth}
            strokeOpacity={Number(
              Math.min(0.62, 0.3 + 0.25 * smallBoost).toFixed(2),
            )}
          />
          <path
            d={ticksPath}
            stroke={stroke}
            strokeWidth={tickWidth}
            strokeOpacity={Number(
              Math.min(0.66, 0.34 + 0.25 * smallBoost).toFixed(2),
            )}
          />
          <circle
            cx="50"
            cy="50"
            r="1.6"
            fill={stroke}
            fillOpacity={Number(
              Math.min(0.72, 0.38 + 0.25 * smallBoost).toFixed(2),
            )}
          />
        </>
      )}
    </svg>
  );
}
