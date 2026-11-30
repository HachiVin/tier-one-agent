"""Tes pemeriksa label: kelengkapan dan nilai sah, tanpa menilai benar-salahnya."""

from __future__ import annotations

from scripts.check_labels import (
    BOOLEAN,
    FRAUD_LABEL_ONLY,
    URGENCY,
    Spec,
    agent_label_columns,
    batch_c_label_columns,
    check_rows,
    searchable_sections,
)

SPEC = Spec("x.jsonl", ("id", "text"),
            {"a": ("urgensi", "flag"), "b": ("urgensi",)},
            {"urgensi": URGENCY, "flag": BOOLEAN})


def test_complete_valid_labels_pass() -> None:
    rows = [{"id": "a", "text": "t", "urgensi": "kritis", "flag": False},
            {"id": "b", "text": "t", "urgensi": "normal"}]
    assert check_rows(rows, SPEC) == []


def test_empty_invalid_and_wrong_type_are_reported() -> None:
    rows = [{"id": "a", "text": "t", "urgensi": None, "flag": 1},
            {"id": "b", "text": "t", "urgensi": "Kritis"}]
    problems = check_rows(rows, SPEC)

    assert "a: urgensi belum diisi" in problems
    assert any(p.startswith("a: flag=1 bukan nilai sah") for p in problems)
    assert any(p.startswith("b: urgensi='Kritis' bukan nilai sah") for p in problems)


def test_missing_duplicate_unknown_ids_and_columns_are_reported() -> None:
    rows = [{"id": "a", "text": "t", "urgensi": "tinggi", "flag": True, "urgency": "tinggi"},
            {"id": "a", "text": "t", "urgensi": "tinggi", "flag": True},
            {"id": "c", "urgensi": "normal"}]
    problems = check_rows(rows, SPEC)

    assert "id ganda: a" in problems
    assert "id hilang: b" in problems
    assert "id tak dikenal: c" in problems
    assert "a: kolom tak dikenal 'urgency'" in problems


def test_searchable_sections_exclude_internal_articles() -> None:
    sections = searchable_sections()

    assert len(sections) == 26
    assert "SOP-00.2" in sections and "SOP-04.6" in sections
    assert not any(s.endswith(".4") and not s.startswith("SOP-00.") for s in sections)


def test_ragu_is_optional_but_must_be_boolean() -> None:
    rows = [{"id": "a", "text": "t", "urgensi": "kritis", "flag": True, "ragu": True},
            {"id": "b", "text": "t", "urgensi": "normal", "ragu": "ya"}]
    problems = check_rows(rows, SPEC)

    assert problems == ["b: ragu='ya' bukan nilai sah [True, False]"]


def test_batch_c_columns_follow_agent_set_and_do_not_overlap_first_batch() -> None:
    first, batch_c = agent_label_columns(), batch_c_label_columns()

    assert not set(first) & set(batch_c)
    assert len(batch_c) == 13
    assert sum("kategori" in c for c in batch_c.values()) == 9
    assert sum("transaksi_tak_dikenal" in c for c in batch_c.values()) == 5
    assert batch_c["ush_brimo-f43cc07cdde177cc"] == ("kategori", "transaksi_tak_dikenal")
    assert set(FRAUD_LABEL_ONLY) <= set(batch_c)


def test_escalation_only_items_need_no_labels() -> None:
    from scripts.check_labels import agent_rows

    extra = {r["id"] for r in agent_rows() if "tergantung_080" in r["alasan"]}

    assert len(extra) == 3
    assert not extra & (set(agent_label_columns()) | set(batch_c_label_columns()))
