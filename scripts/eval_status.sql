-- Progres run agent eval, dibaca langsung dari database (tidak mengganggu run).
-- Pemakaian (PowerShell):
--   Get-Content scripts\eval_status.sql | docker exec -i pg psql -U postgres -d tierone
-- Set agent final: 65 butir. Butir selesai = punya baris actions atau berhenti di batas langkah.
WITH attempts AS (
    SELECT c.id, split_part(c.external_id, ':', 2) AS item, c.received_at,
           EXISTS (SELECT 1 FROM actions a WHERE a.complaint_id = c.id)
           OR EXISTS (SELECT 1 FROM agent_steps s WHERE s.complaint_id = c.id
                      AND s.error = 'batas langkah tercapai') AS final
    FROM complaints c WHERE c.source = 'eval'
)
SELECT count(DISTINCT item) FILTER (WHERE final)        AS butir_selesai,
       65 - count(DISTINCT item) FILTER (WHERE final)   AS butir_sisa,
       count(*) FILTER (WHERE NOT final)                AS percobaan_gagal,
       max(received_at) AT TIME ZONE 'Asia/Jakarta'     AS percobaan_terakhir_wib
FROM attempts;

-- Token Groq terpakai: hari ini (WIB) dan 24 jam terakhir. Batas free tier 200.000 per hari.
SELECT coalesce(sum(s.tokens_in + s.tokens_out) FILTER (
           WHERE s.created_at >= (date_trunc('day', now() AT TIME ZONE 'Asia/Jakarta')
                                  AT TIME ZONE 'Asia/Jakarta')), 0) AS token_hari_ini_wib,
       coalesce(sum(s.tokens_in + s.tokens_out) FILTER (
           WHERE s.created_at >= now() - interval '24 hours'), 0)    AS token_24_jam
FROM agent_steps s JOIN complaints c ON c.id = s.complaint_id
WHERE c.source = 'eval';
