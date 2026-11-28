"""Tiga tool agent: classify_complaint, search_sop, dan find_similar_cases.

Ketiganya murni: tidak mencatat ke agent_steps dan tidak memutuskan eskalasi.
Keduanya tugas loop agent. get_reply_guide di file ini bukan tool pilihan LLM:
loop memanggilnya otomatis setiap kali search_sop dipanggil untuk suatu jenis.
"""

from __future__ import annotations

import httpx
import numpy as np
from pydantic import ValidationError

from tierone.config import load_settings
from tierone.db import get_conn
from tierone.embed import embed
from tierone.schema import TriageAnalysis

# Empat jenis keluhan yang ditangani v1 (PRD 7.1).
COMPLAINT_TYPES: frozenset[str] = frozenset(
    {"dana_tidak_masuk", "akun_terkunci", "transaksi_gagal", "aplikasi_error"}
)

# Label aspek Complaint Triage -> kandidat jenis keluhan PRD 7.1.
# Daftar kosong berarti di luar cakupan v1. Membedakan kandidat yang lebih
# dari satu adalah tugas loop agent, bukan tool ini.
ASPECT_TO_TYPES: dict[str, list[str]] = {
    # Triage menggabungkan transfer tertunda dan transaksi ditolak dalam satu aspek.
    "kualitas_transaksi": ["dana_tidak_masuk", "transaksi_gagal"],
    # Triage juga memasukkan "tidak bisa login" dan "rekening terblokir" ke aspek ini.
    # SOP-02.1 dan SOP-04.1 memuat aturan pembeda akun terkunci dan aplikasi error.
    "kualitas_sistem": ["aplikasi_error", "akun_terkunci"],
    # Mencakup juga "transaksi tidak dikenal"; diputuskan tetap ke akun_terkunci saja.
    "keamanan_privasi": ["akun_terkunci"],
    # Tidak punya padanan di PRD 7.1: tampilan, fitur, biaya, layanan CS,
    # informasi, dan komentar umum.
    "kemudahan_penggunaan": [],
    "fitur_inovasi": [],
    "biaya_risiko": [],
    "layanan_pelanggan": [],
    "kualitas_informasi": [],
    "umum": [],
}

TRIAGE_TIMEOUT_S = 10.0


class TriageError(RuntimeError):
    """Complaint Triage tidak bisa dihubungi atau membalas dengan respons tak valid."""


class TriageUnavailableError(TriageError):
    """Complaint Triage tidak bisa dihubungi sama sekali (koneksi ditolak, timeout)."""


def candidate_types_for(aspect: str) -> list[str]:
    """Petakan label aspek Triage ke kandidat jenis; label tak dikenal adalah error."""
    if aspect not in ASPECT_TO_TYPES:
        raise TriageError(f"Label aspek Triage tidak dikenal: {aspect!r}")
    return list(ASPECT_TO_TYPES[aspect])


def _post_classify(text: str, client: httpx.Client | None) -> TriageAnalysis:
    """Kirim teks ke /api/classify dan validasi responsnya dengan Pydantic."""
    url = load_settings().triage_api_url.rstrip("/") + "/api/classify"
    http = client or httpx.Client(timeout=TRIAGE_TIMEOUT_S)
    try:
        response = http.post(url, json={"text": text})
        response.raise_for_status()
        return TriageAnalysis.model_validate_json(response.content)
    except httpx.HTTPStatusError as exc:
        raise TriageError(
            f"Complaint Triage membalas HTTP {exc.response.status_code} dari {url}"
        ) from exc
    except httpx.HTTPError as exc:
        raise TriageUnavailableError(
            f"Complaint Triage tidak bisa dihubungi di {url}: {exc}"
        ) from exc
    except ValidationError as exc:
        raise TriageError(f"Respons Complaint Triage tidak sesuai skema: {exc}") from exc
    finally:
        if client is None:
            http.close()


def classify_complaint(text: str, client: httpx.Client | None = None) -> dict:
    """Klasifikasikan keluhan lewat Complaint Triage dan petakan ke jenis PRD 7.1.

    Melempar TriageError bila API gagal; tidak ada nilai default diam-diam.
    client hanya diisi oleh tes untuk menyuntikkan transport tiruan.
    """
    analysis = _post_classify(text, client)
    return {
        "aspect": analysis.aspect.label,
        "aspect_confidence": analysis.aspect.confidence,
        "sentiment": analysis.sentiment.label,
        "urgency": analysis.urgency.label,
        "urgency_confidence": analysis.urgency.confidence,
        "urgency_source": analysis.urgency.source,
        "needs_review": analysis.needs_review,
        "candidate_types": candidate_types_for(analysis.aspect.label),
        "model_version": analysis.model_version,
    }


def normalize_types(complaint_type: str | list[str] | None) -> list[str]:
    """Ubah parameter complaint_type menjadi daftar; jenis di luar PRD 7.1 adalah error."""
    if complaint_type is None:
        return []
    types = [complaint_type] if isinstance(complaint_type, str) else list(complaint_type)
    unknown = [t for t in types if t not in COMPLAINT_TYPES]
    if unknown:
        raise ValueError(f"Jenis keluhan tidak dikenal: {unknown}")
    return types


def build_search_sop_sql(include_internal: bool, filter_types: bool) -> str:
    """Susun SQL pencarian pasal.

    Pasal internal_only dikecualikan kecuali diminta. Bila filter_types, hanya
    pasal jenis yang diminta ditambah SOP-00 (complaint_type IS NULL) yang ikut.
    """
    conditions: list[str] = []
    if not include_internal:
        conditions.append("NOT internal_only")
    if filter_types:
        conditions.append("(complaint_type = ANY(%(types)s) OR complaint_type IS NULL)")
    where = f"WHERE {' AND '.join(conditions)}\n" if conditions else ""
    return (
        "SELECT section, title, content, 1 - (embedding <=> %(vec)s) AS similarity\n"
        "FROM sop_chunks\n"
        f"{where}"
        "ORDER BY embedding <=> %(vec)s\n"
        "LIMIT %(k)s"
    )


def search_sop(
    query: str,
    k: int = 4,
    include_internal: bool = False,
    complaint_type: str | list[str] | None = None,
) -> list[dict]:
    """Cari k pasal SOP paling mirip dengan query memakai cosine distance.

    complaint_type (satu jenis atau daftar kandidat) membatasi pencarian pada
    pasal jenis itu ditambah seluruh SOP-00. Pasal internal (PRD 7.3) tidak
    ikut kecuali include_internal=True. Urut dari similarity tertinggi.
    """
    types = normalize_types(complaint_type)
    vector = np.asarray(embed([query], role="query")[0])
    sql = build_search_sop_sql(include_internal, filter_types=bool(types))
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, {"vec": vector, "k": k, "types": types})
        rows = cur.fetchall()
    return [
        {"section": section, "title": title, "content": content, "similarity": float(sim)}
        for section, title, content, sim in rows
    ]


# Pasal tiap SOP kategori yang diambil berdasarkan nomor, bukan similarity.
# .1 "Definisi" untuk jalur kritis; .5 "Isi balasan" dan .6 "Hal yang tidak
# boleh dilakukan" sebagai panduan balasan.
DEFINITION_SUFFIX = ".1"
REPLY_GUIDE_SUFFIXES: tuple[str, str] = (".5", ".6")

SECTIONS_BY_SUFFIX_SQL = """
SELECT section, title, content
FROM sop_chunks
WHERE complaint_type = %(type)s AND right(section, length(%(suffix)s)) = ANY(%(suffixes)s)
ORDER BY section
"""


def sections_by_suffix(complaint_type: str, suffixes: tuple[str, ...]) -> list[dict]:
    """Ambil pasal satu jenis keluhan berdasarkan akhiran nomornya, misalnya ".5".

    Melempar LookupError bila jumlah pasal yang ditemukan tidak sama dengan yang diminta.
    """
    (ctype,) = normalize_types(complaint_type)
    params = {"type": ctype, "suffix": suffixes[0], "suffixes": list(suffixes)}
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(SECTIONS_BY_SUFFIX_SQL, params)
        rows = cur.fetchall()
    if len(rows) != len(suffixes):
        raise LookupError(
            f"Pasal {list(suffixes)} untuk {ctype} tidak lengkap: {len(rows)} dari {len(suffixes)}"
        )
    return [{"section": sec, "title": title, "content": content} for sec, title, content in rows]


def get_reply_guide(complaint_type: str) -> list[dict]:
    """Pasal "Isi balasan" dan "Hal yang tidak boleh dilakukan" satu jenis keluhan."""
    return sections_by_suffix(complaint_type, REPLY_GUIDE_SUFFIXES)


def get_definition(complaint_type: str) -> dict:
    """Pasal "Definisi" satu jenis keluhan; dipakai jalur kritis untuk memilih kategori."""
    return sections_by_suffix(complaint_type, (DEFINITION_SUFFIX,))[0]


FIND_SIMILAR_SQL = """
SELECT text, decision, route_to, 1 - (embedding <=> %(vec)s) AS similarity
FROM v_past_cases
ORDER BY embedding <=> %(vec)s
LIMIT %(k)s
"""


def find_similar_cases(text: str, k: int = 3) -> list[dict]:
    """Cari k kasus lampau paling mirip dari v_past_cases.

    Keluhan dibandingkan dengan keluhan, jadi keduanya memakai role "query";
    embedding di tabel complaints harus dibuat dengan role yang sama.
    Mengembalikan daftar kosong bila belum ada kasus lampau.
    """
    vector = np.asarray(embed([text], role="query")[0])
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(FIND_SIMILAR_SQL, {"vec": vector, "k": k})
        rows = cur.fetchall()
    return [
        {"text": t, "decision": decision, "route_to": route_to, "similarity": float(sim)}
        for t, decision, route_to, sim in rows
    ]
