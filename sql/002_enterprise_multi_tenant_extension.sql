-- ============================================================================
-- IDPLLM (SmartDoc AI) - Enterprise Multi-Tenant & Document AI Extension
-- File: sql/002_enterprise_multi_tenant_extension.sql
--
-- MỤC TIÊU:
--   Mở rộng schema Supabase hiện tại để hỗ trợ đầy đủ hệ thống đa doanh nghiệp
--   (Multi-Tenant), phân quyền RBAC chi tiết, quản lý tài liệu & pipeline AI,
--   và nhật ký hoạt động — TRÊN NGUYÊN TẮC TƯƠNG THÍCH NGƯỢC 100%:
--     * Không xóa hoặc tạo lại public.user_profiles
--     * Không thay đổi ý nghĩa public.user_profiles.role ('user' | 'admin')
--     * Bảo toàn toàn bộ dữ liệu và 5 bảng cũ:
--       user_profiles, feature_usage_logs, user_feature_counts,
--       user_feedbacks, user_feedback_attachments (+ view v_user_feature_stats)
-- ============================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================================
-- 1. MỞ RỘNG BẢNG DOANH NGHIỆP (public.companies)
-- ============================================================================
ALTER TABLE public.companies
    ADD COLUMN IF NOT EXISTS company_code text,
    ADD COLUMN IF NOT EXISTS logo_url text,
    ADD COLUMN IF NOT EXISTS address text,
    ADD COLUMN IF NOT EXISTS representative_name text;

ALTER TABLE public.companies
    DROP CONSTRAINT IF EXISTS companies_status_check;

ALTER TABLE public.companies
    ADD CONSTRAINT companies_status_check
    CHECK (status IN ('pending', 'active', 'locked', 'inactive'));

CREATE UNIQUE INDEX IF NOT EXISTS uq_companies_company_code
    ON public.companies (lower(company_code))
    WHERE company_code IS NOT NULL AND btrim(company_code) <> '';

CREATE INDEX IF NOT EXISTS idx_companies_created_by
    ON public.companies (created_by);

-- ============================================================================
-- 2. MỞ RỘNG BẢNG PHÒNG BAN (public.departments)
-- ============================================================================
ALTER TABLE public.departments
    ADD COLUMN IF NOT EXISTS code text,
    ADD COLUMN IF NOT EXISTS manager_user_id uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'active';

ALTER TABLE public.departments
    DROP CONSTRAINT IF EXISTS departments_status_check;

ALTER TABLE public.departments
    ADD CONSTRAINT departments_status_check
    CHECK (status IN ('active', 'inactive'));

CREATE UNIQUE INDEX IF NOT EXISTS uq_departments_company_code
    ON public.departments (company_id, lower(code))
    WHERE code IS NOT NULL AND btrim(code) <> '';

CREATE INDEX IF NOT EXISTS idx_departments_manager_user
    ON public.departments (manager_user_id);

-- ============================================================================
-- 3. MỞ RỘNG BẢNG THÀNH VIÊN DOANH NGHIỆP (public.company_members)
--    & RÀNG BUỘC CHỐNG THAM CHIẾU CHÉO DOANH NGHIỆP
-- ============================================================================
ALTER TABLE public.company_members
    DROP CONSTRAINT IF EXISTS company_members_status_check;

ALTER TABLE public.company_members
    ADD CONSTRAINT company_members_status_check
    CHECK (status IN ('active', 'suspended', 'inactive'));

CREATE INDEX IF NOT EXISTS idx_company_members_department
    ON public.company_members (department_id);

CREATE INDEX IF NOT EXISTS idx_company_members_invited_by
    ON public.company_members (invited_by);

CREATE OR REPLACE FUNCTION private.validate_company_member_refs()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_role_company_id uuid;
    v_dept_company_id uuid;
BEGIN
    SELECT company_id INTO v_role_company_id
    FROM public.company_roles
    WHERE id = NEW.role_id;

    IF v_role_company_id IS NULL OR v_role_company_id <> NEW.company_id THEN
        RAISE EXCEPTION 'role_id (%) khong thuoc company_id (%)', NEW.role_id, NEW.company_id;
    END IF;

    IF NEW.department_id IS NOT NULL THEN
        SELECT company_id INTO v_dept_company_id
        FROM public.departments
        WHERE id = NEW.department_id;

        IF v_dept_company_id IS NULL OR v_dept_company_id <> NEW.company_id THEN
            RAISE EXCEPTION 'department_id (%) khong thuoc company_id (%)', NEW.department_id, NEW.company_id;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_company_member_refs ON public.company_members;
CREATE TRIGGER trg_validate_company_member_refs
    BEFORE INSERT OR UPDATE OF company_id, role_id, department_id
    ON public.company_members
    FOR EACH ROW
    EXECUTE FUNCTION private.validate_company_member_refs();

-- ============================================================================
-- 4. HỆ THỐNG PHÂN QUYỀN (PERMISSIONS, ROLE-PERMS, MEMBER OVERRIDES, INVITES)
-- ============================================================================

-- 4.1. Danh sách quyền hạn chuẩn toàn nền tảng
CREATE TABLE IF NOT EXISTS public.permissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE,
    module_group text NOT NULL,
    name text NOT NULL,
    description text,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.permissions (code, module_group, name, description)
VALUES
    ('doc_upload', 'Tài liệu & AI', 'Tải lên tài liệu doanh nghiệp', 'Cho phép tải tài liệu lên kho lưu trữ doanh nghiệp'),
    ('doc_ocr_extract', 'Tài liệu & AI', 'Nhận dạng ký tự (OCR) & Trích xuất văn bản/bảng/form', 'Cho phép chạy OCR Tesseract/PyMuPDF, trích bảng và form JSON'),
    ('doc_classify', 'Tài liệu & AI', 'Phân loại tài liệu (PhoBERT / EfficientNetV2)', 'Cho phép phân loại tài liệu tiếng Việt và ảnh giấy tờ'),
    ('doc_pii_detect', 'Tài liệu & AI', 'Phát hiện thông tin nhạy cảm (PII Scan)', 'Cho phép quét phát hiện CCCD, SĐT, Email, MST, STK'),
    ('doc_pii_redact', 'Tài liệu & AI', 'Che thông tin nhạy cảm trên PDF (Redaction)', 'Cho phép xóa vĩnh viễn text nhạy cảm trên PDF'),
    ('doc_qna_graph', 'Tài liệu & AI', 'Hỏi đáp Đa tài liệu (RAG) & Sơ đồ Tri thức', 'Cho phép hỏi đáp FAISS RAG và dựng Knowledge Graph'),
    ('doc_translate_sentiment', 'Tài liệu & AI', 'Dịch văn bản & Phân tích cảm xúc', 'Cho phép dịch tài liệu đa ngôn ngữ và phân tích cảm xúc'),
    ('doc_pdf_tools', 'Tài liệu & AI', 'Công cụ biên tập & chuyển đổi PDF', 'Cho phép ghép, tách, ký, đóng dấu, bảo vệ và chuyển đổi PDF'),
    ('doc_download', 'Tài liệu & AI', 'Tải xuống tài liệu doanh nghiệp', 'Cho phép tải tệp gốc hoặc bản đã xử lý về máy'),
    ('doc_delete', 'Tài liệu & AI', 'Xóa tài liệu doanh nghiệp', 'Cho phép xóa tài liệu thuộc quyền quản lý'),
    ('manage_documents', 'Quản trị Doanh nghiệp', 'Quản lý & phân quyền tất cả tài liệu doanh nghiệp', 'Toàn quyền quản lý kho tài liệu và cấp ACL trong doanh nghiệp'),
    ('manage_departments', 'Quản trị Doanh nghiệp', 'Quản lý phòng ban', 'Tạo, sửa, ngừng kích hoạt phòng ban trong doanh nghiệp'),
    ('manage_members', 'Quản trị Doanh nghiệp', 'Mời, khóa/mở khóa và quản lý nhân viên', 'Gửi lời mời, gán phòng ban/vai trò và khóa thành viên'),
    ('manage_roles', 'Quản trị Doanh nghiệp', 'Tạo, chỉnh sửa và phân công vai trò tùy chỉnh', 'Thiết lập vai trò tùy chỉnh và gán quyền hạn'),
    ('view_company_logs', 'Quản trị Doanh nghiệp', 'Xem nhật ký hoạt động của doanh nghiệp', 'Tra cứu lịch sử thao tác trong phạm vi doanh nghiệp'),
    ('manage_company', 'Quản trị Doanh nghiệp', 'Quản trị toàn bộ cấu hình doanh nghiệp', 'Cập nhật hồ sơ doanh nghiệp và nắm toàn quyền quản trị DN')
ON CONFLICT (code) DO UPDATE SET
    module_group = EXCLUDED.module_group,
    name = EXCLUDED.name,
    description = EXCLUDED.description;

-- 4.2. Quan hệ giữa Vai trò (company_roles) và Quyền hạn (permissions)
CREATE TABLE IF NOT EXISTS public.company_role_permissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    role_id uuid NOT NULL REFERENCES public.company_roles(id) ON DELETE CASCADE,
    permission_code text NOT NULL REFERENCES public.permissions(code) ON DELETE CASCADE,
    is_allowed boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_company_role_permissions UNIQUE (role_id, permission_code)
);

CREATE INDEX IF NOT EXISTS idx_company_role_perms_company
    ON public.company_role_permissions (company_id);
CREATE INDEX IF NOT EXISTS idx_company_role_perms_role
    ON public.company_role_permissions (role_id);
CREATE INDEX IF NOT EXISTS idx_company_role_perms_code
    ON public.company_role_permissions (permission_code);

-- Đồng bộ tự động từ company_roles.permissions (jsonb) -> company_role_permissions
CREATE OR REPLACE FUNCTION private.sync_role_permissions_from_jsonb()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    DELETE FROM public.company_role_permissions
    WHERE role_id = NEW.id;

    IF NEW.is_company_admin THEN
        INSERT INTO public.company_role_permissions (company_id, role_id, permission_code, is_allowed)
        SELECT NEW.company_id, NEW.id, p.code, true
        FROM public.permissions p
        WHERE p.is_active = true
        ON CONFLICT (role_id, permission_code) DO UPDATE SET is_allowed = EXCLUDED.is_allowed;
    ELSE
        INSERT INTO public.company_role_permissions (company_id, role_id, permission_code, is_allowed)
        SELECT
            NEW.company_id,
            NEW.id,
            p.code,
            coalesce((NEW.permissions ->> p.code)::boolean, false)
        FROM public.permissions p
        WHERE NEW.permissions ? p.code
          AND coalesce((NEW.permissions ->> p.code)::boolean, false) = true
        ON CONFLICT (role_id, permission_code) DO UPDATE SET is_allowed = EXCLUDED.is_allowed;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_role_permissions ON public.company_roles;
CREATE TRIGGER trg_sync_role_permissions
    AFTER INSERT OR UPDATE OF permissions, is_company_admin
    ON public.company_roles
    FOR EACH ROW
    EXECUTE FUNCTION private.sync_role_permissions_from_jsonb();

-- Backfill các vai trò sẵn có (nếu có)
INSERT INTO public.company_role_permissions (company_id, role_id, permission_code, is_allowed)
SELECT
    cr.company_id,
    cr.id,
    p.code,
    CASE
        WHEN cr.is_company_admin THEN true
        ELSE coalesce((cr.permissions ->> p.code)::boolean, false)
    END
FROM public.company_roles cr
JOIN public.permissions p ON (cr.is_company_admin OR (cr.permissions ? p.code AND coalesce((cr.permissions ->> p.code)::boolean, false) = true))
ON CONFLICT (role_id, permission_code) DO NOTHING;

-- 4.3. Quyền được cấp hoặc từ chối riêng cho từng thành viên (override vai trò)
CREATE TABLE IF NOT EXISTS public.company_member_permissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    member_id uuid NOT NULL REFERENCES public.company_members(id) ON DELETE CASCADE,
    permission_code text NOT NULL REFERENCES public.permissions(code) ON DELETE CASCADE,
    effect text NOT NULL DEFAULT 'allow' CHECK (effect IN ('allow', 'deny')),
    granted_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    reason text,
    expires_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_company_member_permissions UNIQUE (member_id, permission_code)
);

CREATE INDEX IF NOT EXISTS idx_company_member_perms_company
    ON public.company_member_permissions (company_id);
CREATE INDEX IF NOT EXISTS idx_company_member_perms_member
    ON public.company_member_permissions (member_id);
CREATE INDEX IF NOT EXISTS idx_company_member_perms_code
    ON public.company_member_permissions (permission_code);
CREATE INDEX IF NOT EXISTS idx_company_member_perms_granted_by
    ON public.company_member_permissions (granted_by);

DROP TRIGGER IF EXISTS trg_company_member_permissions_updated_at ON public.company_member_permissions;
CREATE TRIGGER trg_company_member_permissions_updated_at
    BEFORE UPDATE ON public.company_member_permissions
    FOR EACH ROW
    EXECUTE FUNCTION private.set_updated_at();

-- Kiểm tra thành viên thuộc đúng công ty trước khi gán quyền riêng
CREATE OR REPLACE FUNCTION private.validate_member_permission_company()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_member_company_id uuid;
BEGIN
    SELECT company_id INTO v_member_company_id
    FROM public.company_members
    WHERE id = NEW.member_id;

    IF v_member_company_id IS NULL OR v_member_company_id <> NEW.company_id THEN
        RAISE EXCEPTION 'member_id (%) khong thuoc company_id (%)', NEW.member_id, NEW.company_id;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_member_permission_company ON public.company_member_permissions;
CREATE TRIGGER trg_validate_member_permission_company
    BEFORE INSERT OR UPDATE OF company_id, member_id
    ON public.company_member_permissions
    FOR EACH ROW
    EXECUTE FUNCTION private.validate_member_permission_company();

-- 4.4. Bổ sung chỉ mục FK & chống mời trùng đang pending cho company_invitations
CREATE INDEX IF NOT EXISTS idx_company_invitations_department
    ON public.company_invitations (department_id);
CREATE INDEX IF NOT EXISTS idx_company_invitations_role
    ON public.company_invitations (role_id);
CREATE INDEX IF NOT EXISTS idx_company_invitations_invited_by
    ON public.company_invitations (invited_by);

CREATE UNIQUE INDEX IF NOT EXISTS uq_company_invitations_pending_email
    ON public.company_invitations (company_id, lower(email))
    WHERE status = 'pending';

-- 4.5. Nâng cấp private.has_company_permission để xét cả company_member_permissions & company_role_permissions
CREATE OR REPLACE FUNCTION private.has_company_permission(p_company_id uuid, p_perm text)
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
        LEFT JOIN public.company_member_permissions cmp
            ON cmp.member_id = cm.id
           AND cmp.permission_code = p_perm
           AND (cmp.expires_at IS NULL OR cmp.expires_at > now())
        WHERE cm.company_id = p_company_id
          AND cm.user_id = (SELECT auth.uid())
          AND cm.status = 'active'
          AND c.status = 'active'
          AND up.is_active = true
          AND (
              cr.is_company_admin = true
              OR coalesce((cr.permissions ->> 'manage_company')::boolean, false) = true
              OR (
                  coalesce(cmp.effect, '') <> 'deny'
                  AND (
                      cmp.effect = 'allow'
                      OR coalesce((cr.permissions ->> p_perm)::boolean, false) = true
                      OR EXISTS (
                          SELECT 1
                          FROM public.company_role_permissions crp
                          WHERE crp.role_id = cr.id
                            AND crp.permission_code = p_perm
                            AND crp.is_allowed = true
                      )
                  )
              )
          )
    );
$$;

-- ============================================================================
-- 5. HỆ THỐNG QUẢN LÝ TÀI LIỆU & LỊCH SỬ XỬ LÝ AI
-- ============================================================================

-- 5.1. Danh mục tài liệu (theo từng doanh nghiệp, hỗ trợ phân cấp cha-con)
CREATE TABLE IF NOT EXISTS public.document_categories (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    parent_id uuid REFERENCES public.document_categories(id) ON DELETE SET NULL,
    name text NOT NULL,
    code text,
    description text,
    is_active boolean NOT NULL DEFAULT true,
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_document_categories_company_name UNIQUE (company_id, name)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_document_categories_company_code
    ON public.document_categories (company_id, lower(code))
    WHERE code IS NOT NULL AND btrim(code) <> '';
CREATE INDEX IF NOT EXISTS idx_document_categories_company
    ON public.document_categories (company_id);
CREATE INDEX IF NOT EXISTS idx_document_categories_parent
    ON public.document_categories (parent_id);
CREATE INDEX IF NOT EXISTS idx_document_categories_created_by
    ON public.document_categories (created_by);

DROP TRIGGER IF EXISTS trg_document_categories_updated_at ON public.document_categories;
CREATE TRIGGER trg_document_categories_updated_at
    BEFORE UPDATE ON public.document_categories
    FOR EACH ROW
    EXECUTE FUNCTION private.set_updated_at();

-- 5.2. Loại tài liệu (hệ thống mặc định company_id IS NULL + tùy chỉnh theo doanh nghiệp)
CREATE TABLE IF NOT EXISTS public.document_types (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid REFERENCES public.companies(id) ON DELETE CASCADE,
    code text NOT NULL,
    name text NOT NULL,
    ai_label text,
    description text,
    is_system boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_document_types_system_code
    ON public.document_types (lower(code))
    WHERE company_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_types_company_code
    ON public.document_types (company_id, lower(code))
    WHERE company_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_document_types_company
    ON public.document_types (company_id);
CREATE INDEX IF NOT EXISTS idx_document_types_created_by
    ON public.document_types (created_by);

DROP TRIGGER IF EXISTS trg_document_types_updated_at ON public.document_types;
CREATE TRIGGER trg_document_types_updated_at
    BEFORE UPDATE ON public.document_types
    FOR EACH ROW
    EXECUTE FUNCTION private.set_updated_at();

INSERT INTO public.document_types (company_id, code, name, ai_label, description, is_system)
SELECT NULL, v.code, v.name, v.ai_label, v.description, true
FROM (VALUES
    ('hoa_don_gtgt', 'Hóa đơn GTGT', 'Hoa_don_GTGT', 'Hóa đơn giá trị gia tăng / chứng từ thanh toán'),
    ('hop_dong_lao_dong', 'Hợp đồng lao động', 'Hop_dong_lao_dong', 'Hợp đồng lao động và phụ lục nhân sự'),
    ('bien_ban_hop', 'Biên bản họp', 'Bien_ban_hop', 'Biên bản cuộc họp nội bộ và nghị quyết'),
    ('cv', 'Hồ sơ ứng viên (CV)', 'cv', 'Sơ yếu lý lịch / CV ứng tuyển'),
    ('cccd', 'CCCD / Giấy tờ tùy thân', 'CCCD', 'Căn cước công dân / CMND / hộ chiếu'),
    ('khac', 'Tài liệu khác', 'khac', 'Các loại tài liệu hành chính và nghiệp vụ khác')
) AS v(code, name, ai_label, description)
WHERE NOT EXISTS (
    SELECT 1 FROM public.document_types dt
    WHERE dt.company_id IS NULL AND lower(dt.code) = lower(v.code)
);

-- 5.3. Mở rộng bảng Tài liệu doanh nghiệp (public.company_documents)
ALTER TABLE public.company_documents
    ADD COLUMN IF NOT EXISTS category_id uuid REFERENCES public.document_categories(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS document_type_id uuid REFERENCES public.document_types(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS current_version_no integer NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'active',
    ADD COLUMN IF NOT EXISTS ai_processing_status text NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS deleted_at timestamptz,
    ADD COLUMN IF NOT EXISTS deleted_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL;

ALTER TABLE public.company_documents
    DROP CONSTRAINT IF EXISTS company_documents_current_version_no_check,
    DROP CONSTRAINT IF EXISTS company_documents_status_check,
    DROP CONSTRAINT IF EXISTS company_documents_ai_processing_status_check;

ALTER TABLE public.company_documents
    ADD CONSTRAINT company_documents_current_version_no_check CHECK (current_version_no >= 1),
    ADD CONSTRAINT company_documents_status_check CHECK (status IN ('active', 'archived', 'deleted')),
    ADD CONSTRAINT company_documents_ai_processing_status_check CHECK (ai_processing_status IN ('pending', 'processing', 'completed', 'failed'));

CREATE INDEX IF NOT EXISTS idx_company_documents_category
    ON public.company_documents (category_id);
CREATE INDEX IF NOT EXISTS idx_company_documents_type
    ON public.company_documents (document_type_id);
CREATE INDEX IF NOT EXISTS idx_company_documents_uploaded_by
    ON public.company_documents (uploaded_by);
CREATE INDEX IF NOT EXISTS idx_company_documents_deleted_by
    ON public.company_documents (deleted_by);
CREATE INDEX IF NOT EXISTS idx_company_documents_company_status_created
    ON public.company_documents (company_id, status, created_at DESC);

-- Ràng buộc tài liệu thuộc đúng phòng ban & danh mục của cùng công ty
CREATE OR REPLACE FUNCTION private.validate_company_document_refs()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_dept_company_id uuid;
    v_cat_company_id uuid;
    v_type_company_id uuid;
BEGIN
    IF NEW.department_id IS NOT NULL THEN
        SELECT company_id INTO v_dept_company_id FROM public.departments WHERE id = NEW.department_id;
        IF v_dept_company_id IS NULL OR v_dept_company_id <> NEW.company_id THEN
            RAISE EXCEPTION 'department_id (%) khong thuoc company_id (%)', NEW.department_id, NEW.company_id;
        END IF;
    END IF;

    IF NEW.category_id IS NOT NULL THEN
        SELECT company_id INTO v_cat_company_id FROM public.document_categories WHERE id = NEW.category_id;
        IF v_cat_company_id IS NULL OR v_cat_company_id <> NEW.company_id THEN
            RAISE EXCEPTION 'category_id (%) khong thuoc company_id (%)', NEW.category_id, NEW.company_id;
        END IF;
    END IF;

    IF NEW.document_type_id IS NOT NULL THEN
        SELECT company_id INTO v_type_company_id FROM public.document_types WHERE id = NEW.document_type_id;
        IF v_type_company_id IS NOT NULL AND v_type_company_id <> NEW.company_id THEN
            RAISE EXCEPTION 'document_type_id (%) khong thuoc company_id (%)', NEW.document_type_id, NEW.company_id;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_company_document_refs ON public.company_documents;
CREATE TRIGGER trg_validate_company_document_refs
    BEFORE INSERT OR UPDATE OF company_id, department_id, category_id, document_type_id
    ON public.company_documents
    FOR EACH ROW
    EXECUTE FUNCTION private.validate_company_document_refs();

-- 5.4. Mở rộng nhẹ public.company_document_permissions (chỉ mục + metadata cấp quyền)
ALTER TABLE public.company_document_permissions
    ADD COLUMN IF NOT EXISTS granted_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

CREATE INDEX IF NOT EXISTS idx_company_doc_perms_company_target
    ON public.company_document_permissions (company_id, target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_company_doc_perms_granted_by
    ON public.company_document_permissions (granted_by);

DROP TRIGGER IF EXISTS trg_company_document_permissions_updated_at ON public.company_document_permissions;
CREATE TRIGGER trg_company_document_permissions_updated_at
    BEFORE UPDATE ON public.company_document_permissions
    FOR EACH ROW
    EXECUTE FUNCTION private.set_updated_at();

-- Cập nhật hàm kiểm tra quyền xem tài liệu để tôn trọng trạng thái soft-delete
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
                    )
              )
          )
    );
$$;

-- Helper kiểm tra quyền xử lý AI trên từng tài liệu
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
        JOIN public.company_members cm ON cm.company_id = d.company_id AND cm.user_id = (SELECT auth.uid())
        WHERE d.id = p_doc_id
          AND d.status = 'active'
          AND private.can_view_company_document(d.id)
          AND (
              private.has_company_permission(d.company_id, 'manage_documents')
              OR private.has_company_permission(d.company_id, 'doc_ocr_extract')
              OR private.has_company_permission(d.company_id, 'doc_classify')
              OR private.has_company_permission(d.company_id, 'doc_pii_detect')
              OR private.has_company_permission(d.company_id, 'doc_pii_redact')
              OR private.has_company_permission(d.company_id, 'doc_qna_graph')
              OR private.has_company_permission(d.company_id, 'doc_translate_sentiment')
              OR private.has_company_permission(d.company_id, 'doc_pdf_tools')
              OR EXISTS (
                  SELECT 1
                  FROM public.company_document_permissions dp
                  WHERE dp.document_id = d.id
                    AND dp.can_process = true
                    AND (
                        (dp.target_type = 'user' AND dp.target_id = (SELECT auth.uid()))
                        OR (dp.target_type = 'role' AND dp.target_id = cm.role_id)
                        OR (dp.target_type = 'department' AND cm.department_id IS NOT NULL AND dp.target_id = cm.department_id)
                    )
              )
          )
    );
$$;

-- 5.5. Phiên bản tài liệu (public.document_versions)
CREATE TABLE IF NOT EXISTS public.document_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.company_documents(id) ON DELETE CASCADE,
    version_number integer NOT NULL CHECK (version_number >= 1),
    storage_bucket text NOT NULL DEFAULT 'company-documents',
    storage_path text NOT NULL,
    file_name text NOT NULL,
    mime_type text,
    file_size bigint NOT NULL DEFAULT 0 CHECK (file_size >= 0),
    checksum_sha256 text,
    change_note text,
    is_redacted_version boolean NOT NULL DEFAULT false,
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_document_versions_doc_ver UNIQUE (document_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_document_versions_company
    ON public.document_versions (company_id);
CREATE INDEX IF NOT EXISTS idx_document_versions_document
    ON public.document_versions (document_id, version_number DESC);
CREATE INDEX IF NOT EXISTS idx_document_versions_created_by
    ON public.document_versions (created_by);

-- 5.6. Lịch sử xử lý tài liệu bằng AI/PDF (public.document_processing_jobs)
CREATE TABLE IF NOT EXISTS public.document_processing_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.company_documents(id) ON DELETE CASCADE,
    version_id uuid REFERENCES public.document_versions(id) ON DELETE SET NULL,
    triggered_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    job_type text NOT NULL CHECK (job_type IN (
        'ocr', 'classify', 'extract_form', 'pii_scan', 'redact',
        'qna_index', 'knowledge_graph', 'summary', 'translate', 'sentiment', 'full_pipeline'
    )),
    engine_name text,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'failed')),
    started_at timestamptz,
    completed_at timestamptz,
    duration_ms integer CHECK (duration_ms IS NULL OR duration_ms >= 0),
    error_message text,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_doc_jobs_company_created
    ON public.document_processing_jobs (company_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_jobs_document
    ON public.document_processing_jobs (document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_jobs_version
    ON public.document_processing_jobs (version_id);
CREATE INDEX IF NOT EXISTS idx_doc_jobs_triggered_by
    ON public.document_processing_jobs (triggered_by);
CREATE INDEX IF NOT EXISTS idx_doc_jobs_status
    ON public.document_processing_jobs (company_id, status);

-- 5.7. Kết quả OCR (public.document_ocr_results)
CREATE TABLE IF NOT EXISTS public.document_ocr_results (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.company_documents(id) ON DELETE CASCADE,
    version_id uuid REFERENCES public.document_versions(id) ON DELETE SET NULL,
    job_id uuid REFERENCES public.document_processing_jobs(id) ON DELETE SET NULL,
    ocr_engine text NOT NULL CHECK (ocr_engine IN ('pymupdf', 'tesseract', 'hybrid')),
    language text NOT NULL DEFAULT 'vie',
    page_count integer NOT NULL DEFAULT 1 CHECK (page_count >= 0),
    extracted_text text NOT NULL,
    avg_confidence double precision,
    pages_metadata jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_doc_ocr_company_created
    ON public.document_ocr_results (company_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_ocr_document
    ON public.document_ocr_results (document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_ocr_version
    ON public.document_ocr_results (version_id);
CREATE INDEX IF NOT EXISTS idx_doc_ocr_job
    ON public.document_ocr_results (job_id);
CREATE INDEX IF NOT EXISTS idx_doc_ocr_created_by
    ON public.document_ocr_results (created_by);

-- 5.8. Kết quả phân loại tài liệu (public.document_classification_results)
CREATE TABLE IF NOT EXISTS public.document_classification_results (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.company_documents(id) ON DELETE CASCADE,
    version_id uuid REFERENCES public.document_versions(id) ON DELETE SET NULL,
    job_id uuid REFERENCES public.document_processing_jobs(id) ON DELETE SET NULL,
    model_name text NOT NULL CHECK (model_name IN ('phobert', 'efficientnetv2b0', 'llm', 'hybrid')),
    model_version text,
    predicted_label text NOT NULL,
    confidence double precision NOT NULL CHECK (confidence >= 0 AND confidence <= 100),
    probabilities jsonb NOT NULL DEFAULT '{}'::jsonb,
    is_human_reviewed boolean NOT NULL DEFAULT false,
    confirmed_label text,
    reviewed_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    reviewed_at timestamptz,
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_doc_cls_company_created
    ON public.document_classification_results (company_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_cls_document
    ON public.document_classification_results (document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_cls_version
    ON public.document_classification_results (version_id);
CREATE INDEX IF NOT EXISTS idx_doc_cls_job
    ON public.document_classification_results (job_id);
CREATE INDEX IF NOT EXISTS idx_doc_cls_reviewed_by
    ON public.document_classification_results (reviewed_by);
CREATE INDEX IF NOT EXISTS idx_doc_cls_created_by
    ON public.document_classification_results (created_by);

-- 5.9. Kết quả phát hiện thông tin nhạy cảm PII (public.document_pii_detections)
CREATE TABLE IF NOT EXISTS public.document_pii_detections (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.company_documents(id) ON DELETE CASCADE,
    version_id uuid REFERENCES public.document_versions(id) ON DELETE SET NULL,
    job_id uuid REFERENCES public.document_processing_jobs(id) ON DELETE SET NULL,
    detection_method text NOT NULL DEFAULT 'regex' CHECK (detection_method IN ('regex', 'llm', 'hybrid')),
    pii_type text NOT NULL CHECK (pii_type IN (
        'email', 'phone', 'id_card', 'tax_code', 'bank_account', 'date_of_birth', 'other'
    )),
    page_number integer CHECK (page_number IS NULL OR page_number >= 1),
    match_count integer NOT NULL DEFAULT 0 CHECK (match_count >= 0),
    masked_preview text,
    findings jsonb NOT NULL DEFAULT '[]'::jsonb,
    severity text NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high')),
    created_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_doc_pii_company_created
    ON public.document_pii_detections (company_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_pii_document
    ON public.document_pii_detections (document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_pii_version
    ON public.document_pii_detections (version_id);
CREATE INDEX IF NOT EXISTS idx_doc_pii_job
    ON public.document_pii_detections (job_id);
CREATE INDEX IF NOT EXISTS idx_doc_pii_created_by
    ON public.document_pii_detections (created_by);

-- 5.10. Lịch sử che thông tin PDF (public.document_redaction_logs)
CREATE TABLE IF NOT EXISTS public.document_redaction_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES public.companies(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.company_documents(id) ON DELETE CASCADE,
    source_version_id uuid REFERENCES public.document_versions(id) ON DELETE SET NULL,
    redacted_version_id uuid REFERENCES public.document_versions(id) ON DELETE SET NULL,
    job_id uuid REFERENCES public.document_processing_jobs(id) ON DELETE SET NULL,
    redacted_storage_path text,
    redacted_types text[] NOT NULL DEFAULT '{}'::text[],
    total_redacted_items integer NOT NULL DEFAULT 0 CHECK (total_redacted_items >= 0),
    page_numbers integer[] NOT NULL DEFAULT '{}'::integer[],
    status text NOT NULL DEFAULT 'success' CHECK (status IN ('success', 'failed')),
    error_message text,
    executed_by uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_doc_redact_company_created
    ON public.document_redaction_logs (company_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_redact_document
    ON public.document_redaction_logs (document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_doc_redact_source_ver
    ON public.document_redaction_logs (source_version_id);
CREATE INDEX IF NOT EXISTS idx_doc_redact_target_ver
    ON public.document_redaction_logs (redacted_version_id);
CREATE INDEX IF NOT EXISTS idx_doc_redact_job
    ON public.document_redaction_logs (job_id);
CREATE INDEX IF NOT EXISTS idx_doc_redact_executed_by
    ON public.document_redaction_logs (executed_by);

-- ============================================================================
-- 6. MỞ RỘNG NHẬT KÝ HOẠT ĐỘNG (public.company_audit_logs)
-- ============================================================================
ALTER TABLE public.company_audit_logs
    ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'success',
    ADD COLUMN IF NOT EXISTS error_message text;

ALTER TABLE public.company_audit_logs
    DROP CONSTRAINT IF EXISTS company_audit_logs_status_check;

ALTER TABLE public.company_audit_logs
    ADD CONSTRAINT company_audit_logs_status_check
    CHECK (status IN ('success', 'failed'));

CREATE INDEX IF NOT EXISTS idx_company_audit_logs_actor_created
    ON public.company_audit_logs (actor_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_company_audit_logs_action_created
    ON public.company_audit_logs (action, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_company_audit_logs_status_created
    ON public.company_audit_logs (status, created_at DESC);

-- ============================================================================
-- 7. BỔ SUNG CHỈ MỤC FK CÒN THIẾU CHO CÁC BẢNG CŨ (KHÔNG THAY ĐỔI DỮ LIỆU)
-- ============================================================================
CREATE INDEX IF NOT EXISTS idx_user_feedbacks_replied_by
    ON public.user_feedbacks (replied_by);

-- ============================================================================
-- 8. BẬT RLS & THIẾT LẬP CHÍNH SÁCH BẢO MẬT CHO TẤT CẢ BẢNG MỚI
-- ============================================================================

-- 8.1. permissions
ALTER TABLE public.permissions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authenticated users read permissions catalog" ON public.permissions;
CREATE POLICY "Authenticated users read permissions catalog"
    ON public.permissions
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "Platform admin manages permissions catalog" ON public.permissions;
CREATE POLICY "Platform admin manages permissions catalog"
    ON public.permissions
    FOR ALL
    TO authenticated
    USING (private.is_platform_admin())
    WITH CHECK (private.is_platform_admin());

-- 8.2. company_role_permissions
ALTER TABLE public.company_role_permissions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Company members view role permissions" ON public.company_role_permissions;
CREATE POLICY "Company members view role permissions"
    ON public.company_role_permissions
    FOR SELECT
    TO authenticated
    USING (private.is_platform_admin() OR private.is_company_member(company_id));

DROP POLICY IF EXISTS "Company role managers edit role permissions" ON public.company_role_permissions;
CREATE POLICY "Company role managers edit role permissions"
    ON public.company_role_permissions
    FOR ALL
    TO authenticated
    USING (private.is_platform_admin() OR private.has_company_permission(company_id, 'manage_roles'))
    WITH CHECK (private.is_platform_admin() OR private.has_company_permission(company_id, 'manage_roles'));

-- 8.3. company_member_permissions
ALTER TABLE public.company_member_permissions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Company members view member permissions" ON public.company_member_permissions;
CREATE POLICY "Company members view member permissions"
    ON public.company_member_permissions
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'manage_roles')
        OR EXISTS (
            SELECT 1 FROM public.company_members cm
            WHERE cm.id = company_member_permissions.member_id
              AND cm.user_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS "Company admins manage member permissions" ON public.company_member_permissions;
CREATE POLICY "Company admins manage member permissions"
    ON public.company_member_permissions
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_roles')
        OR private.has_company_permission(company_id, 'manage_members')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_roles')
        OR private.has_company_permission(company_id, 'manage_members')
    );

-- 8.4. document_categories
ALTER TABLE public.document_categories ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Company members view document categories" ON public.document_categories;
CREATE POLICY "Company members view document categories"
    ON public.document_categories
    FOR SELECT
    TO authenticated
    USING (private.is_platform_admin() OR private.is_company_member(company_id));

DROP POLICY IF EXISTS "Document managers manage categories" ON public.document_categories;
CREATE POLICY "Document managers manage categories"
    ON public.document_categories
    FOR ALL
    TO authenticated
    USING (private.is_platform_admin() OR private.has_company_permission(company_id, 'manage_documents'))
    WITH CHECK (private.is_platform_admin() OR private.has_company_permission(company_id, 'manage_documents'));

-- 8.5. document_types
ALTER TABLE public.document_types ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Members view system or company document types" ON public.document_types;
CREATE POLICY "Members view system or company document types"
    ON public.document_types
    FOR SELECT
    TO authenticated
    USING (
        company_id IS NULL
        OR private.is_platform_admin()
        OR private.is_company_member(company_id)
    );

DROP POLICY IF EXISTS "Managers manage company document types" ON public.document_types;
CREATE POLICY "Managers manage company document types"
    ON public.document_types
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR (company_id IS NOT NULL AND private.has_company_permission(company_id, 'manage_documents'))
    )
    WITH CHECK (
        private.is_platform_admin()
        OR (company_id IS NOT NULL AND private.has_company_permission(company_id, 'manage_documents'))
    );

-- 8.6. document_versions
ALTER TABLE public.document_versions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authorized members view document versions" ON public.document_versions;
CREATE POLICY "Authorized members view document versions"
    ON public.document_versions
    FOR SELECT
    TO authenticated
    USING (private.is_platform_admin() OR private.can_view_company_document(document_id));

DROP POLICY IF EXISTS "Authorized members create document versions" ON public.document_versions;
CREATE POLICY "Authorized members create document versions"
    ON public.document_versions
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_view_company_document(document_id)
            AND (
                private.has_company_permission(company_id, 'doc_upload')
                OR private.has_company_permission(company_id, 'manage_documents')
                OR private.has_company_permission(company_id, 'doc_pii_redact')
            )
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );

-- 8.7. document_processing_jobs
ALTER TABLE public.document_processing_jobs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authorized members view processing jobs" ON public.document_processing_jobs;
CREATE POLICY "Authorized members view processing jobs"
    ON public.document_processing_jobs
    FOR SELECT
    TO authenticated
    USING (private.is_platform_admin() OR private.can_view_company_document(document_id));

DROP POLICY IF EXISTS "Authorized members create processing jobs" ON public.document_processing_jobs;
CREATE POLICY "Authorized members create processing jobs"
    ON public.document_processing_jobs
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND (triggered_by IS NULL OR triggered_by = (SELECT auth.uid()))
        )
    );

DROP POLICY IF EXISTS "Authorized members update processing jobs" ON public.document_processing_jobs;
CREATE POLICY "Authorized members update processing jobs"
    ON public.document_processing_jobs
    FOR UPDATE
    TO authenticated
    USING (private.is_platform_admin() OR private.can_process_company_document(document_id))
    WITH CHECK (private.is_platform_admin() OR private.can_process_company_document(document_id));

-- 8.8. document_ocr_results
ALTER TABLE public.document_ocr_results ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authorized members view ocr results" ON public.document_ocr_results;
CREATE POLICY "Authorized members view ocr results"
    ON public.document_ocr_results
    FOR SELECT
    TO authenticated
    USING (private.is_platform_admin() OR private.can_view_company_document(document_id));

DROP POLICY IF EXISTS "Authorized members insert ocr results" ON public.document_ocr_results;
CREATE POLICY "Authorized members insert ocr results"
    ON public.document_ocr_results
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND private.has_company_permission(company_id, 'doc_ocr_extract')
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );

-- 8.9. document_classification_results
ALTER TABLE public.document_classification_results ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authorized members view classification results" ON public.document_classification_results;
CREATE POLICY "Authorized members view classification results"
    ON public.document_classification_results
    FOR SELECT
    TO authenticated
    USING (private.is_platform_admin() OR private.can_view_company_document(document_id));

DROP POLICY IF EXISTS "Authorized members insert classification results" ON public.document_classification_results;
CREATE POLICY "Authorized members insert classification results"
    ON public.document_classification_results
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND private.has_company_permission(company_id, 'doc_classify')
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );

DROP POLICY IF EXISTS "Authorized members review classification results" ON public.document_classification_results;
CREATE POLICY "Authorized members review classification results"
    ON public.document_classification_results
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND private.has_company_permission(company_id, 'doc_classify')
        )
    )
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND private.has_company_permission(company_id, 'doc_classify')
        )
    );

-- 8.10. document_pii_detections
ALTER TABLE public.document_pii_detections ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authorized members view pii detections" ON public.document_pii_detections;
CREATE POLICY "Authorized members view pii detections"
    ON public.document_pii_detections
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR (
            private.can_view_company_document(document_id)
            AND (
                private.has_company_permission(company_id, 'doc_pii_detect')
                OR private.has_company_permission(company_id, 'doc_pii_redact')
                OR private.has_company_permission(company_id, 'manage_documents')
            )
        )
    );

DROP POLICY IF EXISTS "Authorized members insert pii detections" ON public.document_pii_detections;
CREATE POLICY "Authorized members insert pii detections"
    ON public.document_pii_detections
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND private.has_company_permission(company_id, 'doc_pii_detect')
            AND (created_by IS NULL OR created_by = (SELECT auth.uid()))
        )
    );

-- 8.11. document_redaction_logs
ALTER TABLE public.document_redaction_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authorized members view redaction logs" ON public.document_redaction_logs;
CREATE POLICY "Authorized members view redaction logs"
    ON public.document_redaction_logs
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR (
            private.can_view_company_document(document_id)
            AND (
                private.has_company_permission(company_id, 'doc_pii_redact')
                OR private.has_company_permission(company_id, 'manage_documents')
                OR private.has_company_permission(company_id, 'view_company_logs')
            )
        )
    );

DROP POLICY IF EXISTS "Authorized members insert redaction logs" ON public.document_redaction_logs;
CREATE POLICY "Authorized members insert redaction logs"
    ON public.document_redaction_logs
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR (
            private.can_process_company_document(document_id)
            AND private.has_company_permission(company_id, 'doc_pii_redact')
            AND (executed_by IS NULL OR executed_by = (SELECT auth.uid()))
        )
    );

COMMIT;
