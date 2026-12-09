import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import decisions  # noqa: E402
import matcher  # noqa: E402

DATA = ROOT / "data" / "synthetic"


class Conflict(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeTable:
    def __init__(self):
        self.items = {}
        self.puts = 0

    def query(self, KeyConditionExpression, ExpressionAttributeValues,
              ScanIndexForward, Limit):
        iid = ExpressionAttributeValues[":i"]
        rows = sorted((v for k, v in self.items.items() if k[0] == iid),
                      key=lambda r: r["decision_id"], reverse=not ScanIndexForward is True)
        return {"Items": rows[:Limit]}

    def put_item(self, Item, ConditionExpression):
        key = (Item["instruction_id"], Item["decision_id"])
        if key in self.items:
            raise Conflict()
        self.items[key] = Item
        self.puts += 1


def results():
    return matcher.reconcile_dir(DATA)


def test_first_run_writes_every_instruction_once():
    table = FakeTable()
    counts = decisions.write_decisions(table, results(), "2026-12-06T03:00:00Z")
    assert counts == {"written": 200, "unchanged": 0, "conflict": 0}
    assert len(table.items) == 200


def test_second_run_is_idempotent():
    table = FakeTable()
    decisions.write_decisions(table, results(), "2026-12-06T03:00:00Z")
    counts = decisions.write_decisions(table, results(), "2026-12-06T04:00:00Z")
    assert counts == {"written": 0, "unchanged": 200, "conflict": 0}
    assert table.puts == 200


def test_changed_outcome_appends_and_supersedes():
    table = FakeTable()
    decisions.write_decisions(table, results(), "2026-12-06T03:00:00Z")
    changed = results()
    changed[0]["result"] = "unexplained_difference"
    counts = decisions.write_decisions(table, changed, "2026-12-06T05:00:00Z")
    assert counts["written"] == 1
    iid = changed[0]["instruction_id"]
    history = sorted((v for k, v in table.items.items() if k[0] == iid),
                     key=lambda r: r["decision_id"])
    assert len(history) == 2
    assert history[1]["supersedes_id"] == history[0]["decision_id"]
    assert history[0]["result"] != history[1]["result"]


def test_items_contain_no_floats_or_none():
    item = decisions.make_item(results()[0], "2026-12-06T03:00:00Z")
    assert all(v is not None and not isinstance(v, float) for v in item.values())
