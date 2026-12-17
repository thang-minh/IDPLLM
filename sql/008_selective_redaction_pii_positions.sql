-- ============================================================================
-- IDPLLM (SmartDoc AI) - Nhiệm vụ 8: Bổ sung loại PII & Vị trí Che PDF có lựa chọn
-- Tương thích ngược 100%, không xóa dữ liệu cũ
-- ============================================================================

-- 1. Mở rộng CHECK constraint cho document_pii_detections.pii_type (bổ sung full_name, address)
ALTER TABLE public.document_pii_detections
    DROP CONSTRAINT IF EXISTS document_pii_detections_pii_type_check;

ALTER TABLE public.document_pii_detections
    ADD CONSTRAINT document_pii_detections_pii_type_check
    CHECK (pii_type = ANY (ARRAY[
        'email'::text,
        'phone'::text,
        'id_card'::text,
        'tax_code'::text,
        'bank_account'::text,
        'date_of_birth'::text,
        'full_name'::text,
        'address'::text,
        'other'::text
    ]));

-- 2. Mở rộng document_redaction_logs: lưu các vị trí (tọa độ, trang, loại) đã chọn che
ALTER TABLE public.document_redaction_logs
    ADD COLUMN IF NOT EXISTS selected_positions jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS verification_report jsonb NOT NULL DEFAULT '{}'::jsonb;
