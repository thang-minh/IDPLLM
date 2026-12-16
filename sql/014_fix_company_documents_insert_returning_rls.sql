-- ============================================================================
-- IDPLLM (SmartDoc AI) - Fix RLS for company_documents INSERT ... RETURNING
-- File: sql/014_fix_company_documents_insert_returning_rls.sql
--
-- NGUYÊN NHÂN:
--   PostgREST (Prefer: return=representation) thực thi INSERT ... RETURNING *.
--   Trong PostgreSQL, policy SELECT chạy trong cùng snapshot với INSERT và không thể
--   thấy dòng vừa thêm thông qua SELECT subquery bên trong private.can_view_company_document(id),
--   dẫn đến HTTP 403 / SQLSTATE 42501 khi tải tài liệu mới lên.
--
-- GIẢI PHÁP:
--   - Policy SELECT kiểm tra trực tiếp cột trên dòng hiện tại đối với người tải lên
--     (status <> 'deleted' AND uploaded_by = auth.uid() AND private.is_company_member(company_id))
--     trước khi gọi private.can_view_company_document(id), vẫn giữ nguyên cô lập doanh nghiệp
--     và điều kiện enterprise_enabled = true.
--   - Policy INSERT bổ sung quyền manage_documents đồng bộ với backend và Storage.
-- ============================================================================

BEGIN;

DROP POLICY IF EXISTS "Authorized members upload company documents" ON public.company_documents;
CREATE POLICY "Authorized members upload company documents"
ON public.company_documents
FOR INSERT
TO authenticated
WITH CHECK (
    private.is_platform_admin()
    OR (
        (
            private.has_company_permission(company_id, 'doc_upload')
            OR private.has_company_permission(company_id, 'manage_documents')
        )
        AND uploaded_by = (SELECT auth.uid())
    )
);

DROP POLICY IF EXISTS "Authorized members view company documents" ON public.company_documents;
CREATE POLICY "Authorized members view company documents"
ON public.company_documents
FOR SELECT
TO authenticated
USING (
    private.is_platform_admin()
    OR (
        status <> 'deleted'
        AND uploaded_by = (SELECT auth.uid())
        AND private.is_company_member(company_id)
    )
    OR private.can_view_company_document(id)
);

COMMIT;
