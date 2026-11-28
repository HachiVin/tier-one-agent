"""Label Studio untuk label eval Tier One: export tugas buta dan merge hasilnya.

Mengikuti pola scripts/labelstudio.py di Complaint Triage (testset buta, centang
ragu), tapi untuk tiga file label di data/eval. Tugas tidak membawa prediksi,
pre-annotation, label Triage, maupun isi *.notes.md.

Pemakaian:
    python scripts/labelstudio_eval.py export
    python scripts/labelstudio_eval.py merge negasi     data/eval/labelstudio/export_negasi.json
    python scripts/labelstudio_eval.py merge pertanyaan data/eval/labelstudio/export_pertanyaan.json
    python scripts/labelstudio_eval.py merge agent      data/eval/labelstudio/export_agent.json
    python scripts/labelstudio_eval.py merge agent_c    data/eval/labelstudio/export_agent_c.json

Label Studio sendiri dijalankan di environment terpisah: pip install label-studio==1.23.2
"""

from __future__ import annotations

import json
import random
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_labels  # noqa: E402
from scripts.ingest_sop import SOP_DIR, chunk_rows  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"
LS_DIR = EVAL_DIR / "labelstudio"
TASK_SEED = 20261128
BOOL_CHOICES = {"ya": True, "tidak": False}


@dataclass(frozen=True)
class Kind:
    """Satu jenis file label: sumber JSONL, kolom teks, kolom label, dan template-nya."""

    source: str
    text_col: str
    labels: tuple[str, ...]
    booleans: tuple[str, ...]
    template: str
    # Tugas membawa baris "Isi: ..." karena kolom yang berlaku berbeda per baris.
    per_row_fields: bool = False


KINDS: dict[str, Kind] = {
    "negasi": Kind("negation_draft.jsonl", "text",
                   ("urgensi", "jenis", "menyebut_transaksi_tak_dikenal"),
                   ("menyebut_transaksi_tak_dikenal",), "negasi.xml"),
    "pertanyaan": Kind("sop_questions_draft.jsonl", "question", ("pasal_benar",), (),
                       "pertanyaan.xml"),
    "agent": Kind("agent_labels_draft.jsonl", "text",
                  ("kategori", "transaksi_tak_dikenal"), ("transaksi_tak_dikenal",), "agent.xml",
                  per_row_fields=True),
    # Tambahan opsi C: template sama dengan agent, project Label Studio terpisah.
    "agent_c": Kind("agent_labels_c_draft.jsonl", "text",
                    ("kategori", "transaksi_tak_dikenal"), ("transaksi_tak_dikenal",),
                    "agent.xml", per_row_fields=True),
}

FIELD_NAMES = {"kategori": "Kategori", "transaksi_tak_dikenal": "Transaksi tak dikenal"}


def read_jsonl(path: Path) -> list[dict]:
    """Baca JSON Lines."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    """Tulis JSON Lines UTF-8 dengan akhir baris LF."""
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_tasks(kind: Kind, rows: list[dict], seed: int = TASK_SEED) -> list[dict]:
    """Tugas Label Studio buta: hanya id, teks, dan (untuk agent) kolom mana yang perlu diisi.

    Urutan diacak dengan seed tetap supaya urutan penyusunan draf tidak memengaruhi label.
    """
    tasks = []
    for row in rows:
        data = {"id": row["id"], "text": row[kind.text_col]}
        if kind.per_row_fields:
            wanted = [FIELD_NAMES[c] for c in kind.labels if c in row]
            data["perlu"] = "Isi: " + " dan ".join(wanted)
        tasks.append({"data": data})
    random.Random(seed).shuffle(tasks)
    return tasks


def section_choices() -> list[tuple[str, str]]:
    """(kode, judul) 26 pasal yang bisa dikembalikan search_sop, urut kode."""
    rows = [r for path in sorted(SOP_DIR.glob("*.md")) for r in chunk_rows(path)]
    return [(r.section, r.title) for r in rows if not r.internal_only]


def render_questions_template() -> str:
    """Template Label Studio pertanyaan SOP; pilihan pasal dibangkitkan dari dokumen SOP."""
    choices = "\n".join(
        f'    <Choice value="{escape(code)} {escape(title)}" alias="{escape(code)}"/>'
        for code, title in section_choices())
    return f"""<!-- Dibangkitkan dari docs/sop/ oleh labelstudio_eval.py export; jangan disunting.
     Label Studio: Create Project -> Labeling Setup -> Custom template -> tempel isi file ini. -->
<View>
  <Header value="Pasal mana yang seharusnya muncul di posisi 1 search_sop untuk pertanyaan ini?"/>
  <Header size="6" value="Pilih satu pasal. Pasal internal SOP-0X.4 tidak bisa dicari."/>
  <Text name="text" value="$text"/>
  <Choices name="pasal_benar" toName="text" choice="single" required="true" layout="vertical">
{choices}
  </Choices>
  <Choices name="ragu" toName="text" choice="multiple" showInline="true">
    <Choice value="ragu" hotkey="0" hint="Tidak yakin; label tetap disimpan, ragu dicatat"/>
  </Choices>
</View>
"""


def export_all() -> None:
    """Tulis file tugas tiap jenis dan template pertanyaan ke data/eval/labelstudio/."""
    LS_DIR.mkdir(parents=True, exist_ok=True)
    for name, kind in KINDS.items():
        tasks = build_tasks(kind, read_jsonl(EVAL_DIR / kind.source))
        path = LS_DIR / f"tasks_{name}.json"
        path.write_text(json.dumps(tasks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{len(tasks)} tugas -> {path}")
    (LS_DIR / "pertanyaan.xml").write_text(render_questions_template(), encoding="utf-8",
                                           newline="\n")


def choice(result: list[dict], name: str) -> str | None:
    """Pilihan pertama untuk kontrol bernama name dalam satu hasil anotasi."""
    return next((x["value"]["choices"][0] for x in result
                 if x.get("type") == "choices" and x.get("from_name") == name
                 and x["value"].get("choices")), None)


def display_to_alias(kind: Kind) -> dict[str, dict[str, str]]:
    """Per kontrol: teks tampilan pilihan -> alias, dibaca dari template file itu sendiri."""
    root = ET.parse(LS_DIR / kind.template).getroot()
    return {c.get("name"): {x.get("value"): x.get("alias") for x in c.iter("Choice")
                            if x.get("alias")} for c in root.iter("Choices")}


def to_label(kind: Kind, column: str, value: str, aliases: dict[str, dict[str, str]]) -> object:
    """Nilai pilihan Label Studio -> nilai label.

    Label Studio menyimpan alias bila ada; bila ternyata yang tersimpan teks
    tampilannya, teks itu dipetakan ke alias lewat template. ya/tidak -> boolean.
    """
    value = aliases.get(column, {}).get(value, value)
    if column in kind.booleans:
        return BOOL_CHOICES.get(value, value)
    return value


def annotations_by_id(export: list[dict]) -> dict[str, list[dict]]:
    """Hasil anotasi terakhir yang tidak dibatalkan, per id tugas."""
    out = {}
    for task in export:
        anns = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
        if anns:
            out[task["data"]["id"]] = anns[-1]["result"]
    return out


def apply_export(kind: Kind, rows: list[dict], export: list[dict]) -> tuple[int, list[str]]:
    """Isi kolom label dari export. Kolom yang tidak berlaku untuk baris itu diabaikan.

    Kembalikan jumlah baris yang terisi dan peringatan. Label yang sudah ada tidak
    ditimpa oleh pilihan kosong. Centang ragu disimpan di kolom ragu, tidak mengganti label.
    """
    results, warnings, merged = annotations_by_id(export), [], 0
    aliases = display_to_alias(kind)
    for row in rows:
        result = results.get(row["id"])
        if result is None:
            continue
        merged += 1
        for column in kind.labels:
            value = choice(result, column)
            if value is None:
                continue
            if column not in row:
                warnings.append(f"{row['id']}: {column} diisi tapi tidak berlaku, diabaikan")
                continue
            row[column] = to_label(kind, column, value, aliases)
        row["ragu"] = choice(result, "ragu") is not None
    unknown = sorted(set(results) - {r["id"] for r in rows})
    warnings += [f"id di export tidak ada di file sumber: {i}" for i in unknown]
    return merged, warnings


def merge(name: str, export_path: Path) -> int:
    """Gabungkan export Label Studio ke file JSONL lalu jalankan pemeriksa label."""
    kind = KINDS[name]
    path = EVAL_DIR / kind.source
    rows = read_jsonl(path)
    merged, warnings = apply_export(kind, rows, json.loads(export_path.read_text(encoding="utf-8")))
    write_jsonl(path, rows)
    print(f"{merged} dari {len(rows)} baris terisi dari export -> {path}")
    print(f"ditandai ragu: {sum(r.get('ragu', False) for r in rows)}")
    for warning in warnings:
        print(f"  peringatan: {warning}")
    print("--- pemeriksa label")
    return check_labels.main()


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "export":
        export_all()
    elif len(sys.argv) == 4 and sys.argv[1] == "merge" and sys.argv[2] in KINDS:
        sys.exit(merge(sys.argv[2], Path(sys.argv[3])))
    else:
        print(__doc__)
        sys.exit(2)
