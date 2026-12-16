-- ============================================================================
-- IDPLLM (SmartDoc AI) - Nhiệm vụ 9: Chặn tự leo thang quyền trên public.user_profiles
-- Bảo vệ role và is_active khỏi bị user thường / Admin DN tự sửa qua PostgREST JWT
-- ============================================================================

CREATE OR REPLACE FUNCTION private.guard_user_profile_sensitive_columns()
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
    -- Chỉ bỏ qua khi là kết nối SQL quản trị thuần (không mang role/JWT người dùng) hoặc service_role hoặc Platform Admin thực sự
    IF v_auth_role = 'service_role'
       OR (v_auth_uid IS NULL AND v_role_setting NOT IN ('authenticated', 'anon'))
       OR private.is_platform_admin() THEN
        RETURN NEW;
    END IF;

    IF NEW.role IS DISTINCT FROM OLD.role
       OR NEW.is_active IS DISTINCT FROM OLD.is_active
       OR NEW.email IS DISTINCT FROM OLD.email THEN
        RAISE EXCEPTION 'Khong co quyen thay doi role, trang thai khoa hoac email.'
            USING ERRCODE = '42501';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_guard_user_profile_sensitive_columns ON public.user_profiles;
CREATE TRIGGER trg_guard_user_profile_sensitive_columns
    BEFORE UPDATE ON public.user_profiles
    FOR EACH ROW
    EXECUTE FUNCTION private.guard_user_profile_sensitive_columns();
