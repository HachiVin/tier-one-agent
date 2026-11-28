"""Tes export tugas buta, merge hasil Label Studio, dan kecocokan template dengan pemeriksa."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from scripts import check_labels
from scripts.labelstudio_eval import (
    KINDS,
    LS_DIR,
    apply_export,
    build_tasks,
    render_questions_template,
)


def ann(result: list[dict], cancelled: bool = False) -> dict:
    return {"result": result, "was_cancelled": cancelled}


def pick(name: str, value: str) -> dict:
    return {"from_name": name, "to_name": "text", "type": "choices",
            "value": {"choices": [value]}}


def controls(path: str) -> dict[str, list[str]]:
    """Nama kontrol Choices -> nilai yang disimpan (alias bila ada, selain itu value)."""
    root = ET.parse(LS_DIR / path).getroot()
    return {c.get("name"): [x.get("alias") or x.get("value") for x in c.iter("Choice")]
            for c in root.iter("Choices")}


def test_tasks_are_blind_and_shuffled_deterministically() -> None:
    rows = [{"id": f"neg-{i:02d}", "text": f"teks {i}", "urgensi": None, "jenis": None,
             "menyebut_transaksi_tak_dikenal": None} for i in range(1, 21)]
    tasks = build_tasks(KINDS["negasi"], rows)

    assert tasks == build_tasks(KINDS["negasi"], rows)
    assert [t["data"]["id"] for t in tasks] != [r["id"] for r in rows]
    assert all(set(t) == {"data"} for t in tasks)
    assert all(set(t["data"]) == {"id", "text"} for t in tasks)


def test_agent_tasks_say_which_fields_apply() -> None:
    rows = [{"id": "a", "text": "t", "kategori": None},
            {"id": "b", "text": "t", "kategori": None, "transaksi_tak_dikenal": None}]
    perlu = {t["data"]["id"]: t["data"]["perlu"] for t in build_tasks(KINDS["agent"], rows)}

    assert perlu == {"a": "Isi: Kategori", "b": "Isi: Kategori dan Transaksi tak dikenal"}


def test_apply_export_maps_choices_ragu_and_skips_cancelled() -> None:
    rows = [{"id": "neg-01", "text": "t", "urgensi": None, "jenis": None,
             "menyebut_transaksi_tak_dikenal": None},
            {"id": "neg-02", "text": "t", "urgensi": "tinggi", "jenis": None,
             "menyebut_transaksi_tak_dikenal": None}]
    export = [
        {"data": {"id": "neg-01"}, "annotations": [
            ann([pick("urgensi", "normal")]),
            ann([pick("urgensi", "kritis"), pick("jenis", "luar_cakupan"),
                 pick("menyebut_transaksi_tak_dikenal", "tidak"), pick("ragu", "ragu")]),
            ann([pick("urgensi", "tinggi")], cancelled=True)]},
        {"data": {"id": "neg-02"}, "annotations": [ann([pick("jenis", "Dana tidak masuk")])]},
        {"data": {"id": "neg-99"}, "annotations": [ann([pick("urgensi", "normal")])]},
    ]
    merged, warnings = apply_export(KINDS["negasi"], rows, export)

    assert merged == 2
    assert rows[0] == {"id": "neg-01", "text": "t", "urgensi": "kritis",
                            "jenis": "luar_cakupan", "menyebut_transaksi_tak_dikenal": False,
                            "ragu": True}
    assert rows[1]["urgensi"] == "tinggi" and rows[1]["ragu"] is False
    assert rows[1]["jenis"] == "dana_tidak_masuk"  # teks tampilan dipetakan ke alias
    assert warnings == ["id di export tidak ada di file sumber: neg-99"]


def test_apply_export_ignores_fields_that_do_not_apply() -> None:
    rows = [{"id": "a", "text": "t", "kategori": None}]
    export = [{"data": {"id": "a"}, "annotations": [
        ann([pick("kategori", "transaksi_gagal"), pick("transaksi_tak_dikenal", "ya")])]}]
    _, warnings = apply_export(KINDS["agent"], rows, export)

    assert rows[0] == {"id": "a", "text": "t", "kategori": "transaksi_gagal", "ragu": False}
    assert warnings == ["a: transaksi_tak_dikenal diisi tapi tidak berlaku, diabaikan"]


def test_question_template_is_current_and_lists_searchable_sections() -> None:
    committed = (LS_DIR / "pertanyaan.xml").read_text(encoding="utf-8")

    assert committed == render_questions_template(), "jalankan scripts/labelstudio_eval.py export"
    assert controls("pertanyaan.xml")["pasal_benar"] == list(check_labels.searchable_sections())


def test_template_values_match_label_checker() -> None:
    negasi, agent = controls("negasi.xml"), controls("agent.xml")

    assert tuple(negasi["urgensi"]) == check_labels.URGENCY
    assert tuple(negasi["jenis"]) == check_labels.JENIS
    assert negasi["menyebut_transaksi_tak_dikenal"] == ["ya", "tidak"]
    assert tuple(agent["kategori"]) == check_labels.KATEGORI_TRANSAKSI
    assert agent["transaksi_tak_dikenal"] == ["ya", "tidak"]
    for template in (negasi, agent, controls("pertanyaan.xml")):
        assert template["ragu"] == ["ragu"]


def test_question_display_value_maps_to_section_code() -> None:
    rows = [{"id": "q-01", "question": "?", "pasal_benar": None}]
    export = [{"data": {"id": "q-01"}, "annotations": [
        ann([pick("pasal_benar", "SOP-00.3 Unit tujuan penerusan")])]}]
    apply_export(KINDS["pertanyaan"], rows, export)

    assert rows[0]["pasal_benar"] == "SOP-00.3"


def test_agent_c_project_reuses_agent_template_with_field_hint() -> None:
    kind = KINDS["agent_c"]
    rows = [{"id": "a", "text": "t", "transaksi_tak_dikenal": None}]

    assert kind.template == KINDS["agent"].template
    assert build_tasks(kind, rows)[0]["data"]["perlu"] == "Isi: Transaksi tak dikenal"
