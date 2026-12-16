-- ============================================================================
-- IDPLLM (SmartDoc AI) - Nhiệm vụ 7: Tích hợp Pipeline AI, Trạng thái & Cô lập RAG
-- Tương thích ngược 100%, không xóa dữ liệu cũ, mở rộng ràng buộc trạng thái & chống trùng lặp
-- ============================================================================

-- 1. Mở rộng CHECK constraint cho trạng thái AI trên company_documents
ALTER TABLE public.company_documents
    DROP CONSTRAINT IF EXISTS company_documents_ai_processing_status_check;

ALTER TABLE public.company_documents
    ADD CONSTRAINT company_documents_ai_processing_status_check
    CHECK (ai_processing_status = ANY (ARRAY['pending'::text, 'processing'::text, 'completed'::text, 'failed'::text, 'cancelled'::text]));

-- 2. Mở rộng document_processing_jobs: hỗ trợ 5 trạng thái (kể cả cancelled), job_type 'qna', dedup & retry
ALTER TABLE public.document_processing_jobs
    ADD COLUMN IF NOT EXISTS dedup_key text,
    ADD COLUMN IF NOT EXISTS progress_percent integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS current_step text,
    ADD COLUMN IF NOT EXISTS cancelled_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cancelled_at timestamptz,
    ADD COLUMN IF NOT EXISTS retried_from_job_id uuid REFERENCES public.document_processing_jobs(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS result_summary jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.document_processing_jobs
    DROP CONSTRAINT IF EXISTS document_processing_jobs_status_check;

ALTER TABLE public.document_processing_jobs
    ADD CONSTRAINT document_processing_jobs_status_check
    CHECK (status = ANY (ARRAY['pending'::text, 'processing'::text, 'completed'::text, 'failed'::text, 'cancelled'::text]));

ALTER TABLE public.document_processing_jobs
    DROP CONSTRAINT IF EXISTS document_processing_jobs_job_type_check;

ALTER TABLE public.document_processing_jobs
    ADD CONSTRAINT document_processing_jobs_job_type_check
    CHECK (job_type = ANY (ARRAY[
        'ocr'::text, 'classify'::text, 'extract_form'::text,
        'pii_scan'::text, 'redact'::text, 'qna_index'::text, 'qna'::text,
        'knowledge_graph'::text, 'summary'::text, 'translate'::text,
        'sentiment'::text, 'full_pipeline'::text
    ]));

ALTER TABLE public.document_processing_jobs
    DROP CONSTRAINT IF EXISTS document_processing_jobs_progress_percent_check;

ALTER TABLE public.document_processing_jobs
    ADD CONSTRAINT document_processing_jobs_progress_percent_check
    CHECK (progress_percent >= 0 AND progress_percent <= 100);

-- Chỉ mục duy nhất cục bộ: chống gửi trùng lặp cùng 1 tác vụ đang pending/processing trên DB
CREATE UNIQUE INDEX IF NOT EXISTS idx_document_processing_jobs_active_dedup
    ON public.document_processing_jobs(company_id, dedup_key)
    WHERE status IN ('pending', 'processing') AND dedup_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_document_processing_jobs_company_status
    ON public.document_processing_jobs(company_id, status, created_at DESC);

-- 3. Bổ sung chính sách RLS cho OCR & Classification để hỗ trợ doc_image_classify và ACL can_process
DROP POLICY IF EXISTS "Authorized members insert classification results" ON public.document_classification_results;
CREATE POLICY "Authorized members insert classification results"
    ON public.document_classification_results
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND (
                private.has_company_permission(company_id, 'doc_classify')
                OR private.has_company_permission(company_id, 'doc_image_classify')
                OR private.has_document_acl_flag(document_id, 'process')
            )
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );

DROP POLICY IF EXISTS "Authorized members insert ocr results" ON public.document_ocr_results;
CREATE POLICY "Authorized members insert ocr results"
    ON public.document_ocr_results
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND (
                private.has_company_permission(company_id, 'doc_ocr_extract')
                OR private.has_document_acl_flag(document_id, 'process')
            )
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );
