-- ============================================================================
-- IDPLLM (SmartDoc AI) - Security, Anti-Privilege-Escalation & Storage Hardening
-- File: sql/003_security_rbac_and_storage_hardening.sql
-- ============================================================================

BEGIN;

-- 1. Củng cố trigger bảo vệ public.user_profiles (giữ nguyên role 'admin' | 'user')
CREATE OR REPLACE FUNCTION private.prevent_profile_privilege_escalation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF current_user IN ('authenticated', 'anon') THEN
        NEW.id = OLD.id;
        NEW.email = OLD.email;
        NEW.role = OLD.role;
        NEW.is_active = OLD.is_active;
        NEW.total_feature_uses = OLD.total_feature_uses;
    END IF;
    RETURN NEW;
END;
$$;

-- 2. Ngăn chặn leo thang quyền trên public.company_roles
CREATE OR REPLACE FUNCTION private.prevent_company_role_escalation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF ((SELECT auth.uid()) IS NOT NULL OR coalesce(nullif(current_setting('request.jwt.claim.role', true), ''), '') IN ('authenticated', 'anon'))
       AND NOT private.is_platform_admin() THEN
        IF TG_OP = 'UPDATE' THEN
            IF NEW.company_id IS DISTINCT FROM OLD.company_id THEN
                RAISE EXCEPTION 'Khong duoc phep thay doi company_id cua vai tro.';
            END IF;
            IF NEW.is_system IS DISTINCT FROM OLD.is_system THEN
                RAISE EXCEPTION 'Khong duoc phep thay doi trang thai vai tro he thong.';
            END IF;
        END IF;

        IF (NEW.is_company_admin = true OR coalesce((NEW.permissions ->> 'manage_company')::boolean, false) = true)
           AND NOT private.is_company_admin(NEW.company_id) THEN
            RAISE EXCEPTION 'Chi Quan tri vien doanh nghiep hoac he thong moi duoc tao/sua vai tro Quan tri DN.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_company_role_escalation ON public.company_roles;
CREATE TRIGGER trg_prevent_company_role_escalation
    BEFORE INSERT OR UPDATE
    ON public.company_roles
    FOR EACH ROW
    EXECUTE FUNCTION private.prevent_company_role_escalation();

-- 3. Ngăn chặn nhân viên tự nâng quyền hoặc hạ quyền Admin cuối cùng trên public.company_members
CREATE OR REPLACE FUNCTION private.prevent_member_privilege_escalation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_new_is_admin boolean := false;
    v_old_is_admin boolean := false;
    v_other_admin_exists boolean := false;
BEGIN
    IF ((SELECT auth.uid()) IS NOT NULL OR coalesce(nullif(current_setting('request.jwt.claim.role', true), ''), '') IN ('authenticated', 'anon'))
       AND NOT private.is_platform_admin() THEN
        IF TG_OP = 'UPDATE' THEN
            IF NEW.company_id IS DISTINCT FROM OLD.company_id OR NEW.user_id IS DISTINCT FROM OLD.user_id THEN
                RAISE EXCEPTION 'Khong duoc phep chuyen doi company_id hoac user_id cua thanh vien.';
            END IF;

            IF OLD.user_id = (SELECT auth.uid())
               AND (NEW.role_id IS DISTINCT FROM OLD.role_id OR NEW.status IS DISTINCT FROM OLD.status)
               AND NOT private.is_company_admin(NEW.company_id) THEN
                RAISE EXCEPTION 'Khong duoc phep tu thay doi vai tro hoac trang thai cua chinh minh.';
            END IF;
        END IF;

        IF TG_OP IN ('INSERT', 'UPDATE') THEN
            SELECT (cr.is_company_admin = true OR coalesce((cr.permissions ->> 'manage_company')::boolean, false) = true)
            INTO v_new_is_admin
            FROM public.company_roles cr
            WHERE cr.id = NEW.role_id;

            IF coalesce(v_new_is_admin, false) AND NOT private.is_company_admin(NEW.company_id) THEN
                RAISE EXCEPTION 'Chi Quan tri vien doanh nghiep moi co quyen gan vai tro Quan tri DN.';
            END IF;
        END IF;

        IF TG_OP IN ('UPDATE', 'DELETE') AND OLD.status = 'active' THEN
            SELECT (cr.is_company_admin = true OR coalesce((cr.permissions ->> 'manage_company')::boolean, false) = true)
            INTO v_old_is_admin
            FROM public.company_roles cr
            WHERE cr.id = OLD.role_id;

            IF coalesce(v_old_is_admin, false) AND (
                TG_OP = 'DELETE'
                OR NEW.status <> 'active'
                OR NOT coalesce(v_new_is_admin, false)
            ) THEN
                SELECT EXISTS (
                    SELECT 1
                    FROM public.company_members cm
                    JOIN public.company_roles cr ON cr.id = cm.role_id
                    WHERE cm.company_id = OLD.company_id
                      AND cm.id <> OLD.id
                      AND cm.status = 'active'
                      AND (cr.is_company_admin = true OR coalesce((cr.permissions ->> 'manage_company')::boolean, false) = true)
                ) INTO v_other_admin_exists;

                IF NOT v_other_admin_exists THEN
                    RAISE EXCEPTION 'Khong the xoa hoac ha quyen Quan tri vien cuoi cung cua doanh nghiep.';
                END IF;
            END IF;
        END IF;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_member_privilege_escalation ON public.company_members;
CREATE TRIGGER trg_prevent_member_privilege_escalation
    BEFORE INSERT OR UPDATE OR DELETE
    ON public.company_members
    FOR EACH ROW
    EXECUTE FUNCTION private.prevent_member_privilege_escalation();

-- 4. Ngăn chặn tự cấp quyền riêng cho chính mình trên public.company_member_permissions
CREATE OR REPLACE FUNCTION private.prevent_member_perm_self_escalation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_target_user_id uuid;
BEGIN
    IF ((SELECT auth.uid()) IS NOT NULL OR coalesce(nullif(current_setting('request.jwt.claim.role', true), ''), '') IN ('authenticated', 'anon'))
       AND NOT private.is_platform_admin() THEN
        IF TG_OP = 'UPDATE' AND (NEW.company_id IS DISTINCT FROM OLD.company_id OR NEW.member_id IS DISTINCT FROM OLD.member_id) THEN
            RAISE EXCEPTION 'Khong duoc phep thay doi company_id hoac member_id.';
        END IF;

        SELECT cm.user_id INTO v_target_user_id
        FROM public.company_members cm
        WHERE cm.id = NEW.member_id;

        IF (v_target_user_id = (SELECT auth.uid()) AND NEW.effect = 'allow')
           AND NOT private.is_company_admin(NEW.company_id) THEN
            RAISE EXCEPTION 'Khong duoc phep tu cap quyen dac biet cho chinh minh.';
        END IF;

        IF NEW.permission_code = 'manage_company' AND NEW.effect = 'allow'
           AND NOT private.is_company_admin(NEW.company_id) THEN
            RAISE EXCEPTION 'Chi Quan tri vien doanh nghiep moi duoc cap quyen manage_company.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_member_perm_self_escalation ON public.company_member_permissions;
CREATE TRIGGER trg_prevent_member_perm_self_escalation
    BEFORE INSERT OR UPDATE
    ON public.company_member_permissions
    FOR EACH ROW
    EXECUTE FUNCTION private.prevent_member_perm_self_escalation();

-- 5. Siết RLS các bảng hiện có theo trạng thái active & phòng chống lạm dụng audit log
DROP POLICY IF EXISTS "Authenticated users can create companies" ON public.companies;
CREATE POLICY "Authenticated users can create companies"
    ON public.companies
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            created_by = (SELECT auth.uid())
            AND EXISTS (
                SELECT 1 FROM public.user_profiles up
                WHERE up.id = (SELECT auth.uid()) AND up.is_active = true
            )
        )
    );

DROP POLICY IF EXISTS "Members insert own company audit logs" ON public.company_audit_logs;
CREATE POLICY "Members insert own company audit logs"
    ON public.company_audit_logs
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            company_id IS NOT NULL
            AND private.is_company_member(company_id)
            AND actor_user_id = (SELECT auth.uid())
            AND EXISTS (
                SELECT 1 FROM public.user_profiles up
                WHERE up.id = (SELECT auth.uid()) AND up.is_active = true
            )
        )
    );

DROP POLICY IF EXISTS "Authorized members update company documents" ON public.company_documents;
CREATE POLICY "Authorized members update company documents"
    ON public.company_documents
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_delete')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR (private.has_company_permission(company_id, 'doc_delete') AND status = 'deleted')
    );

-- 6. Siết bảo mật bucket & storage.objects cho tài liệu doanh nghiệp (riêng tư, chống path traversal & đọc chéo)
UPDATE storage.buckets
SET
    public = false,
    file_size_limit = 52428800,
    allowed_mime_types = ARRAY[
        'application/pdf',
        'image/png',
        'image/jpeg',
        'image/webp',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/msword',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'text/csv',
        'text/plain'
    ]
WHERE id = 'company-documents';

DROP POLICY IF EXISTS "Company members read company storage objects" ON storage.objects;
CREATE POLICY "Company members read company storage objects"
    ON storage.objects
    FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'company-documents'
        AND name NOT LIKE '%..%'
        AND (
            private.is_platform_admin()
            OR EXISTS (
                SELECT 1 FROM public.company_documents d
                WHERE d.storage_path = name
                  AND private.can_view_company_document(d.id)
            )
            OR EXISTS (
                SELECT 1 FROM public.document_versions dv
                WHERE dv.storage_path = name
                  AND private.can_view_company_document(dv.document_id)
            )
        )
    );

DROP POLICY IF EXISTS "Authorized members upload company storage objects" ON storage.objects;
CREATE POLICY "Authorized members upload company storage objects"
    ON storage.objects
    FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'company-documents'
        AND name NOT LIKE '%..%'
        AND (
            private.is_platform_admin()
            OR (
                (split_part(name, '/', 1) ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
                AND (
                    private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_upload')
                    OR private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_pii_redact')
                    OR private.has_company_permission((split_part(name, '/', 1))::uuid, 'manage_documents')
                )
            )
        )
    );

DROP POLICY IF EXISTS "Authorized members delete company storage objects" ON storage.objects;
CREATE POLICY "Authorized members delete company storage objects"
    ON storage.objects
    FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'company-documents'
        AND name NOT LIKE '%..%'
        AND (
            private.is_platform_admin()
            OR (
                (split_part(name, '/', 1) ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
                AND (
                    private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_delete')
                    OR private.has_company_permission((split_part(name, '/', 1))::uuid, 'manage_documents')
                    OR (
                        owner = (SELECT auth.uid())
                        AND private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_upload')
                    )
                )
            )
        )
    );

COMMIT;
