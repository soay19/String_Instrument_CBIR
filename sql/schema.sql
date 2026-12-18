-- Mỗi hàng lưu đường dẫn âm thanh, metadata, vector thô đã điền và vector dùng xếp hạng.
CREATE TABLE IF NOT EXISTS audio_files (
  file_id TEXT PRIMARY KEY,
  relative_path TEXT NOT NULL UNIQUE,
  new_name TEXT,
  original_name TEXT,
  instrument TEXT NOT NULL DEFAULT 'Unknown',
  family TEXT,
  excitation_method TEXT,
  pitch TEXT,
  dynamics TEXT,
  technique TEXT,
  drive_file_id TEXT,
  view_url TEXT,
  duration_s DOUBLE PRECISION,
  sample_rate INTEGER NOT NULL,
  feature_version TEXT NOT NULL,
  features_raw REAL[] NOT NULL,
  embedding REAL[] NOT NULL,
  indexed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (array_length(features_raw, 1) = 90),
  CONSTRAINT audio_files_ranking_dimensions_check CHECK (
    cardinality(embedding) = CASE WHEN feature_version = 'report-86-v4' THEN 86 ELSE 90 END
  )
);
CREATE INDEX IF NOT EXISTS audio_files_instrument_idx ON audio_files(instrument);
-- Cập nhật được CSDL cũ. Lượt lập chỉ mục v3 ghi mặt nạ đo được trước khi điền giá trị.
ALTER TABLE audio_files ADD COLUMN IF NOT EXISTS feature_valid BOOLEAN[]
  NOT NULL DEFAULT array_fill(TRUE, ARRAY[90])
  CHECK (array_length(feature_valid, 1) = 90);
-- Lưu thống kê của kho để chuẩn hoá file truy vấn với cùng tham số.
CREATE TABLE IF NOT EXISTS feature_scaler (
  feature_version TEXT PRIMARY KEY,
  mean REAL[] NOT NULL CHECK (array_length(mean, 1) = 90),
  scale REAL[] NOT NULL CHECK (array_length(scale, 1) = 90),
  sample_count INTEGER NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS index_state (
  name TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Ràng buộc phiên bản đặc trưng với bộ tham số chuẩn hoá đã lưu cùng phiên bản.
-- Tra theo bảng trong search_path hiện hành để dùng được cả khi lập chỉ mục trong schema tạm.
DO $migration$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'audio_files'::regclass
      AND conname = 'audio_files_ranking_dimensions_check'
  ) THEN
    ALTER TABLE audio_files DROP CONSTRAINT IF EXISTS audio_files_embedding_check;
    ALTER TABLE audio_files ADD CONSTRAINT audio_files_ranking_dimensions_check CHECK (
      cardinality(embedding) = CASE WHEN feature_version = 'report-86-v4' THEN 86 ELSE 90 END
    );
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'audio_files'::regclass
      AND conname = 'audio_files_feature_version_fkey'
  ) THEN
    ALTER TABLE audio_files ADD CONSTRAINT audio_files_feature_version_fkey
      FOREIGN KEY (feature_version) REFERENCES feature_scaler (feature_version);
  END IF;
END
$migration$;
