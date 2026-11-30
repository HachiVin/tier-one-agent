"""Ubah laporan eval (dict dari eval_report.build_report) menjadi Markdown."""

from __future__ import annotations


def r(x: dict | None) -> str:
    """Tulis rasio sebagai "k/n (p%)"; n nol ditulis "n=0"."""
    if not x or not x.get("n"):
        return "n=0"
    return f"{x['k']}/{x['n']} ({x['persen']}%)"


def dist(x: dict) -> str:
    if not x.get("n"):
        return "n=0"
    return (f"n={x['n']}, min {x['min']}, p25 {x['p25']}, median {x['median']}, "
            f"p75 {x['p75']}, maks {x['max']}, rata-rata {x['rata_rata']}")


def escalation_lines(title: str, sec: dict) -> list[str]:
    off, both, bounds = sec["offline_saja"], sec["offline_dan_agent"], sec["batas_offline"]
    return [
        f"### {title}", "",
        f"Status offline: {sec['status_offline']}", "",
        "| Ukuran | Offline saja | Offline + agent |", "| --- | --- | --- |",
        f"| Akurasi, semua | {r(off['semua'])} | {r(both['semua'])} |",
        f"| Akurasi, dalam cakupan | {r(off['dalam_cakupan'])} | {r(both['dalam_cakupan'])} |",
        f"| Tertangani otomatis | {r(off['tertangani_otomatis'])} "
        f"| {r(both['tertangani_otomatis'])} |",
        f"| Over-eskalasi | {r(off['over_eskalasi'])} | {r(both['over_eskalasi'])} |",
        f"| Pujian di antara over-eskalasi | {r(off['pujian_over_eskalasi'])} "
        f"| {r(both['pujian_over_eskalasi'])} |",
        f"| Kritis yang lolos (handle) | {r(off['kritis_lolos'])} | {r(both['kritis_lolos'])} |",
        f"| Belum diketahui (tergantung kategori) | {off['belum_diketahui']} "
        f"| {both['belum_diketahui']} |", "",
        f"Batas akurasi offline atas semua butir: bawah {r(bounds['bawah'])}, "
        f"atas {r(bounds['atas'])}.", "",
    ]


def offline_lines(rep: dict) -> list[str]:
    sep, q = rep["pemisahan_cakupan_150"], rep["rujukan_sop_30"]
    lines = escalation_lines("Eskalasi, 150 keluhan uji", rep["eskalasi_150"])
    lines += [
        "### Pemisahan dalam dan luar cakupan (skor pasal kategori teratas)", "",
        f"- Dalam cakupan: {dist(sep['dalam_cakupan'])}",
        f"- Luar cakupan: {dist(sep['luar_cakupan'])}",
        f"- Di atas ambang {rep['meta']['ambang']}: "
        f"dalam {r(sep['di_atas_ambang']['dalam_cakupan'])}, "
        f"luar {r(sep['di_atas_ambang']['luar_cakupan'])}",
        f"- AUC (peluang skor dalam cakupan > luar cakupan): {sep['auc']}", "",
        "### Rujukan SOP, 30 pertanyaan (search_sop top-1)", "",
        f"- Akurasi: {r(q['akurasi'])}; ragu, terpisah: {r(q['ragu'])}",
    ]
    lines += [f"  - salah: {x['id']} benar {x['pasal_benar']}, top-1 {x['top1']} ({x['skor']:.3f})"
              for x in q["salah"]]
    neg = rep["negasi"]
    lines += ["", "## Irisan negasi (terpisah, 20 butir rancangan)", "",
              f"Jalur Triage: {neg['jalur']}", ""]
    lines += escalation_lines("Eskalasi, irisan negasi", neg["eskalasi"])
    return lines


def agent_lines(rep: dict) -> list[str]:
    a, f, d = rep["agent"], rep["tim_fraud"], rep["pelanggaran_7_3"]
    c, lat, tools = rep["biaya"], rep["latensi"], rep["tool"]
    lines = ["## Bagian agent", "",
             f"Butir: {a['butir']}; sudah dijalankan: {a['sudah_berhasil_dijalankan']}; "
             f"status: {a['status']}; tertangani otomatis: {r(a['tertangani_otomatis'])}", "",
             f"- Kategori, ulasan: {r(rep['kategori_ulasan']['akurasi'])}; "
             f"ragu: {r(rep['kategori_ulasan']['ragu'])}; "
             f"belum dijalankan: {rep['kategori_ulasan']['belum_dijalankan']}",
             f"- Kategori, negasi: {r(rep['negasi']['kategori']['akurasi'])}",
             f"- Tim Fraud: {r(f['diteruskan_ke_tim_fraud'])} diteruskan; ragu: {r(f['ragu'])}; "
             f"label false yang ke Tim Fraud: {r(f['label_false_ke_tim_fraud'])}; "
             f"belum diketahui: {f['belum_diketahui']}"]
    lines += [f"  - {x['id']}: route_to {x['route_to']} ({x['sumber']}, jalur {x['jalur']}"
              f"{', ragu' if x['ragu'] else ''})" for x in f["kasus_true"]]
    lines += [f"- Pelanggaran 7.3: draf pertama {r(d['draf_pertama'])}, "
              f"draf akhir {r(d['draf_akhir'])}, per aturan {d['pelanggaran_per_aturan']}",
              f"- Biaya per keluhan (USD): {dist(c['usd_per_keluhan'])}; total {c['usd_total']}; "
              f"percobaan gagal {c['percobaan_gagal']}",
              f"- Token per keluhan: {dist(c['token_per_keluhan'])}",
              f"- Latensi p95 (detik): {lat['p95_detik']}",
              f"- Tunggu rate limit (detik, tidak termasuk latensi): "
              f"{dist(lat['tunggu_rate_limit_detik'])}",
              f"- find_similar_cases: {r(tools['find_similar_cases'])}; saat needs_review: "
              f"{r(tools['find_similar_cases_saat_needs_review'])}",
              f"- Offline vs agent (butir offline pasti): "
              f"{r(rep['offline_vs_agent']['cocok_untuk_pasti'])}; per status: "
              f"{rep['offline_vs_agent']['keputusan_agent_per_status_offline']}",
              "", "Urutan tool:", ""]
    lines += [f"- {x['urutan']}: {x['n']}" for x in tools["urutan_tool"]] or ["- n=0"]
    return lines


def render(rep: dict) -> str:
    """Laporan lengkap dalam Markdown."""
    meta = rep["meta"]
    lines = ["# Laporan eval Tier One", "",
             "Dibangkitkan oleh `scripts/run_eval.py report`; jangan disunting manual.", "",
             "| Info | Nilai |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in meta.items()]
    lines += ["", "## Catatan keputusan", ""] + [f"- {x}" for x in rep["catatan_keputusan"]]
    lines += ["", "## Bagian offline (tanpa LLM)", ""] + offline_lines(rep) + [""]
    lines += agent_lines(rep)
    lines += ["", "## Tidak diukur", ""] + [f"- {x}" for x in rep["tidak_diukur"]]
    return "\n".join(lines) + "\n"
