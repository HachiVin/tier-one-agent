-- Tier One — skema database
-- Jalankan sekali: docker exec -i pg psql -U postgres -d tierone -f -

CREATE EXTENSION IF NOT EXISTS vector;

-- Keluhan masuk, beserta hasil klasifikasi dari Complaint Triage.
CREATE TABLE IF NOT EXISTS complaints (
    id            BIGSERIAL PRIMARY KEY,
    external_id   TEXT UNIQUE,              -- id asal, untuk mencegah pemrosesan ganda
    text          TEXT        NOT NULL,
    source        TEXT        NOT NULL DEFAULT 'webhook',
    received_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    aspect        TEXT,                     -- diisi tool classify_complaint
    sentiment     TEXT,
    urgency       TEXT,
    confidence    REAL,
    -- Embedding teks keluhan. Dipakai find_similar_cases untuk mencari
    -- keluhan lampau yang mirip. Dimensi harus sama dengan sop_chunks.
    embedding     vector(384)
);

-- Keputusan akhir agent atas satu keluhan. Satu baris per keluhan.
CREATE TABLE IF NOT EXISTS actions (
    id            BIGSERIAL PRIMARY KEY,
    complaint_id  BIGINT      NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    decision      TEXT        NOT NULL CHECK (decision IN ('handle', 'escalate')),
    route_to      TEXT,                     -- unit penerusan (SOP-00.3); terisi untuk setiap keluhan
    reason        TEXT        NOT NULL,     -- alasan keputusan, bahasa manusia
    draft_reply   TEXT,                     -- NULL bila dieskalasi
    sop_refs      TEXT[]      NOT NULL DEFAULT '{}',
    guard_flags   TEXT[]      NOT NULL DEFAULT '{}',  -- pelanggaran larangan PRD 7.3
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Jejak audit per langkah agent. Inti dari observability project ini.
CREATE TABLE IF NOT EXISTS agent_steps (
    id            BIGSERIAL PRIMARY KEY,
    complaint_id  BIGINT      NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    step_no       INT         NOT NULL,
    tool          TEXT,                     -- NULL bila langkah berpikir tanpa tool
    tool_input    JSONB,
    tool_output   JSONB,
    tokens_in     INT         NOT NULL DEFAULT 0,
    tokens_out    INT         NOT NULL DEFAULT 0,
    latency_ms    INT         NOT NULL DEFAULT 0,
    error         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (complaint_id, step_no)
);

-- Potongan dokumen SOP beserta embedding-nya.
-- Dimensi 384 mengikuti model embedding multilingual kecil.
-- Kalau ganti model, ubah angka ini dan ingest ulang.
CREATE TABLE IF NOT EXISTS sop_chunks (
    id            BIGSERIAL PRIMARY KEY,
    doc           TEXT        NOT NULL,     -- nama berkas SOP
    section       TEXT        NOT NULL,     -- nomor pasal, dipakai sebagai rujukan
    title         TEXT        NOT NULL,
    content       TEXT        NOT NULL,
    complaint_type TEXT,                    -- salah satu dari empat jenis di PRD 7.1
    -- Pasal yang isinya tidak boleh dikutip ke nasabah (PRD 7.3), misalnya
    -- target waktu internal. search_sop mengecualikannya secara default.
    internal_only BOOLEAN     NOT NULL DEFAULT false,
    embedding     vector(384) NOT NULL,
    UNIQUE (doc, section)
);

-- Migrasi untuk database yang dibuat sebelum kolom internal_only ada.
ALTER TABLE sop_chunks ADD COLUMN IF NOT EXISTS internal_only BOOLEAN NOT NULL DEFAULT false;

-- Migrasi: penerusan dipisah dari eskalasi. Setiap keluhan diteruskan ke unit,
-- jadi escalate_to diganti route_to. View di bawah dibuat ulang karena nama
-- kolom view tidak ikut berubah saat kolom tabel di-rename.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'actions' AND column_name = 'escalate_to') THEN
        ALTER TABLE actions RENAME COLUMN escalate_to TO route_to;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_complaints_received ON complaints (received_at DESC);
CREATE INDEX IF NOT EXISTS idx_actions_complaint   ON actions (complaint_id);
CREATE INDEX IF NOT EXISTS idx_steps_complaint     ON agent_steps (complaint_id, step_no);

-- Index pencarian vektor. Pakai cosine distance.
CREATE INDEX IF NOT EXISTS idx_sop_embedding
    ON sop_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_complaints_embedding
    ON complaints USING hnsw (embedding vector_cosine_ops);

-- Kasus lampau untuk find_similar_cases: hanya riwayat kasus (source='riwayat'),
-- dibangun oleh scripts/build_history.py dari ulasan di luar sampel eval.
-- Keluhan dari webhook dan run eval sengaja tidak ikut, supaya butir eval tidak
-- melihat keputusan agent atas butir lain (izin pengguna, rencana eval #4).
DROP VIEW IF EXISTS v_past_cases;
CREATE VIEW v_past_cases AS
SELECT c.id,
       c.text,
       c.urgency,
       c.embedding,
       a.decision,
       a.route_to,
       a.sop_refs,
       a.created_at
FROM complaints c
JOIN actions a ON a.complaint_id = c.id
WHERE c.embedding IS NOT NULL
  AND c.source = 'riwayat';

-- Ringkasan untuk dashboard dan eval.
DROP VIEW IF EXISTS v_handling;
CREATE VIEW v_handling AS
SELECT c.id,
       c.text,
       c.urgency,
       c.confidence,
       a.decision,
       a.route_to,
       a.sop_refs,
       a.guard_flags,
       a.created_at,
       (SELECT count(*)              FROM agent_steps s WHERE s.complaint_id = c.id) AS steps,
       (SELECT coalesce(sum(s.tokens_in + s.tokens_out), 0)
                                     FROM agent_steps s WHERE s.complaint_id = c.id) AS tokens,
       (SELECT coalesce(sum(s.latency_ms), 0)
                                     FROM agent_steps s WHERE s.complaint_id = c.id) AS latency_ms
FROM complaints c
JOIN actions a ON a.complaint_id = c.id;