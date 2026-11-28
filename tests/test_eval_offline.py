"""Tes keputusan eskalasi offline dengan search_sop tiruan."""

from __future__ import annotations

from scripts.eval_offline import offline_row, offline_status, path_of


def fake_search(scores: dict[str, float]):
    def search(text: str, complaint_type: str | None = None, k: int = 4) -> list[dict]:
        general = {"section": "SOP-00.3", "similarity": 0.99}
        if complaint_type is None:
            return [general] + [{"section": f"SOP-{t}", "similarity": s}
                                for t, s in scores.items()]
        return [general, {"section": f"SOP-{complaint_type}", "similarity": scores[complaint_type]}]
    return search


def test_offline_status_ignores_general_articles() -> None:
    search = fake_search({"a": 0.90, "b": 0.80})

    assert offline_status("penuh", "t", ["a", "b"], search, 0.84) == "tergantung_kategori"
    assert offline_status("penuh", "t", ["a"], search, 0.84) == "pasti_handle"
    assert offline_status("penuh", "t", ["b"], search, 0.84) == "pasti_escalate"
    assert offline_status("kritis", "t", ["a"], search, 0.84) == "pasti_escalate"


def test_offline_row_path_prediction_and_scope_score() -> None:
    cls = {"aspect": "x", "urgency": "tinggi", "sentiment": "positif", "needs_review": False,
           "candidate_types": ["a"]}
    row = offline_row({"id": "i", "text": "t", "truth_urgency": "normal", "in_scope": True},
                      cls, fake_search({"a": 0.9}), 0.84)

    assert path_of({**cls, "candidate_types": []}) == "luar_cakupan"
    assert (row["path"], row["offline"], row["pred"]) == ("penuh", "pasti_handle", "handle")
    assert (row["skor_pasal_teratas"], row["pasal_teratas"]) == (0.9, "SOP-a")
