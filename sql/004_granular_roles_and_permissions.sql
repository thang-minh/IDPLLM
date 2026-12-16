-- ============================================================================
-- IDPLLM (SmartDoc AI) - Granular Roles & 5-Group Permissions Extension
-- File: sql/004_granular_roles_and_permissions.sql
--
-- MỤC TIÊU:
--   1. Mở rộng public.permissions đủ 5 nhóm quyền chi tiết (giữ nguyên 16 mã cũ).
--   2. Nâng cấp private.has_company_permission() tuân thủ:
--        - Tài khoản hệ thống, thành viên và doanh nghiệp phải active.
--        - Deny tường minh trong company_member_permissions luôn được ưu tiên kiểm tra.
--        - Hỗ trợ kiểm tra mã quyền chi tiết lẫn fallback tương thích ngược cho role cũ.
--   3. Cập nhật RLS policies dùng các mã quyền chi tiết mới + ngăn gỡ role admin cuối cùng.
-- ============================================================================

BEGIN;

-- 1. Seed đầy đủ 5 nhóm quyền chi tiết (giữ nguyên toàn bộ 16 key cũ)
INSERT INTO public.permissions (code, module_group, name, description)
VALUES
    -- Nhóm 1: Quản lý doanh nghiệp
    ('company_view', 'Quản lý doanh nghiệp', 'Xem thông tin doanh nghiệp', 'Xem hồ sơ, trạng thái và cơ cấu chung của doanh nghiệp'),
    ('company_edit', 'Quản lý doanh nghiệp', 'Chỉnh sửa thông tin doanh nghiệp', 'Cập nhật tên, mã số thuế, địa chỉ, liên hệ doanh nghiệp'),
    ('manage_departments', 'Quản lý doanh nghiệp', 'Quản lý phòng ban', 'Tạo, chỉnh sửa và vô hiệu hóa phòng ban trong doanh nghiệp'),
    ('manage_members', 'Quản lý doanh nghiệp', 'Quản lý nhân viên', 'Xem, cập nhật phòng ban và quản lý hồ sơ nhân viên'),
    ('member_invite', 'Quản lý doanh nghiệp', 'Mời nhân viên', 'Gửi và thu hồi lời mời nhân viên tham gia doanh nghiệp'),
    ('member_suspend', 'Quản lý doanh nghiệp', 'Khóa hoặc vô hiệu hóa thành viên', 'Tạm khóa, vô hiệu hóa hoặc gỡ thành viên theo chính sách'),
    ('manage_company', 'Quản lý doanh nghiệp', 'Quản trị toàn bộ doanh nghiệp', 'Toàn quyền cấu hình và điều hành trong phạm vi doanh nghiệp'),

    -- Nhóm 2: Quản lý quyền hạn
    ('role_view', 'Quản lý quyền hạn', 'Xem vai trò', 'Xem danh sách vai trò và ma trận quyền trong doanh nghiệp'),
    ('role_create', 'Quản lý quyền hạn', 'Tạo vai trò', 'Tạo mới hoặc sao chép vai trò tùy chỉnh trong doanh nghiệp'),
    ('role_edit', 'Quản lý quyền hạn', 'Chỉnh sửa vai trò', 'Cập nhật tên, mô tả và danh sách quyền của vai trò'),
    ('role_delete', 'Quản lý quyền hạn', 'Xóa vai trò', 'Xóa vai trò tùy chỉnh không còn thành viên sử dụng'),
    ('role_assign', 'Quản lý quyền hạn', 'Gán vai trò cho thành viên', 'Thay đổi và phân công vai trò cho nhân viên'),
    ('manage_roles', 'Quản lý quyền hạn', 'Quản lý quyền tùy chỉnh', 'Cấp hoặc thu hồi quyền ghi đè riêng theo từng thành viên'),

    -- Nhóm 3: Quản lý tài liệu
    ('doc_view', 'Quản lý tài liệu', 'Xem tài liệu', 'Xem danh sách và nội dung tài liệu trong phạm vi được cấp'),
    ('doc_upload', 'Quản lý tài liệu', 'Tải tài liệu lên', 'Tải lên tài liệu mới vào kho lưu trữ doanh nghiệp'),
    ('doc_edit', 'Quản lý tài liệu', 'Chỉnh sửa thông tin tài liệu', 'Cập nhật tiêu đề, phân loại và danh mục tài liệu'),
    ('doc_delete', 'Quản lý tài liệu', 'Xóa tài liệu', 'Xóa mềm hoặc gỡ bỏ tài liệu thuộc quyền cho phép'),
    ('doc_download', 'Quản lý tài liệu', 'Tải tài liệu xuống', 'Tải xuống tệp gốc hoặc bản đã xử lý từ Supabase Storage'),
    ('doc_share', 'Quản lý tài liệu', 'Chia sẻ tài liệu', 'Thiết lập phạm vi hiển thị và phân quyền chi tiết cho tài liệu'),
    ('doc_version_manage', 'Quản lý tài liệu', 'Quản lý phiên bản', 'Tạo, đối chiếu và khôi phục phiên bản tài liệu'),
    ('manage_documents', 'Quản lý tài liệu', 'Quản lý toàn bộ kho tài liệu', 'Toàn quyền quản trị kho tài liệu doanh nghiệp'),

    -- Nhóm 4: Xử lý AI
    ('doc_ocr_extract', 'Xử lý AI', 'Nhận dạng ký tự (OCR)', 'Đọc PDF và nhận dạng ký tự tiếng Việt qua Tesseract / PyMuPDF'),
    ('doc_classify', 'Xử lý AI', 'Phân loại tài liệu (PhoBERT)', 'Phân loại tự động văn bản tiếng Việt bằng PhoBERT'),
    ('doc_image_classify', 'Xử lý AI', 'Phân loại hình ảnh (EfficientNetV2)', 'Nhận diện loại giấy tờ/hình ảnh bằng EfficientNetV2B0'),
    ('doc_pii_detect', 'Xử lý AI', 'Phát hiện thông tin cá nhân (PII)', 'Quét phát hiện CCCD, SĐT, Email, MST, STK trong tài liệu'),
    ('doc_pii_redact', 'Xử lý AI', 'Che thông tin nhạy cảm (Redaction)', 'Xóa vĩnh viễn vùng thông tin nhạy cảm trên tệp PDF'),
    ('doc_qna_graph', 'Xử lý AI', 'Hỏi đáp tài liệu & Sơ đồ Tri thức', 'Truy vấn FAISS RAG đa tài liệu và xây dựng Knowledge Graph'),
    ('doc_form_extract', 'Xử lý AI', 'Trích xuất biểu mẫu (JSON)', 'Bóc tách thông tin có cấu trúc JSON từ hóa đơn, CCCD, CV'),
    ('doc_translate_sentiment', 'Xử lý AI', 'Dịch văn bản & Phân tích cảm xúc', 'Dịch tài liệu đa ngôn ngữ và đánh giá sắc thái văn bản'),
    ('doc_pdf_tools', 'Xử lý AI', 'Công cụ PDF & chức năng AI khác', 'Ghép, tách, ký, đóng dấu, bảo vệ, chuyển đổi và so sánh tài liệu'),

    -- Nhóm 5: Quản lý và giám sát
    ('view_company_logs', 'Quản lý và giám sát', 'Xem nhật ký hoạt động', 'Tra cứu nhật ký thao tác trong phạm vi doanh nghiệp'),
    ('view_processing_history', 'Quản lý và giám sát', 'Xem lịch sử xử lý', 'Theo dõi tiến trình và kết quả chạy OCR, phân loại, PII, Redaction'),
    ('view_company_reports', 'Quản lý và giám sát', 'Xem báo cáo doanh nghiệp', 'Xem thống kê tổng hợp sử dụng tính năng AI và tài liệu doanh nghiệp')
ON CONFLICT (code) DO UPDATE SET
    module_group = EXCLUDED.module_group,
    name = EXCLUDED.name,
    description = EXCLUDED.description;

-- 2. Đồng bộ lại bảng company_role_permissions cho bất kỳ role hiện hữu nào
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
JOIN public.permissions p ON (
    cr.is_company_admin
    OR (cr.permissions ? p.code AND coalesce((cr.permissions ->> p.code)::boolean, false) = true)
)
ON CONFLICT (role_id, permission_code) DO UPDATE SET is_allowed = EXCLUDED.is_allowed;

-- 3. Nâng cấp hàm kiểm tra quyền chi tiết trên DB (tôn trọng deny tường minh + fallback legacy tương thích ngược)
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
      AND up.is_active = true
    LIMIT 1;

    IF v_member_id IS NULL THEN
        RETURN false;
    END IF;

    -- 1. Kiểm tra từ chối/cấp riêng cho thành viên (còn hiệu lực)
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

    -- 2. Quản trị viên doanh nghiệp / Chủ doanh nghiệp
    IF v_is_admin OR coalesce((v_perms ->> 'manage_company')::boolean, false) THEN
        RETURN true;
    END IF;

    -- 3. Kiểm tra bảng quan hệ company_role_permissions
    IF EXISTS (
        SELECT 1
        FROM public.company_role_permissions crp
        WHERE crp.role_id = v_role_id
          AND crp.permission_code = p_perm
          AND crp.is_allowed = true
    ) THEN
        RETURN true;
    END IF;

    -- 4. Kiểm tra trực tiếp khóa trong jsonb permissions (nếu đã cấu hình tường minh True/False -> không bỏ qua False)
    IF v_perms ? p_perm THEN
        RETURN coalesce((v_perms ->> p_perm)::boolean, false);
    END IF;

    -- 5. Fallback tương thích ngược cho role cũ chưa lưu khóa chi tiết mới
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

-- 4. Ngăn chặn hạ quyền vai trò quản trị cuối cùng ngay trên bảng company_roles
CREATE OR REPLACE FUNCTION private.prevent_company_role_escalation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_is_admin_role boolean := false;
    v_other_admin_member_exists boolean := false;
BEGIN
    v_is_admin_role := (NEW.is_company_admin = true OR coalesce((NEW.permissions ->> 'manage_company')::boolean, false) = true);

    IF ((SELECT auth.uid()) IS NOT NULL OR coalesce(nullif(current_setting('request.jwt.claim.role', true), ''), '') IN ('authenticated', 'anon'))
       AND NOT private.is_platform_admin() THEN
        IF TG_OP = 'UPDATE' THEN
            IF NEW.company_id IS DISTINCT FROM OLD.company_id THEN
                RAISE EXCEPTION 'Khong duoc phep thay doi company_id cua vai tro.';
            END IF;
            IF NEW.is_system IS DISTINCT FROM OLD.is_system THEN
                RAISE EXCEPTION 'Khong duoc phep thay doi trang thai vai tro he thong.';
            END IF;

            -- Nếu hạ cờ is_company_admin của 1 vai trò đang được gán cho admin cuối cùng -> chặn
            IF (OLD.is_company_admin = true OR coalesce((OLD.permissions ->> 'manage_company')::boolean, false) = true)
               AND NOT v_is_admin_role THEN
                SELECT EXISTS (
                    SELECT 1
                    FROM public.company_members cm
                    JOIN public.company_roles cr ON cr.id = cm.role_id
                    WHERE cm.company_id = OLD.company_id
                      AND cm.role_id <> OLD.id
                      AND cm.status = 'active'
                      AND (cr.is_company_admin = true OR coalesce((cr.permissions ->> 'manage_company')::boolean, false) = true)
                ) INTO v_other_admin_member_exists;

                IF NOT v_other_admin_member_exists AND EXISTS (
                    SELECT 1 FROM public.company_members cm2
                    WHERE cm2.role_id = OLD.id AND cm2.status = 'active'
                ) THEN
                    RAISE EXCEPTION 'Khong the go quyen Quan tri vien khoi vai tro cua Quan tri vien cuoi cung.';
                END IF;
            END IF;
        END IF;

        IF v_is_admin_role AND NOT private.is_company_admin(NEW.company_id) THEN
            RAISE EXCEPTION 'Chi Quan tri vien doanh nghiep hoac he thong moi duoc tao/sua vai tro Quan tri DN.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

-- 5. Cập nhật RLS policies hỗ trợ đồng bộ các mã quyền chi tiết mới
DROP POLICY IF EXISTS "Company admin or platform admin can update companies" ON public.companies;
CREATE POLICY "Company admin or platform admin can update companies"
    ON public.companies
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.is_company_admin(id)
        OR private.has_company_permission(id, 'company_edit')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.is_company_admin(id)
        OR private.has_company_permission(id, 'company_edit')
    );

DROP POLICY IF EXISTS "Company admin manages roles" ON public.company_roles;
DROP POLICY IF EXISTS "Authorized managers create company roles" ON public.company_roles;
DROP POLICY IF EXISTS "Authorized managers update company roles" ON public.company_roles;
DROP POLICY IF EXISTS "Authorized managers delete company roles" ON public.company_roles;

CREATE POLICY "Authorized managers create company roles"
    ON public.company_roles
    FOR INSERT
    TO authenticated
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_create')
        OR private.has_company_permission(company_id, 'manage_roles')
    );

CREATE POLICY "Authorized managers update company roles"
    ON public.company_roles
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_edit')
        OR private.has_company_permission(company_id, 'manage_roles')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_edit')
        OR private.has_company_permission(company_id, 'manage_roles')
    );

CREATE POLICY "Authorized managers delete company roles"
    ON public.company_roles
    FOR DELETE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'role_delete')
        OR private.has_company_permission(company_id, 'manage_roles')
    );

DROP POLICY IF EXISTS "Company admin manages invitations" ON public.company_invitations;
CREATE POLICY "Company admin manages invitations"
    ON public.company_invitations
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'member_invite')
        OR private.has_company_permission(company_id, 'manage_members')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'member_invite')
        OR private.has_company_permission(company_id, 'manage_members')
    );

DROP POLICY IF EXISTS "Company admin manages members" ON public.company_members;
CREATE POLICY "Company admin manages members"
    ON public.company_members
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'role_assign')
        OR private.has_company_permission(company_id, 'member_suspend')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_members')
        OR private.has_company_permission(company_id, 'role_assign')
        OR private.has_company_permission(company_id, 'member_suspend')
    );

DROP POLICY IF EXISTS "Company doc managers edit doc permissions" ON public.company_document_permissions;
CREATE POLICY "Company doc managers edit doc permissions"
    ON public.company_document_permissions
    FOR ALL
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'doc_share')
        OR private.has_company_permission(company_id, 'manage_documents')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'doc_share')
        OR private.has_company_permission(company_id, 'manage_documents')
    );

DROP POLICY IF EXISTS "Authorized members update company documents" ON public.company_documents;
CREATE POLICY "Authorized members update company documents"
    ON public.company_documents
    FOR UPDATE
    TO authenticated
    USING (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_edit')
        OR private.has_company_permission(company_id, 'doc_share')
        OR private.has_company_permission(company_id, 'doc_delete')
    )
    WITH CHECK (
        private.is_platform_admin()
        OR private.has_company_permission(company_id, 'manage_documents')
        OR private.has_company_permission(company_id, 'doc_edit')
        OR private.has_company_permission(company_id, 'doc_share')
        OR (private.has_company_permission(company_id, 'doc_delete') AND status = 'deleted')
    );

DROP POLICY IF EXISTS "Company admin views company logs" ON public.company_audit_logs;
CREATE POLICY "Company admin views company logs"
    ON public.company_audit_logs
    FOR SELECT
    TO authenticated
    USING (
        private.is_platform_admin()
        OR (
            company_id IS NOT NULL
            AND (
                private.has_company_permission(company_id, 'view_company_logs')
                OR private.has_company_permission(company_id, 'view_company_reports')
            )
        )
    );

COMMIT;
