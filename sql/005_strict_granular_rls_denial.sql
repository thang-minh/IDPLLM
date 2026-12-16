-- ============================================================================
-- IDPLLM (SmartDoc AI) - Strict Granular RLS Enforcement (Respect Explicit False/Deny)
-- File: sql/005_strict_granular_rls_denial.sql
-- ============================================================================

BEGIN;

DROP POLICY IF EXISTS "Company admin or platform admin can update companies" ON public.companies;
CREATE POLICY "Company admin or platform admin can update companies"
    ON public.companies
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(id, 'company_edit')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(id, 'company_edit')
    );

DROP POLICY IF EXISTS "Authorized managers create company roles" ON public.company_roles;
CREATE POLICY "Authorized managers create company roles"
    ON public.company_roles
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_create')
    );

DROP POLICY IF EXISTS "Authorized managers update company roles" ON public.company_roles;
CREATE POLICY "Authorized managers update company roles"
    ON public.company_roles
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_edit')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_edit')
    );

DROP POLICY IF EXISTS "Authorized managers delete company roles" ON public.company_roles;
CREATE POLICY "Authorized managers delete company roles"
    ON public.company_roles
    FOR DELETE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_delete')
    );

DROP POLICY IF EXISTS "Company admin manages invitations" ON public.company_invitations;
CREATE POLICY "Company admin manages invitations"
    ON public.company_invitations
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'member_invite')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'member_invite')
    );

DROP POLICY IF EXISTS "Company doc managers edit doc permissions" ON public.company_document_permissions;
CREATE POLICY "Company doc managers edit doc permissions"
    ON public.company_document_permissions
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'doc_share')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'doc_share')
    );

COMMIT;
