import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import engine_handler  # noqa: E402
from test_decisions import FakeTable  # noqa: E402

DATA = ROOT / "data" / "synthetic"


class FakeS3:
    def __init__(self):
        self.by_key = {key: DATA / f"{name}.csv" for name, key in engine_handler.KEYS.items()}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.by_key[Key].read_bytes())}


def test_run_writes_200_decisions_then_is_idempotent():
    table = FakeTable()
    first = engine_handler.run(FakeS3(), table, "b", "2026-12-06T03:00:00Z")
    assert first["decisions"] == {"written": 200, "unchanged": 0, "conflict": 0}
    assert first["outcomes"]["exact"] == 168
    second = engine_handler.run(FakeS3(), table, "b", "2026-12-06T04:00:00Z")
    assert second["decisions"] == {"written": 0, "unchanged": 200, "conflict": 0}


def test_missing_configuration_returns_500(monkeypatch):
    monkeypatch.delenv("BUCKET", raising=False)
    monkeypatch.delenv("TABLE_NAME", raising=False)
    assert engine_handler.lambda_handler({}, None)["statusCode"] == 500
