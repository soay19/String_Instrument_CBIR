-- Lược đồ CSDL đa phương tiện cho hệ lưu trữ & tìm kiếm tiếng nhạc cụ bộ dây (String Instrument CBIR)
-- Phiên bản đặc trưng: report-90-v6 (90 chiều, chuẩn hóa 3NF gồm 8 bảng + 2 Views + chỉ mục đa chiều GiST cube)

CREATE EXTENSION IF NOT EXISTS cube;

-- Migration idempotent: nếu còn lược đồ cũ (chưa có bảng audio_features hoặc thiếu audio_files.instrument_name),
-- xoá bảng cũ để khởi tạo lại sạch sẽ theo lược đồ 8 bảng chuẩn 3NF.
DO $migration$
BEGIN
  IF to_regclass(format('%I.audio_files', current_schema())) IS NOT NULL
     AND (
       to_regclass(format('%I.audio_features', current_schema())) IS NULL
       OR NOT EXISTS (
         SELECT 1 FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'audio_files'
           AND column_name = 'instrument_name'
       )
     ) THEN
    DROP TABLE IF EXISTS audio_files, feature_scaler, index_state CASCADE;
  END IF;
END
$migration$;

-- 1. Danh mục nhạc cụ bộ dây (chuẩn 3NF, tránh lặp chuỗi trên audio_files)
CREATE TABLE IF NOT EXISTS instruments (
  name TEXT PRIMARY KEY,
  family TEXT NOT NULL DEFAULT 'Strings',
  primary_excitation TEXT NOT NULL CHECK (primary_excitation IN ('Bowed', 'Plucked')),
  typical_pitch_range TEXT,
  acoustic_notes TEXT
);
COMMENT ON TABLE instruments IS 'Danh mục 7 nhạc cụ bộ dây tham chiếu trong bộ dữ liệu (tách khỏi audio_files để đạt chuẩn 3NF).';
COMMENT ON COLUMN instruments.primary_excitation IS 'Cơ chế kích âm đặc trưng của nhạc cụ: Bowed (kéo vĩ) hoặc Plucked (gảy).';

-- 2. Danh mục kỹ thuật biểu diễn
CREATE TABLE IF NOT EXISTS techniques (
  name TEXT PRIMARY KEY,
  description TEXT
);
COMMENT ON TABLE techniques IS 'Danh mục các kỹ thuật biểu diễn xuất hiện trong kho bản thu.';

-- 3. Tham số chuẩn hóa và trọng số khối theo phiên bản đặc trưng
CREATE TABLE IF NOT EXISTS feature_scaler (
  feature_version TEXT PRIMARY KEY,
  dimensions INTEGER NOT NULL DEFAULT 90 CHECK (dimensions = 90),
  mean REAL[] NOT NULL CHECK (array_length(mean, 1) = 90),
  scale REAL[] NOT NULL CHECK (array_length(scale, 1) = 90),
  log_dims INTEGER[] NOT NULL,
  group_weights JSONB NOT NULL,
  sample_count INTEGER NOT NULL CHECK (sample_count > 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE feature_scaler IS 'Tham số chuẩn hóa Z-score (trong miền sau biến đổi T) và trọng số 9 nhóm con dùng chung cho kho và truy vấn.';
COMMENT ON COLUMN feature_scaler.log_dims IS 'Chỉ số chiều (đánh số từ 1) áp dụng biến đổi T(x) = log1p(x) trước khi chuẩn hóa Z-score.';

-- 4. Bảng đối tượng âm thanh và metadata (lưu đường dẫn tệp, không nhúng BLOB)
CREATE TABLE IF NOT EXISTS audio_files (
  file_id TEXT PRIMARY KEY,
  relative_path TEXT NOT NULL UNIQUE,
  new_name TEXT NOT NULL,
  original_name TEXT NOT NULL,
  instrument_name TEXT NOT NULL REFERENCES instruments(name),
  excitation_method TEXT NOT NULL CHECK (excitation_method IN ('Bowed', 'Plucked')),
  pitch TEXT,
  dynamics TEXT,
  technique_name TEXT REFERENCES techniques(name),
  duration_s DOUBLE PRECISION CHECK (duration_s > 0),
  sample_rate INTEGER NOT NULL DEFAULT 22050,
  file_size_bytes BIGINT,
  sha256 TEXT,
  drive_file_id TEXT,
  view_url TEXT,
  indexed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS audio_files_instrument_idx ON audio_files(instrument_name);
CREATE INDEX IF NOT EXISTS audio_files_technique_idx ON audio_files(technique_name);
CREATE INDEX IF NOT EXISTS audio_files_excitation_idx ON audio_files(excitation_method);
COMMENT ON TABLE audio_files IS 'Quản lý đối tượng âm thanh (đường dẫn tệp trên đĩa, hash toàn vẹn và siêu dữ liệu). Không lưu BLOB để tránh phình CSDL và hỗ trợ stream HTTP Range.';
COMMENT ON COLUMN audio_files.excitation_method IS 'Cơ chế kích âm thực tế của từng bản thu (ví dụ: Viola có 70 bản Bowed và 5 bản Plucked/pizzicato).';

-- 5. Bảng lưu trữ đặc trưng âm thanh tường minh + vector chỉ mục đa chiều GiST (cube)
CREATE TABLE IF NOT EXISTS audio_features (
  file_id TEXT PRIMARY KEY REFERENCES audio_files(file_id) ON DELETE CASCADE,
  feature_version TEXT NOT NULL REFERENCES feature_scaler(feature_version),
  -- Nhóm Tương đồng (76 chiều: MFCC, Delta MFCC, Chroma)
  mfcc_mean REAL[] NOT NULL CHECK (array_length(mfcc_mean, 1) = 13),
  mfcc_std REAL[] NOT NULL CHECK (array_length(mfcc_std, 1) = 13),
  delta_mfcc_mean REAL[] NOT NULL CHECK (array_length(delta_mfcc_mean, 1) = 13),
  delta_mfcc_std REAL[] NOT NULL CHECK (array_length(delta_mfcc_std, 1) = 13),
  chroma_mean REAL[] NOT NULL CHECK (array_length(chroma_mean, 1) = 12),
  chroma_std REAL[] NOT NULL CHECK (array_length(chroma_std, 1) = 12),
  -- Nhóm Phân biệt miền phổ (10 chiều)
  centroid_mean_hz DOUBLE PRECISION NOT NULL,
  centroid_std_hz DOUBLE PRECISION NOT NULL,
  rolloff_mean_hz DOUBLE PRECISION NOT NULL,
  rolloff_std_hz DOUBLE PRECISION NOT NULL,
  flux_mean DOUBLE PRECISION NOT NULL,
  flux_std DOUBLE PRECISION NOT NULL,
  zcr_mean DOUBLE PRECISION NOT NULL,
  zcr_std DOUBLE PRECISION NOT NULL,
  flatness_mean DOUBLE PRECISION NOT NULL,
  flatness_std DOUBLE PRECISION NOT NULL,
  -- Nhóm Phân biệt miền thời gian (4 chiều)
  attack_time_s DOUBLE PRECISION NOT NULL,
  attack_slope DOUBLE PRECISION NOT NULL,
  tail_ratio DOUBLE PRECISION NOT NULL,
  onset_count DOUBLE PRECISION NOT NULL,
  -- Vector tổng hợp & chỉ mục đa chiều
  features_raw REAL[] NOT NULL CHECK (array_length(features_raw, 1) = 90),
  feature_valid BOOLEAN[] NOT NULL CHECK (array_length(feature_valid, 1) = 90),
  embedding REAL[] NOT NULL CHECK (array_length(embedding, 1) = 90),
  embedding_cube cube NOT NULL CHECK (cube_dim(embedding_cube) = 90),
  extracted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS audio_features_version_idx ON audio_features(feature_version);
CREATE INDEX IF NOT EXISTS audio_features_embedding_gist_idx ON audio_features USING gist (embedding_cube);
COMMENT ON TABLE audio_features IS 'Lưu tách cột đặc trưng tường minh (dễ tra cứu & giải thích khi vấn đáp) cùng vector 90 chiều đã chuẩn hóa L2 và chỉ mục đa chiều GiST trên kiểu cube.';
COMMENT ON COLUMN audio_features.embedding_cube IS 'Biểu diễn vector đơn vị 90 chiều kiểu PostgreSQL cube có chỉ mục GiST. Với vector chuẩn L2, khoảng cách Euclid d <-> tương đương tuyệt đối với Cosine: cos = 1 - d^2 / 2.';
COMMENT ON COLUMN audio_features.feature_valid IS 'Mặt nạ đánh dấu từng chiều đo trực tiếp được (true) hay phải điền thiếu từ trung bình kho (false), ví dụ attack_slope khi attack_time_s = 0.';

-- 6. Từ điển đặc trưng ngay trong CSDL (90 chiều)
CREATE TABLE IF NOT EXISTS feature_catalog (
  dim_index INTEGER PRIMARY KEY CHECK (dim_index BETWEEN 1 AND 90),
  column_name TEXT NOT NULL,
  feature_name TEXT NOT NULL,
  group_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('Tương đồng', 'Phân biệt')),
  unit TEXT NOT NULL,
  formula TEXT NOT NULL,
  purpose TEXT NOT NULL
);
COMMENT ON TABLE feature_catalog IS 'Từ điển mô tả đủ 90 chiều đặc trưng: ánh xạ chiều -> cột DB, nhóm, vai trò (Tương đồng / Phân biệt), đơn vị, công thức và mục đích.';

-- 7. Nhật ký truy vấn demo (chỉ lưu siêu dữ liệu kết quả, không lưu tệp âm thanh tải lên)
CREATE TABLE IF NOT EXISTS query_logs (
  query_id BIGSERIAL PRIMARY KEY,
  queried_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  query_filename TEXT NOT NULL,
  query_duration_s DOUBLE PRECISION,
  feature_version TEXT NOT NULL REFERENCES feature_scaler(feature_version),
  search_method TEXT NOT NULL,
  candidate_count INTEGER NOT NULL,
  processing_ms DOUBLE PRECISION NOT NULL,
  top1_file_id TEXT REFERENCES audio_files(file_id) ON DELETE SET NULL,
  top1_similarity DOUBLE PRECISION,
  top5_results JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS query_logs_queried_at_idx ON query_logs(queried_at DESC);
COMMENT ON TABLE query_logs IS 'Ghi lại lịch sử truy vấn tìm kiếm tương đồng phục vụ kiểm chứng và demo. Không lưu tệp âm thanh truy vấn để tiết kiệm dung lượng.';
COMMENT ON COLUMN query_logs.processing_ms IS 'Thời gian thực thi câu SQL tìm kiếm Top-5 (ms).';

-- 8. Trạng thái lập chỉ mục hệ thống
CREATE TABLE IF NOT EXISTS index_state (
  name TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE index_state IS 'Lưu cờ trạng thái quá trình lập chỉ mục dữ liệu (ví dụ dataset_indexed = complete).';

-- Hàm SQL tính tích vô hướng / Cosine Similarity chính xác trên 2 mảng REAL[] đã chuẩn hóa L2
CREATE OR REPLACE FUNCTION cosine_similarity_arr(a REAL[], b REAL[])
RETURNS DOUBLE PRECISION
LANGUAGE SQL
IMMUTABLE
STRICT
PARALLEL SAFE
AS $$
  SELECT COALESCE(SUM((x * y)::DOUBLE PRECISION), 0.0)
  FROM unnest(a, b) AS t(x, y);
$$;
COMMENT ON FUNCTION cosine_similarity_arr(REAL[], REAL[]) IS 'Tính Cosine Similarity (tích vô hướng vì vector đã chuẩn hóa L2) trực tiếp trong PostgreSQL để đối chiếu với chỉ mục GiST cube.';

-- View 1: Tổng quan từng bản thu kèm các đặc trưng vật lý dễ đọc
CREATE OR REPLACE VIEW v_audio_summary AS
SELECT
  af.file_id,
  af.new_name,
  af.instrument_name,
  af.excitation_method,
  af.pitch,
  af.dynamics,
  af.technique_name,
  ROUND(af.duration_s::numeric, 2) AS duration_s,
  ROUND(f.centroid_mean_hz::numeric, 2) AS centroid_mean_hz,
  ROUND(f.rolloff_mean_hz::numeric, 2) AS rolloff_mean_hz,
  ROUND(f.flux_mean::numeric, 2) AS flux_mean,
  ROUND(f.zcr_mean::numeric, 4) AS zcr_mean,
  ROUND(f.flatness_mean::numeric, 4) AS flatness_mean,
  ROUND(f.attack_time_s::numeric, 4) AS attack_time_s,
  ROUND(f.attack_slope::numeric, 2) AS attack_slope,
  ROUND(f.tail_ratio::numeric, 5) AS tail_ratio,
  ROUND(f.onset_count::numeric, 1) AS onset_count,
  f.feature_version
FROM audio_files af
JOIN instruments i ON i.name = af.instrument_name
JOIN audio_features f ON f.file_id = af.file_id;
COMMENT ON VIEW v_audio_summary IS 'Góc nhìn tổng hợp mỗi bản thu kèm các đặc trưng vật lý tường minh (Hz, giây, onset) để trình diễn nhanh trong pgAdmin.';

-- View 2: Hồ sơ đặc trưng trung bình theo từng nhạc cụ (chứng minh sự giống & khác nhau YC1-YC2)
CREATE OR REPLACE VIEW v_instrument_profile AS
SELECT
  af.instrument_name,
  i.primary_excitation,
  COUNT(*) AS sample_count,
  ROUND(AVG(af.duration_s)::numeric, 2) AS avg_duration_s,
  ROUND(AVG(f.centroid_mean_hz)::numeric, 1) AS avg_centroid_hz,
  ROUND(AVG(f.rolloff_mean_hz)::numeric, 1) AS avg_rolloff_hz,
  ROUND(AVG(f.flux_mean)::numeric, 1) AS avg_flux,
  ROUND(AVG(f.zcr_mean)::numeric, 4) AS avg_zcr,
  ROUND(AVG(f.flatness_mean)::numeric, 4) AS avg_flatness,
  ROUND(AVG(f.attack_time_s)::numeric, 4) AS avg_attack_s,
  ROUND(AVG(f.tail_ratio)::numeric, 5) AS avg_tail_ratio,
  ROUND(AVG(f.onset_count)::numeric, 2) AS avg_onset_count
FROM audio_files af
JOIN instruments i ON i.name = af.instrument_name
JOIN audio_features f ON f.file_id = af.file_id
GROUP BY af.instrument_name, i.primary_excitation
ORDER BY i.primary_excitation, avg_centroid_hz;
COMMENT ON VIEW v_instrument_profile IS 'Thống kê đặc trưng trung bình theo từng loại nhạc cụ và nhóm kích âm Bowed/Plucked trực tiếp từ dữ liệu đã lưu trong PostgreSQL.';
