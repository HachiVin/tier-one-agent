"""Tes pemilihan dan keputusan riwayat kasus (tanpa database dan model embedding)."""

from __future__ import annotations

from pathlib import Path

from scripts.build_history import ASPECT_ROUTE, history_action, select_history
from tierone.tools import ASPECT_TO_TYPES

ROOT = Path(__file__).resolve().parent.parent


def test_history_excludes_eval_sample_and_is_deterministic() -> None:
    reviews = [{"id": f"r{i:03d}", "text": "t", "urgency": "normal", "aspect": "umum"}
               for i in range(30)]
    sample = {f"r{i:03d}" for i in range(10)}
    picked = select_history(reviews, sample, size=12)

    assert picked == select_history(reviews, sample, size=12)
    assert len(picked) == 12 and not {r["id"] for r in picked} & sample


def test_history_decision_follows_eval_truth_rule() -> None:
    def act(urgency: str, aspect: str) -> tuple[str, str]:
        a = history_action({"urgency": urgency, "aspect": aspect})
        return a["decision"], a["route_to"]

    assert act("tinggi", "kualitas_transaksi") == ("handle", "Tim Rekonsiliasi")
    assert act("kritis", "kualitas_sistem") == ("escalate", "Tim Teknis Aplikasi")
    assert act("normal", "biaya_risiko") == ("escalate", "petugas")


def test_history_units_exist_in_routing_matrix() -> None:
    sop = (ROOT / "docs" / "sop" / "00-umum.md").read_text(encoding="utf-8")

    assert set(ASPECT_ROUTE) == {a for a, types in ASPECT_TO_TYPES.items() if types}
    assert all(f"| {unit} |" in sop for unit in ASPECT_ROUTE.values())


def test_past_cases_view_reads_only_history() -> None:
    schema = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
    view = schema[schema.index("CREATE VIEW v_past_cases"):].split(";")[0]

    assert "c.source = 'riwayat'" in view
