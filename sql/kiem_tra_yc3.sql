-- Kịch bản SQL trình diễn trực tiếp trên pgAdmin khi vấn đáp CSDL Đa phương tiện
-- Phiên bản: report-90-v6 (8 bảng chuẩn 3NF + 2 Views + chỉ mục đa chiều GiST cube 90D)

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- 1. Tổng quan 8 bảng vật lý và số dòng thực tế
SELECT 'instruments' AS table_name, COUNT(*) AS row_count FROM public.instruments
UNION ALL SELECT 'techniques', COUNT(*) FROM public.techniques
UNION ALL SELECT 'audio_files', COUNT(*) FROM public.audio_files
UNION ALL SELECT 'audio_features', COUNT(*) FROM public.audio_features
UNION ALL SELECT 'feature_catalog', COUNT(*) FROM public.feature_catalog
UNION ALL SELECT 'feature_scaler', COUNT(*) FROM public.feature_scaler
UNION ALL SELECT 'query_logs', COUNT(*) FROM public.query_logs
UNION ALL SELECT 'index_state', COUNT(*) FROM public.index_state;

-- 2. Toàn bộ khóa ngoại (Foreign Keys) đang được PostgreSQL thực thi
SELECT conrelid::regclass AS source_table,
       conname AS constraint_name,
       pg_get_constraintdef(oid) AS definition,
       convalidated
FROM pg_constraint
WHERE contype = 'f'
  AND connamespace = 'public'::regnamespace
ORDER BY source_table, conname;

-- 3. Toàn bộ chỉ mục (bao gồm chỉ mục đa chiều GiST trên embedding_cube)
SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN (
    'instruments', 'techniques', 'audio_files', 'audio_features',
    'feature_catalog', 'feature_scaler', 'query_logs', 'index_state'
  )
ORDER BY tablename, indexname;

-- 4. Từ điển 90 đặc trưng ngay trong CSDL: tóm tắt theo nhóm và vai trò (Tương đồng / Phân biệt)
SELECT group_name, role, COUNT(*) AS dimensions,
       MIN(dim_index) || '–' || MAX(dim_index) AS dim_range
FROM public.feature_catalog
GROUP BY group_name, role
ORDER BY MIN(dim_index);

-- 4b. Tra cứu trực tiếp cột DB, công thức và mục đích của 14 đặc trưng vật lý (chiều 77–90)
SELECT dim_index, column_name, feature_name, role, unit, formula, purpose
FROM public.feature_catalog
WHERE dim_index BETWEEN 77 AND 90
ORDER BY dim_index;

-- 5. Xem nhanh 7 nhạc cụ đại diện qua View v_audio_summary (tên cột & đơn vị rõ ràng)
SELECT file_id, instrument_name, excitation_method, pitch, dynamics, technique_name,
       duration_s, centroid_mean_hz, rolloff_mean_hz, flux_mean,
       zcr_mean, flatness_mean, attack_time_s, attack_slope, tail_ratio, onset_count
FROM public.v_audio_summary
WHERE file_id IN ('VN_001', 'VA_001', 'VC_001', 'DB_001', 'GT_001', 'BJ_001', 'MD_001')
ORDER BY excitation_method, centroid_mean_hz;

-- 6. Hồ sơ đặc trưng trung bình theo từng nhạc cụ (chứng minh YC1–YC2 bằng số liệu DB)
SELECT * FROM public.v_instrument_profile;

-- 7. Thử nghiệm truy vấn KNN 5 bản thu giống VN_001 nhất ngay trong PostgreSQL
--    (GiST cube <-> đối chiếu với hàm Exact Cosine cosine_similarity_arr)
WITH q AS (
  SELECT embedding, embedding_cube
  FROM public.audio_features
  WHERE file_id = 'VN_001'
)
SELECT af.file_id, af.instrument_name, af.excitation_method, af.pitch, af.technique_name,
       ROUND((f.embedding_cube <-> q.embedding_cube)::numeric, 6) AS l2_dist_gist,
       ROUND(public.cosine_similarity_arr(f.embedding, q.embedding)::numeric, 6) AS exact_cosine,
       ROUND((1 - POWER(f.embedding_cube <-> q.embedding_cube, 2) / 2.0)::numeric, 6) AS cos_from_l2
FROM public.audio_features f
JOIN public.audio_files af ON af.file_id = f.file_id
CROSS JOIN q
WHERE f.feature_version = 'report-90-v6'
ORDER BY f.embedding_cube <-> q.embedding_cube ASC, af.file_id ASC
LIMIT 5;

-- 8. Kiểm chứng thực thi EXPLAIN ANALYZE với chỉ mục GiST cube
EXPLAIN (ANALYZE, BUFFERS)
SELECT f.file_id, f.embedding_cube <-> (SELECT embedding_cube FROM public.audio_features WHERE file_id = 'VN_001') AS dist
FROM public.audio_features f
WHERE f.feature_version = 'report-90-v6'
ORDER BY dist ASC
LIMIT 5;

-- 9. Lịch sử truy vấn gần nhất đã ghi vào query_logs
SELECT query_id, queried_at, query_filename, search_method,
       candidate_count, ROUND(processing_ms::numeric, 2) AS db_ms,
       top1_file_id, ROUND(top1_similarity::numeric, 6) AS top1_cosine
FROM public.query_logs
ORDER BY queried_at DESC, query_id DESC
LIMIT 10;

COMMIT;
