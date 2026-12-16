-- ============================================================================
-- IDPLLM (SmartDoc AI) - Sửa lỗi RLS 42501 khi user đăng ký doanh nghiệp mới
-- PostgreSQL đánh giá policy SELECT cho câu lệnh INSERT ... RETURNING * từ PostgREST
-- trong khi seed_default_roles_and_department chưa kịp thêm creator vào company_members.
-- ============================================================================

DROP POLICY IF EXISTS "Members or platform admin can view companies" ON public.companies;

CREATE POLICY "Members or platform admin can view companies"
    ON public.companies
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.is_company_member(id)
        OR created_by = (SELECT auth.uid())
    );
