import json
import re

import pytest


COMMIT = "a" * 40
URL = f"https://raw.githubusercontent.com/team/counts/{COMMIT}/sample.csv"
COLS = ["Region", "Group", "Outcome", "Total"]
LABELS = ["A", "B", "yes", "no"]
ROWS = ["low,A,yes,0", "low,A,no,3", "low,B,yes,3", "low,B,no,0",
        "up,A,yes,4", "up,A,no,0", "up,B,yes,0", "up,B,no,4"]


@pytest.fixture
def contract(direct_deploy):
    return direct_deploy("contracts/mix_witness.py", "team/counts", COMMIT, "sample.csv", COLS, LABELS,
                         sdk_version="v0.2.16")


def supply(vm, rows):
    vm.clear_mocks()
    content = "Region,Group,Outcome,Total\n" + "\n".join(rows) + "\n"
    vm.mock_web(re.escape(URL), {"status": 200, "body": content.encode()})


def test_exact_sign_crossing_and_reweight(direct_vm, contract, direct_bob):
    supply(direct_vm, ROWS)
    with direct_vm.prank(direct_bob):
        audit = contract.publish()
    assert audit["weights"] == [6, 8]
    assert audit["standardized_gap"] == {"numerator": "1", "denominator": "7"}
    assert audit["flip"] == {"status": "flips", "moves": 2, "weights": [8, 6],
                             "gap": {"numerator": "-1", "denominator": "7"}}
    assert direct_vm.run_validator() is True
    assert contract.reweight([7, 7])["flip"] == {"status": "baseline_tie"}
    assert contract.reweight([8, 6])["flip"]["moves"] == 2
    with direct_vm.expect_revert("Expected one admissible weight per verified stratum"):
        contract.reweight([0, 0])
    direct_vm.clear_mocks()
    assert contract.publish() == contract.get_audit() == audit


def test_validator_checks_optimality_and_accepts_another_optimal_witness(direct_vm, contract):
    lines = ROWS[:4] + [row[:-1] + "5" if row.endswith(",4") else row for row in ROWS[4:]]
    lines += ["z,A,yes,0", "z,A,no,1", "z,B,yes,1", "z,B,no,0"]
    supply(direct_vm, lines)
    audit = contract.publish()
    assert audit["weights"] == [6, 10, 2]
    assert audit["flip"]["weights"] == [8, 8, 2]
    alternative = {**audit["flip"], "weights": [6, 8, 4]}
    assert direct_vm.run_validator(leader_result=json.dumps({**audit, "flip": alternative})) is True
    expensive = {**audit["flip"], "weights": [9, 7, 2], "moves": 3,
                 "gap": {"numerator": "-2", "denominator": "9"}}
    assert direct_vm.run_validator(leader_result=json.dumps({**audit, "flip": expensive})) is False
    tie = {**audit["flip"], "weights": [7, 9, 2], "moves": 1,
           "gap": {"numerator": "0", "denominator": "1"}}
    assert direct_vm.run_validator(leader_result=json.dumps({**audit, "flip": tie})) is False


def test_equivalence_uses_normalized_table(direct_vm, contract):
    supply(direct_vm, ROWS)
    contract.publish()
    supply(direct_vm, reversed(ROWS))
    assert direct_vm.run_validator() is True
    supply(direct_vm, [*ROWS[:-1], "up,B,no,5"])
    assert direct_vm.run_validator() is False


@pytest.mark.parametrize("rows", [ROWS[:-1], [*ROWS, "up,Unknown,no,4"], [*ROWS, "up,A,no,-1"]])
def test_rejects_incomplete_or_invalid_csv(direct_vm, contract, rows):
    supply(direct_vm, rows)
    with direct_vm.expect_revert("Expected a complete binary contingency table"):
        contract.publish()
    assert contract.get_audit() is None
