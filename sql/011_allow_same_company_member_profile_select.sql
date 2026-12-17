-- ============================================================================
-- IDPLLM (SmartDoc AI) - Cho phép thành viên cùng doanh nghiệp xem tên/email đồng nghiệp
-- Vẫn chặn hoàn toàn việc xem user_profiles giữa hai doanh nghiệp khác nhau.
-- ============================================================================

CREATE OR REPLACE FUNCTION private.shares_company_with(p_target_user_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.company_members m_me
        JOIN public.company_members m_other
          ON m_other.company_id = m_me.company_id
        WHERE m_me.user_id = (SELECT auth.uid())
          AND m_me.status = 'active'
          AND m_other.user_id = p_target_user_id
    );
$$;

REVOKE ALL ON FUNCTION private.shares_company_with(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION private.shares_company_with(uuid) TO authenticated;

DROP POLICY IF EXISTS "Users can view own profile" ON public.user_profiles;

CREATE POLICY "Users can view own profile"
    ON public.user_profiles
    FOR SELECT
    TO authenticated
    USING (
        (SELECT auth.uid()) = id
        OR private.is_platform_admin()
        OR private.shares_company_with(id)
    );
