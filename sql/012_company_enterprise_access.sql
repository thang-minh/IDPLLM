-- ============================================================================
-- IDPLLM (SmartDoc AI) - Enterprise Access Control (Free Personal vs Enterprise VIP)
-- File: sql/012_company_enterprise_access.sql
--
-- MỤC TIÊU:
--   1. Bổ sung 3 cột phân quyền Enterprise cho public.companies:
--        - enterprise_enabled boolean NOT NULL DEFAULT false
--        - enterprise_enabled_at timestamptz NULL
--        - enterprise_enabled_by uuid NULL REFERENCES public.user_profiles(id) ON DELETE SET NULL
--      Tất cả doanh nghiệp hiện hữu (kể cả status = 'active') giữ nguyên enterprise_enabled = false.
--   2. Trigger bảo vệ các trường nhạy cảm của public.companies: chỉ Platform Admin hoặc service_role
--      được thay đổi enterprise_enabled, enterprise_enabled_at, enterprise_enabled_by, status, max_members, created_by.
--   3. Cập nhật toàn bộ hàm & policy RLS Enterprise (công ty, phòng ban, thành viên, vai trò,
--      tài liệu, phiên bản, OCR/AI/PII/Redaction, nhóm, audit log, Storage) bắt buộc:
--        c.status = 'active' AND c.enterprise_enabled = true
--      Cùng trạng thái thành viên active, tài khoản active, RBAC và ACL tài liệu.
-- ============================================================================

BEGIN;

-- 1. Bổ sung 3 cột Enterprise trên public.companies (không mất dữ liệu cũ, mặc định false)
ALTER TABLE public.companies
    ADD COLUMN IF NOT EXISTS enterprise_enabled boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS enterprise_enabled_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS enterprise_enabled_by uuid NULL REFERENCES public.user_profiles(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_companies_enterprise_enabled_by
    ON public.companies (enterprise_enabled_by);

CREATE INDEX IF NOT EXISTS idx_companies_status_enterprise_enabled
    ON public.companies (status, enterprise_enabled);

-- 2. Trigger ngăn leo thang trạng thái / tự bật Enterprise trên public.companies
CREATE OR REPLACE FUNCTION private.guard_company_sensitive_fields()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_role_setting text := COALESCE(current_setting('role', true), '');
    v_auth_role text := COALESCE(auth.role(), '');
    v_auth_uid uuid := auth.uid();
BEGIN
    IF v_auth_role = 'service_role'
       OR (v_auth_uid IS NULL AND v_role_setting NOT IN ('authenticated', 'anon'))
       OR private.is_platform_admin() THEN
        RETURN NEW;
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.enterprise_enabled = true
           OR NEW.enterprise_enabled_at IS NOT NULL
           OR NEW.enterprise_enabled_by IS NOT NULL
           OR COALESCE(NEW.status, 'pending') <> 'pending' THEN
            RAISE EXCEPTION 'Chi Platform Admin hoac he thong moi co quyen kich hoat doanh nghiep hoac Enterprise.'
                USING ERRCODE = '42501';
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF NEW.enterprise_enabled IS DISTINCT FROM OLD.enterprise_enabled
           OR NEW.enterprise_enabled_at IS DISTINCT FROM OLD.enterprise_enabled_at
           OR NEW.enterprise_enabled_by IS DISTINCT FROM OLD.enterprise_enabled_by
           OR NEW.status IS DISTINCT FROM OLD.status
           OR NEW.max_members IS DISTINCT FROM OLD.max_members
           OR NEW.created_by IS DISTINCT FROM OLD.created_by THEN
            RAISE EXCEPTION 'Chi Platform Admin hoac he thong moi co quyen thay doi trang thai, gioi han thanh vien hoac quyen Enterprise.'
                USING ERRCODE = '42501';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_guard_company_sensitive_fields ON public.companies;
CREATE TRIGGER trg_guard_company_sensitive_fields
    BEFORE INSERT OR UPDATE
    ON public.companies
    FOR EACH ROW
    EXECUTE FUNCTION private.guard_company_sensitive_fields();

-- 3. Helper kiểm tra doanh nghiệp đủ điều kiện Enterprise (status='active' AND enterprise_enabled=true)
CREATE OR REPLACE FUNCTION private.is_company_enterprise_enabled(p_company_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.companies c
        WHERE c.id = p_company_id
          AND c.status = 'active'
          AND c.enterprise_enabled = true
    );
$$;

REVOKE ALL ON FUNCTION private.is_company_enterprise_enabled(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION private.is_company_enterprise_enabled(uuid) TO authenticated;

-- 4. Cập nhật toàn bộ hàm kiểm tra quyền & thành viên Enterprise trong private.*

CREATE OR REPLACE FUNCTION private.is_company_member(p_company_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.company_members cm
        JOIN public.companies c ON c.id = cm.company_id
        JOIN public.user_profiles up ON up.id = cm.user_id
        WHERE cm.company_id = p_company_id
          AND cm.user_id = (SELECT auth.uid())
          AND cm.status = 'active'
          AND c.status = 'active'
          AND c.enterprise_enabled = true
          AND up.is_active = true
    );
$$;

CREATE OR REPLACE FUNCTION private.is_company_admin(p_company_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.company_members cm
        JOIN public.company_roles cr ON cr.id = cm.role_id
        JOIN public.companies c ON c.id = cm.company_id
        JOIN public.user_profiles up ON up.id = cm.user_id
        WHERE cm.company_id = p_company_id
          AND cm.user_id = (SELECT auth.uid())
          AND cm.status = 'active'
          AND c.status = 'active'
          AND c.enterprise_enabled = true
          AND up.is_active = true
          AND (
              cr.is_company_admin = true
              OR coalesce((cr.permissions ->> 'manage_company')::boolean, false) = true
          )
    );
$$;

CREATE OR REPLACE FUNCTION private.has_company_permission(p_company_id uuid, p_perm text)
RETURNS boolean
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_uid uuid := (SELECT auth.uid());
    v_member_id uuid;
    v_role_id uuid;
    v_is_admin boolean := false;
    v_perms jsonb := '{}'::jsonb;
    v_override_effect text;
    v_parent_perm text;
BEGIN
    IF v_uid IS NULL OR p_company_id IS NULL OR p_perm IS NULL THEN
        RETURN false;
    END IF;

    SELECT cm.id, cm.role_id, cr.is_company_admin, coalesce(cr.permissions, '{}'::jsonb)
    INTO v_member_id, v_role_id, v_is_admin, v_perms
    FROM public.company_members cm
    JOIN public.company_roles cr ON cr.id = cm.role_id
    JOIN public.companies c ON c.id = cm.company_id
    JOIN public.user_profiles up ON up.id = cm.user_id
    WHERE cm.company_id = p_company_id
      AND cm.user_id = v_uid
      AND cm.status = 'active'
      AND c.status = 'active'
      AND c.enterprise_enabled = true
      AND up.is_active = true
    LIMIT 1;

    IF v_member_id IS NULL THEN
        RETURN false;
    END IF;

    SELECT cmp.effect
    INTO v_override_effect
    FROM public.company_member_permissions cmp
    WHERE cmp.member_id = v_member_id
      AND cmp.permission_code = p_perm
      AND (cmp.expires_at IS NULL OR cmp.expires_at > now())
    LIMIT 1;

    IF v_override_effect = 'deny' THEN
        RETURN false;
    END IF;

    IF v_override_effect = 'allow' THEN
        RETURN true;
    END IF;

    IF v_is_admin OR coalesce((v_perms ->> 'manage_company')::boolean, false) THEN
        RETURN true;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.company_role_permissions crp
        WHERE crp.role_id = v_role_id
          AND crp.permission_code = p_perm
          AND crp.is_allowed = true
    ) THEN
        RETURN true;
    END IF;

    IF v_perms ? p_perm THEN
        RETURN coalesce((v_perms ->> p_perm)::boolean, false);
    END IF;

    v_parent_perm := CASE p_perm
        WHEN 'company_view' THEN 'manage_company'
        WHEN 'company_edit' THEN 'manage_company'
        WHEN 'member_invite' THEN 'manage_members'
        WHEN 'member_suspend' THEN 'manage_members'
        WHEN 'role_view' THEN 'manage_roles'
        WHEN 'role_create' THEN 'manage_roles'
        WHEN 'role_edit' THEN 'manage_roles'
        WHEN 'role_delete' THEN 'manage_roles'
        WHEN 'role_assign' THEN 'manage_members'
        WHEN 'doc_edit' THEN 'manage_documents'
        WHEN 'doc_share' THEN 'manage_documents'
        WHEN 'doc_version_manage' THEN 'manage_documents'
        WHEN 'doc_image_classify' THEN 'doc_classify'
        WHEN 'doc_form_extract' THEN 'doc_ocr_extract'
        WHEN 'view_processing_history' THEN 'view_company_logs'
        WHEN 'view_company_reports' THEN 'view_company_logs'
        ELSE NULL
    END;

    IF v_parent_perm IS NOT NULL AND coalesce((v_perms ->> v_parent_perm)::boolean, false) THEN
        RETURN true;
    END IF;

    RETURN false;
END;
$$;

CREATE OR REPLACE FUNCTION private.can_view_company_document(p_doc_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.company_documents d
        JOIN public.company_members cm ON cm.company_id = d.company_id AND cm.user_id = (SELECT auth.uid())
        JOIN public.company_roles cr ON cr.id = cm.role_id
        JOIN public.companies c ON c.id = d.company_id
        JOIN public.user_profiles up ON up.id = cm.user_id
        WHERE d.id = p_doc_id
          AND d.status <> 'deleted'
          AND cm.status = 'active'
          AND c.status = 'active'
          AND c.enterprise_enabled = true
          AND up.is_active = true
          AND (
              cr.is_company_admin = true
              OR private.has_company_permission(d.company_id, 'manage_documents')
              OR d.uploaded_by = (SELECT auth.uid())
              OR d.visibility = 'company'
              OR (d.visibility = 'department' AND d.department_id IS NOT NULL AND d.department_id = cm.department_id)
              OR EXISTS (
                  SELECT 1
                  FROM public.company_document_permissions dp
                  WHERE dp.document_id = d.id
                    AND dp.can_view = true
                    AND (
                        (dp.target_type = 'user' AND dp.target_id = (SELECT auth.uid()))
                        OR (dp.target_type = 'role' AND dp.target_id = cm.role_id)
                        OR (dp.target_type = 'department' AND cm.department_id IS NOT NULL AND dp.target_id = cm.department_id)
                        OR (
                            dp.target_type = 'group'
                            AND EXISTS (
                                SELECT 1 FROM public.company_group_members gm
                                WHERE gm.group_id = dp.target_id AND gm.user_id = (SELECT auth.uid())
                            )
                        )
                    )
              )
          )
    );
$$;

CREATE OR REPLACE FUNCTION private.has_document_acl_flag(p_doc_id uuid, p_flag text)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.company_documents d
        JOIN public.companies c ON c.id = d.company_id
        JOIN public.company_members cm ON cm.company_id = d.company_id AND cm.user_id = (SELECT auth.uid())
        JOIN public.user_profiles up ON up.id = cm.user_id
        JOIN public.company_document_permissions dp ON dp.document_id = d.id
        WHERE d.id = p_doc_id
          AND d.status <> 'deleted'
          AND c.status = 'active'
          AND c.enterprise_enabled = true
          AND cm.status = 'active'
          AND up.is_active = true
          AND (
              (dp.target_type = 'user' AND dp.target_id = (SELECT auth.uid()))
              OR (dp.target_type = 'role' AND dp.target_id = cm.role_id)
              OR (dp.target_type = 'department' AND cm.department_id IS NOT NULL AND dp.target_id = cm.department_id)
              OR (
                  dp.target_type = 'group'
                  AND EXISTS (
                      SELECT 1 FROM public.company_group_members gm
                      WHERE gm.group_id = dp.target_id AND gm.user_id = (SELECT auth.uid())
                  )
              )
          )
          AND CASE p_flag
              WHEN 'view' THEN dp.can_view
              WHEN 'process' THEN dp.can_process
              WHEN 'download' THEN dp.can_download
              WHEN 'edit' THEN dp.can_edit
              WHEN 'upload_version' THEN dp.can_upload_version
              WHEN 'share' THEN dp.can_share
              WHEN 'delete' THEN dp.can_delete
              ELSE false
          END = true
    );
$$;

CREATE OR REPLACE FUNCTION private.can_process_company_document(p_doc_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.company_documents d
        WHERE d.id = p_doc_id
          AND d.status = 'active'
          AND private.is_company_enterprise_enabled(d.company_id)
          AND private.can_view_company_document(d.id)
          AND (
              private.has_company_permission(d.company_id, 'manage_documents')
              OR private.has_company_permission(d.company_id, 'doc_ocr_extract')
              OR private.has_company_permission(d.company_id, 'doc_classify')
              OR private.has_company_permission(d.company_id, 'doc_image_classify')
              OR private.has_company_permission(d.company_id, 'doc_form_extract')
              OR private.has_company_permission(d.company_id, 'doc_pii_detect')
              OR private.has_company_permission(d.company_id, 'doc_pii_redact')
              OR private.has_company_permission(d.company_id, 'doc_qna_graph')
              OR private.has_company_permission(d.company_id, 'doc_translate_sentiment')
              OR private.has_company_permission(d.company_id, 'doc_pdf_tools')
              OR private.has_document_acl_flag(d.id, 'process')
          )
    );
$$;

-- Chỉ chia sẻ thông tin user_profiles giữa các thành viên thuộc cùng doanh nghiệp ĐÃ BẬT Enterprise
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
        JOIN public.companies c
          ON c.id = m_me.company_id
        WHERE m_me.user_id = (SELECT auth.uid())
          AND m_me.status = 'active'
          AND m_other.user_id = p_target_user_id
          AND c.status = 'active'
          AND c.enterprise_enabled = true
    );
$$;

-- 5. Điều chỉnh policy SELECT tối thiểu để Workspace Switcher đọc được trạng thái công ty & vai trò của chính user
--    (vẫn chặn hoàn toàn việc đọc danh sách nhân viên/phòng ban/vai trò khác hoặc tài liệu khi enterprise_enabled = false)
DROP POLICY IF EXISTS "Members or platform admin can view companies" ON public.companies;
CREATE POLICY "Members or platform admin can view companies"
    ON public.companies
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR created_by = (SELECT auth.uid())
        OR EXISTS (
            SELECT 1 FROM public.company_members cm
            WHERE cm.company_id = companies.id
              AND cm.user_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS "Company members view roles" ON public.company_roles;
CREATE POLICY "Company members view roles"
    ON public.company_roles
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.is_company_member(company_id)
        OR EXISTS (
            SELECT 1 FROM public.company_members cm
            WHERE cm.role_id = company_roles.id
              AND cm.user_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS "Company members view departments" ON public.departments;
CREATE POLICY "Company members view departments"
    ON public.departments
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.is_company_member(company_id)
        OR EXISTS (
            SELECT 1 FROM public.company_members cm
            WHERE cm.department_id = departments.id
              AND cm.user_id = (SELECT auth.uid())
        )
    );

COMMIT;
