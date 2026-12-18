-- Đọc số liệu YC3 trong cùng một ảnh chụp PostgreSQL, kể cả khi kho đang được lập lại.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

SELECT count(*) AS files,
       count(DISTINCT instrument) AS instruments,
       count(*) FILTER (WHERE cardinality(features_raw) = 90
                         AND cardinality(feature_valid) = 90
                         AND cardinality(embedding) = 86
                         AND feature_version = 'report-86-v4') AS complete_v4
FROM public.audio_files;

SELECT feature_version, sample_count,
       cardinality(mean) AS mean_dims,
       cardinality(scale) AS scale_dims
FROM public.feature_scaler
WHERE feature_version = 'report-86-v4';

-- Mảng PostgreSQL đánh số từ 1. Chiều 79 là Spectral Rolloff trung bình (Hz).
SELECT file_id, instrument,
       cardinality(features_raw) AS raw_dims,
       cardinality(feature_valid) AS valid_dims,
       cardinality(embedding) AS embedding_dims,
       round(features_raw[79]::numeric, 2) AS rolloff_mean_hz
FROM public.audio_files
WHERE file_id IN ('DB_062', 'GT_074', 'VA_038', 'VN_001')
ORDER BY file_id;

-- Hiển thị khoá ngoại mà PostgreSQL thật sự đang thực thi.
SELECT conname, pg_get_constraintdef(oid) AS definition, convalidated,
       conrelid::regclass AS source_table, confrelid::regclass AS target_table
FROM pg_constraint
WHERE conrelid = 'public.audio_files'::regclass
  AND confrelid = 'public.feature_scaler'::regclass
  AND contype = 'f';

SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('audio_files', 'feature_scaler', 'index_state')
ORDER BY tablename, indexname;

-- VN_001 có đúng 90 cột giá trị đo đã lưu. Tên cột theo thứ tự trong app/features.py.
SELECT features_raw[1] AS mfcc_0_mean, features_raw[2] AS mfcc_1_mean,
       features_raw[3] AS mfcc_2_mean, features_raw[4] AS mfcc_3_mean,
       features_raw[5] AS mfcc_4_mean, features_raw[6] AS mfcc_5_mean,
       features_raw[7] AS mfcc_6_mean, features_raw[8] AS mfcc_7_mean,
       features_raw[9] AS mfcc_8_mean, features_raw[10] AS mfcc_9_mean,
       features_raw[11] AS mfcc_10_mean, features_raw[12] AS mfcc_11_mean,
       features_raw[13] AS mfcc_12_mean, features_raw[14] AS mfcc_0_std,
       features_raw[15] AS mfcc_1_std, features_raw[16] AS mfcc_2_std,
       features_raw[17] AS mfcc_3_std, features_raw[18] AS mfcc_4_std,
       features_raw[19] AS mfcc_5_std, features_raw[20] AS mfcc_6_std,
       features_raw[21] AS mfcc_7_std, features_raw[22] AS mfcc_8_std,
       features_raw[23] AS mfcc_9_std, features_raw[24] AS mfcc_10_std,
       features_raw[25] AS mfcc_11_std, features_raw[26] AS mfcc_12_std,
       features_raw[27] AS delta_mfcc_0_mean, features_raw[28] AS delta_mfcc_1_mean,
       features_raw[29] AS delta_mfcc_2_mean, features_raw[30] AS delta_mfcc_3_mean,
       features_raw[31] AS delta_mfcc_4_mean, features_raw[32] AS delta_mfcc_5_mean,
       features_raw[33] AS delta_mfcc_6_mean, features_raw[34] AS delta_mfcc_7_mean,
       features_raw[35] AS delta_mfcc_8_mean, features_raw[36] AS delta_mfcc_9_mean,
       features_raw[37] AS delta_mfcc_10_mean, features_raw[38] AS delta_mfcc_11_mean,
       features_raw[39] AS delta_mfcc_12_mean, features_raw[40] AS delta_mfcc_0_std,
       features_raw[41] AS delta_mfcc_1_std, features_raw[42] AS delta_mfcc_2_std,
       features_raw[43] AS delta_mfcc_3_std, features_raw[44] AS delta_mfcc_4_std,
       features_raw[45] AS delta_mfcc_5_std, features_raw[46] AS delta_mfcc_6_std,
       features_raw[47] AS delta_mfcc_7_std, features_raw[48] AS delta_mfcc_8_std,
       features_raw[49] AS delta_mfcc_9_std, features_raw[50] AS delta_mfcc_10_std,
       features_raw[51] AS delta_mfcc_11_std, features_raw[52] AS delta_mfcc_12_std,
       features_raw[53] AS chroma_c_mean, features_raw[54] AS chroma_c_sharp_mean,
       features_raw[55] AS chroma_d_mean, features_raw[56] AS chroma_d_sharp_mean,
       features_raw[57] AS chroma_e_mean, features_raw[58] AS chroma_f_mean,
       features_raw[59] AS chroma_f_sharp_mean, features_raw[60] AS chroma_g_mean,
       features_raw[61] AS chroma_g_sharp_mean, features_raw[62] AS chroma_a_mean,
       features_raw[63] AS chroma_a_sharp_mean, features_raw[64] AS chroma_b_mean,
       features_raw[65] AS chroma_c_std, features_raw[66] AS chroma_c_sharp_std,
       features_raw[67] AS chroma_d_std, features_raw[68] AS chroma_d_sharp_std,
       features_raw[69] AS chroma_e_std, features_raw[70] AS chroma_f_std,
       features_raw[71] AS chroma_f_sharp_std, features_raw[72] AS chroma_g_std,
       features_raw[73] AS chroma_g_sharp_std, features_raw[74] AS chroma_a_std,
       features_raw[75] AS chroma_a_sharp_std, features_raw[76] AS chroma_b_std,
       features_raw[77] AS centroid_mean_hz, features_raw[78] AS centroid_std_hz,
       features_raw[79] AS rolloff_mean_hz, features_raw[80] AS rolloff_std_hz,
       features_raw[81] AS flux_mean, features_raw[82] AS flux_std,
       features_raw[83] AS zcr_mean, features_raw[84] AS zcr_std,
       features_raw[85] AS flatness_mean, features_raw[86] AS flatness_std,
       features_raw[87] AS attack_time_s, features_raw[88] AS attack_slope,
       features_raw[89] AS tail_ratio, features_raw[90] AS onset_count
FROM public.audio_files
WHERE file_id = 'VN_001';

COMMIT;
