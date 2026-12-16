-- ============================================================================
-- IDPLLM (SmartDoc AI) - Company Deregistration / Cancellation Approval Flow
-- File: sql/013_company_cancellation_requests.sql
--
-- MỤC TIÊU:
--   1. Bổ sung các cột theo dõi yêu cầu hủy đăng ký doanh nghiệp trên public.companies:
--        - cancel_request_status ('none' | 'pending' | 'approved' | 'rejected')
--        - cancel_request_reason
--        - cancel_requested_at / cancel_requested_by
--        - cancel_reviewed_at / cancel_reviewed_by / cancel_review_note
--   2. Bảo vệ các cột này trong trigger private.guard_company_sensitive_fields()
--      để người dùng thường không thể tự phê duyệt hủy hoặc giả mạo qua REST API.
-- ============================================================================

BEGIN;

ALTER TABLE public.companies
    ADD COLUMN IF NOT EXISTS cancel_request_status text NOT NULL DEFAULT 'none',
    ADD COLUMN IF NOT EXISTS cancel_request_reason text NULL,
    ADD COLUMN IF NOT EXISTS cancel_requested_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS cancel_requested_by uuid NULL REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cancel_reviewed_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS cancel_reviewed_by uuid NULL REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cancel_review_note text NULL;

ALTER TABLE public.companies
    DROP CONSTRAINT IF EXISTS chk_companies_cancel_request_status;
ALTER TABLE public.companies
    ADD CONSTRAINT chk_companies_cancel_request_status
    CHECK (cancel_request_status IN ('none', 'pending', 'approved', 'rejected'));

CREATE INDEX IF NOT EXISTS idx_companies_cancel_request_status
    ON public.companies (cancel_request_status);

-- Cập nhật trigger bảo vệ trường nhạy cảm trên public.companies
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
           OR COALESCE(NEW.status, 'pending') <> 'pending'
           OR COALESCE(NEW.cancel_request_status, 'none') <> 'none'
           OR NEW.cancel_requested_at IS NOT NULL
           OR NEW.cancel_requested_by IS NOT NULL
           OR NEW.cancel_reviewed_at IS NOT NULL
           OR NEW.cancel_reviewed_by IS NOT NULL THEN
            RAISE EXCEPTION 'Chi Platform Admin hoac he thong moi co quyen kich hoat doanh nghiep hoac thay doi trang thai huy.'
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
           OR NEW.created_by IS DISTINCT FROM OLD.created_by
           OR NEW.cancel_request_status IS DISTINCT FROM OLD.cancel_request_status
           OR NEW.cancel_request_reason IS DISTINCT FROM OLD.cancel_request_reason
           OR NEW.cancel_requested_at IS DISTINCT FROM OLD.cancel_requested_at
           OR NEW.cancel_requested_by IS DISTINCT FROM OLD.cancel_requested_by
           OR NEW.cancel_reviewed_at IS DISTINCT FROM OLD.cancel_reviewed_at
           OR NEW.cancel_reviewed_by IS DISTINCT FROM OLD.cancel_reviewed_by
           OR NEW.cancel_review_note IS DISTINCT FROM OLD.cancel_review_note THEN
            RAISE EXCEPTION 'Chi Platform Admin hoac he thong moi co quyen thay doi trang thai, gioi han thanh vien, yeu cau huy hoac quyen Enterprise.'
                USING ERRCODE = '42501';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

COMMIT;
