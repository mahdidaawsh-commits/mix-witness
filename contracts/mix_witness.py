# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
import csv
import io
import json
import math
import re

from genlayer import *


COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")
LABEL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_. -]{0,47}")
COUNT = re.compile(r"[0-9]{1,7}")
MAX_WEIGHT = 2_000_000


def _table(text: str, columns: list[str], labels: list[str]) -> list:
    rows = csv.reader(io.StringIO(text), strict=True)
    header = next(rows, [])
    if not header or len(header) > 24 or len(set(header)) != len(header) or any(column not in header for column in columns):
        raise ValueError("Invalid table header")
    indices = [header.index(column) for column in columns]
    cells = {}
    for i, row in enumerate(rows, 1):
        if i > 400 or len(row) != len(header):
            raise ValueError("Invalid table dimensions")
        stratum, group, outcome, quantity = (row[index].strip() for index in indices)
        if not LABEL.fullmatch(stratum) or group not in labels[:2] or outcome not in labels[2:] or not COUNT.fullmatch(quantity):
            raise ValueError("Invalid stratum, comparison label or count")
        cell = 2 * labels[:2].index(group) + labels[2:].index(outcome)
        key = (stratum, cell)
        cells[key] = cells.get(key, 0) + int(quantity)

    strata = sorted({stratum for stratum, _ in cells})
    if not 1 <= len(strata) <= 12 or len(cells) != 4 * len(strata) or not 1 <= sum(cells.values()) <= MAX_WEIGHT:
        raise ValueError("Incomplete or oversized table")
    table = []
    for stratum in strata:
        counts = [cells[stratum, cell] for cell in range(4)]
        if sum(counts[:2]) == 0 or sum(counts[2:]) == 0:
            raise ValueError("Both groups need a positive denominator")
        table.append({"stratum": stratum, "counts": counts})
    return table


def _acquire(url: str, columns: list[str], labels: list[str]) -> list:
    response = gl.nondet.web.get(url)
    if response.status != 200:
        raise gl.vm.UserError("Committed CSV unavailable")
    try:
        if len(response.body) > 100_000:
            raise ValueError("CSV exceeds byte limit")
        return _table(response.body.decode("utf-8-sig"), columns, labels)
    except (ValueError, csv.Error):
        raise gl.vm.UserError("Expected a complete binary contingency table")


def _fraction(numerator: int, denominator: int) -> dict:
    divisor = math.gcd(numerator, denominator)
    return {"numerator": str(numerator // divisor), "denominator": str(denominator // divisor)}


def _delta(counts: list[int]) -> tuple[int, int]:
    success_a, fail_a, success_b, fail_b = counts
    total_a, total_b = success_a + fail_a, success_b + fail_b
    return success_a * total_b - success_b * total_a, total_a * total_b


def _facts(table: list) -> tuple:
    counts = [row["counts"] for row in table]
    pooled = [sum(row) for row in counts]
    numerator, denominator = _delta([sum(column) for column in zip(*counts)])
    crude = _fraction(numerator, denominator)
    local = [_delta(row) for row in counts]
    scale = math.lcm(*(denominator for _, denominator in local))
    scores = [numerator * (scale // denominator) for numerator, denominator in local]
    return pooled, crude, scores, scale


def _total(scores: list[int], weights: list[int]) -> int:
    return sum(score * weight for score, weight in zip(scores, weights))


def _flip(scores: list[int], weights: list[int], scale: int) -> dict:
    baseline = _total(scores, weights)
    if not baseline:
        return {"status": "baseline_tie"}
    direction = -1 if baseline > 0 else 1
    directed = [direction * score for score in scores]
    top = max(directed)
    if top <= 0:
        return {"status": "impossible"}

    destination = directed.index(top)
    current = -abs(baseline)
    moved = 0
    witness = weights.copy()
    for i in sorted(range(len(directed)), key=directed.__getitem__):
        gain = top - directed[i]
        if not gain:
            break
        transfers = min(weights[i], -current // gain + 1)
        witness[i] -= transfers
        witness[destination] += transfers
        moved += transfers
        current += transfers * gain
        if current > 0:
            break
    return {"status": "flips", "moves": moved, "weights": witness,
            "gap": _fraction(current * direction, scale * sum(weights))}


def _valid_flip(claim, scores: list[int], weights: list[int], scale: int) -> bool:
    baseline = _total(scores, weights)
    if not baseline:
        return claim == {"status": "baseline_tie"}
    direction = -1 if baseline > 0 else 1
    directed = [direction * score for score in scores]
    top = max(directed)
    if top <= 0:
        return claim == {"status": "impossible"}
    if not isinstance(claim, dict) or set(claim) != {"status", "moves", "weights", "gap"} or claim["status"] != "flips":
        return False
    moves, witness = claim["moves"], claim["weights"]
    if (type(moves) is not int or not 1 <= moves <= sum(weights) or not isinstance(witness, list)
            or len(witness) != len(weights) or any(type(value) is not int or value < 0 for value in witness)
            or sum(witness) != sum(weights)):
        return False
    costs = sum(max(old - new, 0) for old, new in zip(weights, witness))
    projected = _total(scores, witness)
    if costs != moves or direction * projected <= 0 or claim["gap"] != _fraction(projected, scale * sum(weights)):
        return False

    # With m transfers, each removed unit can gain at most top minus its old score.
    # Sum the largest m-1 gains to bound every cheaper candidate.
    budget = moves - 1
    best_cheaper = -abs(baseline)
    for score, count in sorted(zip(directed, weights)):
        take = min(budget, count)
        best_cheaper += take * (top - score)
        budget -= take
    return best_cheaper <= 0


class MixWitness(gl.Contract):
    url: str
    columns: str
    labels: str
    audit: str

    def __init__(self, repository: str, commit: str, path: str, columns: list[str], labels: list[str]):
        parts = repository.split("/")
        if len(parts) != 2 or any(not COMPONENT.fullmatch(part) for part in parts) or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise gl.vm.UserError("Expected owner/repository and a pinned Git commit")
        if len(path) > 160 or not path.endswith(".csv") or any(not COMPONENT.fullmatch(part) for part in path.split("/")):
            raise gl.vm.UserError("Expected a relative CSV path")
        if len(columns) != 4 or len(set(columns)) != 4 or any(not LABEL.fullmatch(column) for column in columns):
            raise gl.vm.UserError("Expected four named columns")
        if len(labels) != 4 or labels[0] == labels[1] or labels[2] == labels[3] or any(not LABEL.fullmatch(label) for label in labels):
            raise gl.vm.UserError("Expected two group labels and two outcome labels")
        self.url = f"https://raw.githubusercontent.com/{repository}/{commit}/{path}"
        self.columns = json.dumps(columns)
        self.labels = json.dumps(labels)
        self.audit = ""

    @gl.public.view
    def get_audit(self) -> dict | None:
        return json.loads(self.audit) if self.audit else None

    @gl.public.write
    def publish(self) -> dict:
        if self.audit:
            return json.loads(self.audit)
        url, columns, labels = self.url, json.loads(self.columns), json.loads(self.labels)

        def leader():
            table = _acquire(url, columns, labels)
            weights, crude, scores, scale = _facts(table)
            return json.dumps({"url": url, "columns": columns, "labels": labels, "table": table, "weights": weights,
                               "crude_gap": crude, "standardized_gap": _fraction(_total(scores, weights), scale * sum(weights)),
                               "flip": _flip(scores, weights, scale)})

        def validator(outcome):
            if not isinstance(outcome, gl.vm.Return) or not isinstance(outcome.calldata, str):
                return False
            try:
                table = _acquire(url, columns, labels)
                claimed = json.loads(outcome.calldata)
            except (gl.vm.UserError, ValueError):
                return False
            if not isinstance(claimed, dict):
                return False
            flip = claimed.pop("flip", None)
            weights, crude, scores, scale = _facts(table)
            expected = {"url": url, "columns": columns, "labels": labels, "table": table, "weights": weights,
                        "crude_gap": crude, "standardized_gap": _fraction(_total(scores, weights), scale * sum(weights))}
            return (json.dumps(expected, sort_keys=True) == json.dumps(claimed, sort_keys=True)
                    and _valid_flip(flip, scores, weights, scale))

        self.audit = gl.vm.run_nondet_unsafe(leader, validator)
        return json.loads(self.audit)

    @gl.public.view
    def reweight(self, weights: list[u32]) -> dict:
        audit = self.get_audit()
        values = [int(weight) for weight in weights]
        if audit is None or len(values) != len(audit["table"]) or not 1 <= sum(values) <= MAX_WEIGHT:
            raise gl.vm.UserError("Expected one admissible weight per verified stratum")
        _, _, scores, scale = _facts(audit["table"])
        return {"weights": values, "standardized_gap": _fraction(_total(scores, values), scale * sum(values)),
                "flip": _flip(scores, values, scale)}
