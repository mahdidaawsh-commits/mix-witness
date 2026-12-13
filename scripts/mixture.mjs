import assert from "node:assert/strict";
import { createHash } from "node:crypto";

const repo = "vincentarelbundock/Rdatasets";
const commit = "cc03c29690889dbe83089f5206e2422db8c3f71f";
const path = "csv/datasets/UCBAdmissions.csv";
const columns = ["Dept", "Gender", "Admit", "Freq"];
const labels = ["Female", "Male", "Admitted", "Rejected"];
const url = `https://raw.githubusercontent.com/${repo}/${commit}/${path}`;
export const deploymentArgs = [repo, commit, path, columns, labels];
export const sha = input => createHash("sha256").update(input).digest("hex");

export function canonical(value) {
  if (typeof value === "bigint") {
    assert(Number.isSafeInteger(Number(value)));
    return Number(value);
  }
  if (Array.isArray(value)) return value.map(canonical);
  if (value instanceof Map) return canonical(Object.fromEntries(value));
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
  }
  return value;
}

async function acquire() {
  const response = await fetch(url, { signal: AbortSignal.timeout(18000) });
  assert(response.ok, `Archive HTTP ${response.status}`);
  const [header, ...rows] = (await response.text()).trim().split(/\r?\n/);
  assert.equal(header, "rownames,Admit,Gender,Dept,Freq");
  const groups = new Map();
  for (const row of rows) {
    const [_line, outcome, group, stratum, count] = row.split(",");
    assert(/^[A-F]$/.test(stratum) && /^\d+$/.test(count));
    const gi = labels.slice(0, 2).indexOf(group), oi = labels.slice(2).indexOf(outcome);
    assert(gi >= 0 && oi >= 0);
    const block = groups.get(stratum) ?? [null, null, null, null];
    assert.equal(block[2 * gi + oi], null);
    block[2 * gi + oi] = Number(count);
    groups.set(stratum, block);
  }
  assert.deepEqual([...groups.keys()].sort(), [..."ABCDEF"]);
  return [...groups].sort().map(([stratum, counts]) => {
    assert(counts.every(Number.isSafeInteger));
    return { stratum, counts };
  });
}

const sum = xs => xs.reduce((total, x) => total + x, 0);
const gcd = (a, b) => b === 0n ? (a < 0n ? -a : a) : gcd(b, a % b);
const frac = (n, d) => {
  const divisor = gcd(n, d);
  return { numerator: String(n / divisor), denominator: String(d / divisor) };
};
const gap = counts => {
  const [a, b, c, d] = counts.map(BigInt);
  return [a * d - c * b, (a + b) * (c + d)];
};

function project(table, weights) {
  const strata = table.map(row => gap(row.counts));
  const denominator = strata.reduce((d, [, base]) => d * base, 1n);
  const scores = strata.map(([n, d]) => n * (denominator / d));
  const total = denominator * BigInt(sum(weights));
  const baseline = scores.reduce((n, score, i) => n + score * BigInt(weights[i]), 0n);
  const standardized_gap = frac(baseline, total);
  if (baseline === 0n) return { weights, standardized_gap, flip: { status: "baseline_tie" } };
  const direction = baseline < 0n ? 1n : -1n;
  const directed = scores.map(score => score * direction);
  const best = directed.reduce((i, score, j) => score > directed[i] ? j : i, 0);
  if (directed[best] <= 0n) return { weights, standardized_gap, flip: { status: "impossible" } };

  // For this small fixture, explicitly sort the marginal gain of every individual unit.
  const units = weights.flatMap((count, i) => Array(count).fill(i));
  units.sort((i, j) => directed[i] < directed[j] ? -1 : directed[i] > directed[j] ? 1 : i - j);
  let score = baseline * direction;
  const moved = [...weights];
  for (const [i, donor] of units.entries()) {
    moved[donor]--;
    moved[best]++;
    score += directed[best] - directed[donor];
    if (score > 0n) return { weights, standardized_gap,
      flip: { status: "flips", moves: i + 1, weights: moved, gap: frac(score * direction, total) } };
  }
  throw new Error("No crossing in a reachable fixture");
}

export async function independentlyEvaluate() {
  const table = await acquire();
  const weights = table.map(row => sum(row.counts));
  const aggregate = [0, 1, 2, 3].map(i => sum(table.map(row => row.counts[i])));
  const crude_gap = frac(...gap(aggregate));
  const audit = canonical({ url, columns, labels, table, crude_gap, ...project(table, weights) });
  const projections = [weights, [1, 1, 1, 1, 1, 1], [0, 0, 1, 0, 0, 0]].map(weights => ({ weights, result: canonical(project(table, weights)) }));
  return { audit, projections, steps: [{ label: "deploy" }, { label: "publish", method: "publish", args: [], record: audit }] };
}
