-- ============================================================================
-- IDPLLM (SmartDoc AI) - Company Document ACL (7 perms), Groups & Versioning RLS
-- File: sql/006_company_documents_acl_and_groups.sql
-- ============================================================================

BEGIN;

-- 1. Nhóm nhân viên trong doanh nghiệp (phục vụ chia sẻ & phân quyền tài liệu theo nhóm)
CREATE TABLE IF NOT EXISTS public.company_groups (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    name text NOT NULL,
    description text,
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_company_groups_company_name UNIQUE (company_id, name)
);

CREATE INDEX IF NOT EXISTS idx_company_groups_company
    ON public.company_groups (company_id);
CREATE INDEX IF NOT EXISTS idx_company_groups_created_by
    ON public.company_groups (created_by);

DROP TRIGGER IF EXISTS trg_company_groups_updated_at ON public.company_groups;
CREATE TRIGGER trg_company_groups_updated_at
    BEFORE UPDATE ON public.company_groups
    FOR EACH ROW
    EXECUTE FUNCTION private.set_updated_at();

CREATE TABLE IF NOT EXISTS public.company_group_members (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    group_id uuid NOT NULL REFERENCES public.company_groups(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES public.user_profiles(id) ON DELETE CASCADE,
    added_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_company_group_members UNIQUE (group_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_company_group_members_company
    ON public.company_group_members (company_id);
CREATE INDEX IF NOT EXISTS idx_company_group_members_group
    ON public.company_group_members (group_id);
CREATE INDEX IF NOT EXISTS idx_company_group_members_user
    ON public.company_group_members (user_id);
CREATE INDEX IF NOT EXISTS idx_company_group_members_added_by
    ON public.company_group_members (added_by);

-- Đảm bảo user thêm vào nhóm là thành viên của cùng công ty & group thuộc công ty đó
CREATE OR REPLACE FUNCTION private.validate_company_group_member()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_grp_company uuid;
BEGIN
    SELECT company_id INTO v_grp_company FROM public.company_groups WHERE id = NEW.group_id;
    IF v_grp_company IS NULL OR v_grp_company <> NEW.company_id THEN
        RAISE EXCEPTION 'group_id (%) khong thuoc company_id (%)', NEW.group_id, NEW.company_id;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.company_members cm
        WHERE cm.company_id = NEW.company_id AND cm.user_id = NEW.user_id AND cm.status = 'active'
    ) THEN
        RAISE EXCEPTION 'user_id (%) khong phai thanh vien active cua doanh nghiep (%)', NEW.user_id, NEW.company_id;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_company_group_member ON public.company_group_members;
CREATE TRIGGER trg_validate_company_group_member
    BEFORE INSERT OR UPDATE ON public.company_group_members
    FOR EACH ROW
    EXECUTE FUNCTION private.validate_company_group_member();

-- 2. Mở rộng company_document_permissions cho đủ 7 quyền & hỗ trợ đối tượng 'group'
ALTER TABLE public.company_document_permissions
    ADD COLUMN IF NOT EXISTS can_edit boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS can_upload_version boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS can_share boolean NOT NULL DEFAULT false;

ALTER TABLE public.company_document_permissions
    DROP CONSTRAINT IF EXISTS company_document_permissions_target_type_check;

ALTER TABLE public.company_document_permissions
    ADD CONSTRAINT company_document_permissions_target_type_check
    CHECK (target_type IN ('role', 'user', 'department', 'group'));

ALTER TABLE public.company_documents
    DROP CONSTRAINT IF EXISTS company_documents_visibility_check;

ALTER TABLE public.company_documents
    ADD CONSTRAINT company_documents_visibility_check
    CHECK (visibility IN ('company', 'department', 'group', 'restricted'));

-- 3. Nâng cấp các hàm RLS kiểm tra quyền cấp tài liệu (bao gồm group & 7 cờ quyền)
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
        JOIN public.company_members cm ON cm.company_id = d.company_id AND cm.user_id = (SELECT auth.uid())
        JOIN public.company_document_permissions dp ON dp.document_id = d.id
        WHERE d.id = p_doc_id
          AND d.status <> 'deleted'
          AND cm.status = 'active'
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

-- 4. Bật RLS cho company_groups & company_group_members
ALTER TABLE public.company_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.company_group_members ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Company members view groups" ON public.company_groups;
CREATE POLICY "Company members view groups"
    ON public.company_groups FOR SELECT TO authenticated
    USING (private.is_platform_admin() OR private.is_company_member(company_id));

DROP POLICY IF EXISTS "Managers manage company groups" ON public.company_groups;
CREATE POLICY "Managers manage company groups"
    ON public.company_groups FOR ALL TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_share')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_share')
    );

DROP POLICY IF EXISTS "Company members view group members" ON public.company_group_members;
CREATE POLICY "Company members view group members"
    ON public.company_group_members FOR SELECT TO authenticated
    USING (private.is_platform_admin() OR private.is_company_member(company_id));

DROP POLICY IF EXISTS "Managers manage company group members" ON public.company_group_members;
CREATE POLICY "Managers manage company group members"
    ON public.company_group_members FOR ALL TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_share')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_share')
    );

-- 5. Cập nhật RLS trên company_documents, document_categories, document_versions, company_document_permissions & storage.objects
DROP POLICY IF EXISTS "Document managers manage categories" ON public.document_categories;
CREATE POLICY "Document managers manage categories"
    ON public.document_categories FOR ALL TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_edit')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_edit')
    );

DROP POLICY IF EXISTS "Authorized members update company documents" ON public.company_documents;
CREATE POLICY "Authorized members update company documents"
    ON public.company_documents FOR UPDATE TO authenticated
    USING (
        private.is_platform_admin()
        OR (
            private.can_view_company_document(id)
            AND (
                private.has_company_permission(company_id, 'manage_documents')
                OR private.has_company_permission(company_id, 'doc_edit')
                OR private.has_company_permission(company_id, 'doc_share')
                OR private.has_company_permission(company_id, 'doc_version_manage')
                OR private.has_company_permission(company_id, 'doc_delete')
                OR private.has_document_acl_flag(id, 'edit')
                OR private.has_document_acl_flag(id, 'upload_version')
                OR private.has_document_acl_flag(id, 'share')
                OR private.has_document_acl_flag(id, 'delete')
            )
        )
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_edit')
        OR private.has_company_permission(company_id, 'doc_share')
        OR private.has_company_permission(company_id, 'doc_version_manage')
        OR private.has_document_acl_flag(id, 'edit')
        OR private.has_document_acl_flag(id, 'upload_version')
        OR private.has_document_acl_flag(id, 'share')
        OR ((private.has_company_permission(company_id, 'doc_delete') OR private.has_document_acl_flag(id, 'delete')) AND status = 'deleted')
    );

DROP POLICY IF EXISTS "Authorized members create document versions" ON public.document_versions;
CREATE POLICY "Authorized members create document versions"
    ON public.document_versions FOR INSERT TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_view_company_document(document_id)
            AND (
                private.has_company_permission(company_id, 'doc_upload')
                OR private.has_company_permission(company_id, 'doc_version_manage')
                OR private.has_company_permission(company_id, 'manage_documents')
                OR private.has_company_permission(company_id, 'doc_pii_redact')
                OR private.has_document_acl_flag(document_id, 'upload_version')
            )
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );

DROP POLICY IF EXISTS "Company doc managers edit doc permissions" ON public.company_document_permissions;
CREATE POLICY "Company doc managers edit doc permissions"
    ON public.company_document_permissions FOR ALL TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'doc_share')
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_document_acl_flag(document_id, 'share')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'doc_share')
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_document_acl_flag(document_id, 'share')
    );

DROP POLICY IF EXISTS "Authorized members upload company storage objects" ON storage.objects;
CREATE POLICY "Authorized members upload company storage objects"
    ON storage.objects FOR INSERT TO authenticated
    WITH CHECK (
        bucket_id = 'company-documents'
        AND name NOT LIKE '%..%'
        AND (
            private.is_platform_admin()
            OR (
                (split_part(name, '/', 1) ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
                AND (
                    private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_upload')
                    OR private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_version_manage')
                    OR private.has_company_permission((split_part(name, '/', 1))::uuid, 'doc_pii_redact')
                    OR private.has_company_permission((split_part(name, '/', 1))::uuid, 'manage_documents')
                )
            )
        )
    );

COMMIT;
