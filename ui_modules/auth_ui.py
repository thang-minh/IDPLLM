# ui_modules/auth_ui.py
"""
Giao diện Đăng nhập / Đăng ký bằng Email & Google OAuth cho SmartDoc AI.
Tương thích đồng bộ với Design System Stripe/Linear hiện tại của ứng dụng.
"""

import hashlib
import time
from html import escape
from typing import Any, Dict, Optional, Tuple
import streamlit as st

from logic.security_service import is_platform_admin, validate_jwt_claims
from logic.session_security import (
    SESSION_TTL_SECONDS as _SESSION_TTL_SECONDS,
    compute_client_binding_hash,
    create_server_session,
    get_existing_pkce_challenge,
    get_server_session,
    pop_pkce_verifier,
    revoke_server_session,
    store_pkce_verifier,
    touch_server_session,
)
from logic.supabase_service import (
    build_google_oauth_url,
    exchange_pkce_code,
    generate_pkce_pair,
    get_auth_provider_settings,
    get_supabase_config,
    is_supabase_configured,
    refresh_auth_session,
    request_password_reset,
    sign_in_with_email,
    sign_out,
    sign_up_with_email,
    verify_access_token,
)

GOOGLE_SVG = (
    '<svg width="18" height="18" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" style="flex-shrink: 0;">'
    '<path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17z"/>'
    '<path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24z"/>'
    '<path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14z"/>'
    '<path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96z"/>'
    '</svg>'
)


def _session_cookie_name(require_admin: bool = False) -> str:
    return "smartdoc_admin_sid" if require_admin else "smartdoc_user_sid"


def _get_client_binding_hash(require_admin: bool = False) -> str:
    ua = ""
    try:
        headers = st.context.headers
        ua = str(headers.get("User-Agent") or headers.get("user-agent") or "")
    except Exception:
        pass
    scope = "admin" if require_admin else "user"
    return compute_client_binding_hash(ua, scope)


def _read_browser_cookie(name: str) -> Optional[str]:
    try:
        cookies = st.context.cookies
        val = cookies.get(name)
        return str(val) if val else None
    except Exception:
        return None


def set_auth_session(session_data: Dict[str, Any], require_admin: bool = False) -> None:
    """Lưu phiên đăng nhập vào st.session_state và lưu token đã mã hóa trên máy chủ."""
    access_token = session_data.get("access_token") or ""
    refresh_token = session_data.get("refresh_token")

    st.session_state["auth_access_token"] = access_token
    st.session_state["auth_refresh_token"] = refresh_token
    st.session_state["auth_user"] = session_data.get("user")
    st.session_state["auth_profile"] = session_data.get("profile")
    st.session_state["auth_last_verified_at"] = time.time()
    st.session_state["_last_tracked_feature"] = None

    old_sid = st.session_state.get("auth_session_id")
    if old_sid:
        revoke_server_session(old_sid)

    sid = create_server_session(
        access_token=access_token,
        refresh_token=refresh_token,
        require_admin=require_admin,
        client_hash=_get_client_binding_hash(require_admin=require_admin),
    )
    st.session_state["auth_session_id"] = sid
    st.session_state["_pending_cookie_set"] = (_session_cookie_name(require_admin), sid)
    st.session_state.pop("_pending_cookie_clear", None)
    st.session_state.pop("_oauth_hash_scrubbed", None)


def restore_session_from_cookie(require_admin: bool = False) -> bool:
    """
    Khôi phục và tái kiểm tra phiên đăng nhập (chống phiên hết hạn / tài khoản bị khóa / thu hồi phiên).
    Đọc cookie sid qua st.context.cookies nên giữ nguyên đúng URL endpoint hiện tại khi F5.
    """
    cookie_name = _session_cookie_name(require_admin)
    client_hash = _get_client_binding_hash(require_admin=require_admin)

    if is_authenticated():
        sid = st.session_state.get("auth_session_id")
        if sid and get_server_session(sid, require_admin=require_admin, client_hash=client_hash) is None:
            clear_auth_session(require_admin=require_admin)
            return False

        token = st.session_state.get("auth_access_token") or ""
        refresh_token = st.session_state.get("auth_refresh_token")
        last_verified = float(st.session_state.get("auth_last_verified_at") or 0)
        _, needs_refresh, _ = validate_jwt_claims(token, leeway_seconds=45)

        if needs_refresh or (time.time() - last_verified) > 60:
            ok, _, refreshed = (
                refresh_auth_session(refresh_token)
                if (needs_refresh and refresh_token)
                else verify_access_token(token, refresh_token)
            )
            if not ok or not refreshed:
                clear_auth_session(require_admin=require_admin)
                return False

            profile = refreshed.get("profile") or {}
            if not profile.get("is_active", True) or (require_admin and not is_platform_admin(profile)):
                clear_auth_session(require_admin=require_admin)
                return False

            st.session_state["auth_access_token"] = refreshed.get("access_token")
            st.session_state["auth_refresh_token"] = refreshed.get("refresh_token")
            st.session_state["auth_user"] = refreshed.get("user")
            st.session_state["auth_profile"] = profile
            st.session_state["auth_last_verified_at"] = time.time()
            if sid:
                touch_server_session(sid, refreshed.get("access_token"), refreshed.get("refresh_token"))
        return True

    sid = _read_browser_cookie(cookie_name)
    if not sid:
        return False

    entry = get_server_session(sid, require_admin=require_admin, client_hash=client_hash)
    if not entry:
        st.session_state["_pending_cookie_clear"] = cookie_name
        return False

    access_token = entry.get("access_token") or ""
    refresh_token = entry.get("refresh_token")
    _, needs_refresh, _ = validate_jwt_claims(access_token, leeway_seconds=45)

    if needs_refresh and refresh_token:
        ok, _, session_data = refresh_auth_session(refresh_token)
    else:
        ok, _, session_data = verify_access_token(access_token, refresh_token)

    if not ok or not session_data:
        revoke_server_session(sid)
        st.session_state["_pending_cookie_clear"] = cookie_name
        return False

    profile = session_data.get("profile") or {}
    if not profile.get("is_active", True):
        revoke_server_session(sid)
        st.session_state["_pending_cookie_clear"] = cookie_name
        return False

    if require_admin and not is_platform_admin(profile):
        revoke_server_session(sid)
        st.session_state["_pending_cookie_clear"] = cookie_name
        return False

    touch_server_session(sid, session_data.get("access_token"), session_data.get("refresh_token"))
    st.session_state["auth_access_token"] = session_data.get("access_token")
    st.session_state["auth_refresh_token"] = session_data.get("refresh_token")
    st.session_state["auth_user"] = session_data.get("user")
    st.session_state["auth_profile"] = profile
    st.session_state["auth_session_id"] = sid
    st.session_state["auth_last_verified_at"] = time.time()
    return True


def _embed_hidden_iframe_script(script_body: str) -> None:
    """Chạy JS đồng bộ cookie/URL qua st.iframe (thay thế st.components.v1.html đã deprecated)."""
    html_doc = (
        "<!DOCTYPE html><html><head><style>"
        "html,body{margin:0;padding:0;overflow:hidden;background:transparent;}"
        "</style></head><body>"
        f"<script>{script_body}</script>"
        "</body></html>"
    )
    if hasattr(st, "iframe"):
        st.iframe(html_doc, width=1, height=1)
    else:
        st.html(html_doc)


def sync_auth_cookie(require_admin: bool = False) -> None:
    """Đồng bộ cookie phiên đăng nhập sang trình duyệt (và xóa #access_token thừa nếu có)."""
    cookie_name = _session_cookie_name(require_admin)
    sid = st.session_state.get("auth_session_id")
    pending = st.session_state.pop("_pending_cookie_set", None)
    current_cookie = _read_browser_cookie(cookie_name)

    if pending:
        target_name, target_sid = pending
    elif sid and current_cookie != sid:
        target_name, target_sid = cookie_name, sid
    else:
        return

    _embed_hidden_iframe_script(
        f"""
        (function() {{
            const cookieStr = "{target_name}={target_sid}; path=/; max-age={_SESSION_TTL_SECONDS}; SameSite=Lax";
            try {{
                const win = window.top || window.parent;
                const secure = win.location.protocol === "https:" ? "; Secure" : "";
                win.document.cookie = cookieStr + secure;
                if (win.location.hash && win.location.hash.includes("access_token=")) {{
                    win.history.replaceState(null, "", win.location.pathname + win.location.search);
                }}
            }} catch (e) {{
                try {{ document.cookie = cookieStr; }} catch (e2) {{}}
            }}
        }})();
        """
    )


def _flush_pending_cookie_clear() -> None:
    cookie_name = st.session_state.pop("_pending_cookie_clear", None)
    if not cookie_name:
        return
    _embed_hidden_iframe_script(
        f"""
        (function() {{
            const clearStr = "{cookie_name}=; path=/; max-age=0; SameSite=Lax";
            try {{
                const win = window.top || window.parent;
                win.document.cookie = clearStr;
            }} catch (e) {{
                try {{ document.cookie = clearStr; }} catch (e2) {{}}
            }}
        }})();
        """
    )


def clear_auth_session(require_admin: bool = False) -> None:
    """Xóa sạch phiên đăng nhập trên server, thu hồi token Supabase và xóa cookie trình duyệt."""
    cookie_name = _session_cookie_name(require_admin)
    sid = st.session_state.get("auth_session_id") or _read_browser_cookie(cookie_name)
    revoke_server_session(sid)

    token = st.session_state.get("auth_access_token")
    sign_out(token)
    for key in [
        "auth_access_token",
        "auth_refresh_token",
        "auth_user",
        "auth_profile",
        "auth_session_id",
        "auth_last_verified_at",
        "active_company_id",
        "active_company_membership",
        "_pending_company_invitations",
        "_pending_cookie_set",
        "_oauth_hash_scrubbed",
        "_last_tracked_feature",
    ]:
        st.session_state.pop(key, None)
    st.session_state["_pending_cookie_clear"] = cookie_name


def is_authenticated() -> bool:
    return bool(st.session_state.get("auth_user") and st.session_state.get("auth_access_token"))


def scrub_oauth_url_hash() -> None:
    """Xóa sạch #access_token=... khỏi thanh địa chỉ trình duyệt sau khi đã đăng nhập thành công."""
    if st.session_state.get("_oauth_hash_scrubbed"):
        return
    st.session_state["_oauth_hash_scrubbed"] = True
    _embed_hidden_iframe_script(
        """
        (function() {
            try {
                const win = window.top || window.parent;
                if (win.location.hash && win.location.hash.includes("access_token=")) {
                    win.history.replaceState(null, "", win.location.pathname + win.location.search);
                }
            } catch (e) {}
        })();
        """
    )


def _get_client_pkce_key(require_admin: bool = False) -> str:
    """Tạo khóa định danh trình duyệt ổn định giữa trước và sau khi Google OAuth chuyển hướng."""
    scope = "admin" if require_admin else "user"
    ua = ""
    host = ""
    try:
        headers = st.context.headers
        ua = str(headers.get("User-Agent") or headers.get("user-agent") or "")
        host = str(headers.get("Host") or headers.get("host") or "")
    except Exception:
        pass
    raw = f"{scope}|{host}|{ua}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _get_or_create_pkce_challenge(require_admin: bool = False) -> Tuple[str, str]:
    """Lấy hoặc tạo mới cặp PKCE (verifier, challenge) được mã hóa cho trình duyệt hiện tại."""
    client_key = _get_client_pkce_key(require_admin=require_admin)
    existing = get_existing_pkce_challenge(client_key)
    if existing:
        return existing["verifier"], existing["challenge"]

    verifier, challenge = generate_pkce_pair()
    store_pkce_verifier(client_key, verifier, challenge)
    return verifier, challenge


def _pop_pkce_verifier(require_admin: bool = False) -> Optional[str]:
    """Lấy một lần code_verifier đã mã hóa khi Google OAuth trả về ?code=..."""
    client_key = _get_client_pkce_key(require_admin=require_admin)
    return pop_pkce_verifier(client_key)


def handle_oauth_callback(require_admin: bool = False) -> Optional[str]:
    """
    Xử lý callback khi Google OAuth chuyển hướng trở về Streamlit qua OAuth 2.0 PKCE (?code=...).
    Không nhận access_token qua URL query parameter.
    """
    params = st.query_params

    # Kiểm tra lỗi trả về từ OAuth provider
    oauth_error = params.get("oauth_error") or params.get("error_description") or params.get("error")
    if oauth_error:
        st.query_params.clear()
        return f"Đăng nhập Google không thành công: {oauth_error}"

    auth_code = params.get("code")
    if auth_code:
        st.query_params.clear()
        verifier = _pop_pkce_verifier(require_admin=require_admin)
        if not verifier:
            return "Phiên xác thực Google đã hết hạn hoặc bị làm mới. Vui lòng bấm 'Tiếp tục với Google' lại một lần nữa."

        ok, msg, session_data = exchange_pkce_code(auth_code, verifier)
        if not ok or not session_data:
            return msg

        if require_admin:
            profile = session_data.get("profile") or {}
            if not is_platform_admin(profile):
                sign_out(session_data.get("access_token"))
                return "Tài khoản Google này không có quyền Quản trị viên (Admin)."

        set_auth_session(session_data, require_admin=require_admin)
        st.rerun()

    return None


@st.cache_data(ttl=120, show_spinner=False)
def _check_google_provider_enabled() -> Optional[bool]:
    settings = get_auth_provider_settings()
    external = settings.get("external") if isinstance(settings, dict) else None
    if isinstance(external, dict) and "google" in external:
        return bool(external["google"])
    return None


def render_auth_page(
    require_admin: bool = False,
    redirect_to: Optional[str] = None,
    default_tab: str = "login",
    show_back_to_landing: bool = False,
) -> None:
    """
    Hiển thị trang Đăng nhập / Đăng ký chuẩn Enterprise SaaS.
    - require_admin=False: Dùng cho app người dùng chính (Email + Google + Đăng ký).
    - require_admin=True: Dùng cho Admin Console tách biệt (chỉ đăng nhập tài khoản Admin).
    - default_tab: 'login' | 'register' | 'forgot' để mở đúng tab theo URL (/login, /register, /forgot-password).
    - show_back_to_landing: Hiển thị liên kết quay lại Landing Page (/).
    """
    _flush_pending_cookie_clear()
    oauth_err = handle_oauth_callback(require_admin=require_admin)

    cfg = get_supabase_config()
    target_redirect = redirect_to or (cfg["admin_app_base_url"] if require_admin else cfg["app_base_url"])

    # Ẩn sidebar trên cổng xác thực người dùng public để giao diện Auth cân đối toàn màn hình
    hide_sidebar_css = (
        ""
        if require_admin
        else """
        [data-testid="stSidebar"],
        [data-testid="stSidebarCollapsedControl"] {
            display: none !important;
        }
        """
    )

    # CSS riêng tinh gọn cho màn hình Auth
    st.markdown(
        "<style>\n"
        + hide_sidebar_css
        + """
        .auth-brand-wrap {
            text-align: center;
            margin-top: 1.25rem;
            margin-bottom: 1.5rem;
        }
        .auth-back-link {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 13px;
            font-weight: 600;
            color: #475569 !important;
            text-decoration: none !important;
            padding: 6px 12px;
            border-radius: 8px;
            border: 1px solid #E2E8F0;
            background: #FFFFFF;
            margin-bottom: 14px;
            transition: all 0.15s ease;
        }
        .auth-back-link:hover {
            color: #0F172A !important;
            border-color: #CBD5E1;
            background: #F8FAFC;
        }
        .auth-logo-box {
            width: 46px;
            height: 46px;
            border-radius: 12px;
            background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%);
            color: #FFFFFF;
            font-weight: 800;
            font-size: 22px;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 8px 20px -4px rgba(37, 99, 235, 0.35);
            margin-bottom: 12px;
        }
        .auth-google-btn {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            width: 100%;
            padding: 10px 16px;
            background-color: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-radius: 8px;
            color: #0F172A !important;
            font-weight: 600;
            font-size: 14px;
            text-decoration: none !important;
            transition: all 0.15s ease;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
            box-sizing: border-box;
        }
        .auth-google-btn:hover {
            background-color: #F8FAFC;
            border-color: #94A3B8;
            box-shadow: 0 3px 8px rgba(15, 23, 42, 0.08);
        }
        .auth-divider {
            display: flex;
            align-items: center;
            gap: 12px;
            margin: 18px 0;
            color: #94A3B8;
            font-size: 12px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }
        .auth-divider::before, .auth-divider::after {
            content: "";
            flex: 1;
            height: 1px;
            background-color: #E2E8F0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    _, center_col, _ = st.columns([1, 1.35, 1])

    with center_col:
        title_text = "SmartDoc AI – Admin Console" if require_admin else "SmartDoc AI Platform"
        subtitle_text = (
            "Cổng quản trị tách biệt dành cho Quản trị viên hệ thống"
            if require_admin
            else "Đăng nhập để sử dụng hệ sinh thái xử lý tài liệu thông minh"
        )
        badge_html = (
            '<span class="badge-soft-indigo" style="margin-bottom: 8px;">ADMIN ACCESS ONLY</span>'
            if require_admin
            else '<span class="badge-soft-neutral" style="margin-bottom: 8px;">ENTERPRISE AI SAAS</span>'
        )

        back_link_html = (
            '<a class="auth-back-link" href="/" target="_self">← Quay lại Trang giới thiệu</a><br/>'
            if (show_back_to_landing and not require_admin)
            else ""
        )
        brand_header_html = (
            '<div class="auth-brand-wrap">'
            f'{back_link_html}'
            '<div class="auth-logo-box">S</div><br/>'
            f'{badge_html}'
            f'<h2 style="margin: 6px 0 4px 0; font-size: 24px; font-weight: 800; color: #0F172A;">{title_text}</h2>'
            f'<p style="margin: 0; font-size: 13.5px; color: #64748B;">{subtitle_text}</p>'
            '</div>'
        )
        st.markdown(brand_header_html, unsafe_allow_html=True)

        if not is_supabase_configured():
            st.error("Chưa cấu hình SUPABASE_URL và SUPABASE_PUBLISHABLE_KEY trong file .env.")
            return

        if oauth_err:
            st.error(oauth_err)

        with st.container(border=True):
            # Nút đăng nhập Google OAuth (luồng PKCE chuẩn trả ?code=...)
            google_enabled = _check_google_provider_enabled()
            _, pkce_challenge = _get_or_create_pkce_challenge(require_admin=require_admin)
            google_url = build_google_oauth_url(
                redirect_to=target_redirect,
                code_challenge=pkce_challenge,
            )

            google_btn_html = (
                f'<a class="auth-google-btn" href="{escape(google_url)}" target="_top">'
                f'{GOOGLE_SVG}'
                f'<span>Tiếp tục với Google</span>'
                f'</a>'
            )
            st.markdown(google_btn_html, unsafe_allow_html=True)

            if google_enabled is False:
                st.caption(
                    "⚠️ Google Provider hiện đang tắt trên Supabase Dashboard. "
                    "Hãy vào **Authentication → Providers → Google** để bật và thêm Redirect URL "
                    f"`{target_redirect}`."
                )

            st.markdown('<div class="auth-divider">hoặc dùng email</div>', unsafe_allow_html=True)

            if require_admin:
                _render_login_form(require_admin=True)
            else:
                _tab_labels = ["Đăng nhập", "Đăng ký tài khoản", "Quên mật khẩu"]
                _tab_map = {
                    "login": "Đăng nhập",
                    "register": "Đăng ký tài khoản",
                    "forgot": "Quên mật khẩu",
                }
                _selected_tab = _tab_map.get((default_tab or "login").strip().lower(), "Đăng nhập")
                try:
                    tab_login, tab_signup, tab_forgot = st.tabs(_tab_labels, default=_selected_tab)
                except TypeError:
                    tab_login, tab_signup, tab_forgot = st.tabs(_tab_labels)
                with tab_login:
                    _render_login_form(require_admin=False)
                with tab_signup:
                    _render_signup_form(redirect_to=target_redirect)
                with tab_forgot:
                    _render_forgot_password_form(redirect_to=target_redirect)

        st.markdown(
            """
            <p style="text-align: center; font-size: 12px; color: #94A3B8; margin-top: 14px;">
                Xác thực an toàn qua Supabase Auth (Email & Google OAuth 2.0)
            </p>
            """,
            unsafe_allow_html=True,
        )


def _render_login_form(require_admin: bool = False) -> None:
    with st.form("smartdoc_login_form", clear_on_submit=False):
        email = st.text_input("Email", placeholder="ban@congty.com", key="login_email_input")
        password = st.text_input("Mật khẩu", type="password", placeholder="••••••••", key="login_pw_input")
        submit = st.form_submit_button(
            "Đăng nhập Quản trị" if require_admin else "Đăng nhập",
            type="primary",
            use_container_width=True,
        )

    if submit:
        if not email.strip() or not password:
            st.warning("Vui lòng nhập đầy đủ Email và Mật khẩu.")
            return

        with st.spinner("Đang xác thực tài khoản..."):
            ok, msg, session_data = sign_in_with_email(email, password)

        if not ok or not session_data:
            st.error(msg)
            return

        if require_admin:
            profile = session_data.get("profile") or {}
            if profile.get("role") != "admin":
                sign_out(session_data.get("access_token"))
                st.error("Tài khoản này không có quyền Quản trị viên (Admin).")
                return

        set_auth_session(session_data, require_admin=require_admin)
        st.success(msg)
        st.rerun()


def _render_signup_form(redirect_to: Optional[str] = None) -> None:
    with st.form("smartdoc_signup_form", clear_on_submit=False):
        full_name = st.text_input("Họ và tên", placeholder="Nguyễn Văn A", key="signup_name_input")
        email = st.text_input("Email", placeholder="ban@congty.com", key="signup_email_input")
        password = st.text_input("Mật khẩu (tối thiểu 6 ký tự)", type="password", placeholder="••••••••", key="signup_pw_input")
        confirm_password = st.text_input("Xác nhận mật khẩu", type="password", placeholder="••••••••", key="signup_pw2_input")
        submit = st.form_submit_button("Tạo tài khoản mới", type="primary", use_container_width=True)

    if submit:
        if not email.strip() or not password:
            st.warning("Vui lòng nhập đầy đủ Email và Mật khẩu.")
            return
        if len(password) < 6:
            st.warning("Mật khẩu cần có ít nhất 6 ký tự.")
            return
        if password != confirm_password:
            st.warning("Mật khẩu xác nhận không khớp.")
            return

        with st.spinner("Đang tạo tài khoản trên Supabase..."):
            ok, msg, session_data = sign_up_with_email(
                email=email,
                password=password,
                full_name=full_name,
                redirect_to=redirect_to,
            )

        if not ok:
            st.error(msg)
            return

        if session_data:
            set_auth_session(session_data, require_admin=False)
            st.success(msg)
            st.rerun()
        else:
            st.success(msg)


def _render_forgot_password_form(redirect_to: Optional[str] = None) -> None:
    with st.form("smartdoc_forgot_password_form", clear_on_submit=False):
        email = st.text_input("Email đã đăng ký", placeholder="ban@congty.com", key="forgot_pw_email_input")
        submit = st.form_submit_button("Gửi liên kết khôi phục mật khẩu", use_container_width=True)
    if submit:
        with st.spinner("Đang gửi yêu cầu khôi phục mật khẩu..."):
            ok, msg = request_password_reset(email, redirect_to=redirect_to)
        st.success(msg) if ok else st.error(msg)


def render_sidebar_user_card() -> None:
    """Hiển thị thẻ tài khoản đang đăng nhập và nút Đăng xuất trong Sidebar."""
    user = st.session_state.get("auth_user") or {}
    profile = st.session_state.get("auth_profile") or {}
    email = profile.get("email") or user.get("email") or "Unknown"
    full_name = profile.get("full_name") or email.split("@")[0]
    provider = (profile.get("auth_provider") or "email").lower()
    role = (profile.get("role") or "user").lower()
    avatar_url = profile.get("avatar_url")

    initial = escape((full_name[:1] or "U").upper())
    provider_label = "Google" if provider == "google" else "Email"
    role_badge = (
        '<span class="badge-soft-indigo" style="font-size: 10px; padding: 2px 7px;">Admin</span>'
        if role == "admin"
        else '<span class="badge-soft-neutral" style="font-size: 10px; padding: 2px 7px;">User</span>'
    )

    if avatar_url:
        avatar_html = (
            f'<img src="{escape(avatar_url)}" '
            'style="width: 34px; height: 34px; border-radius: 50%; object-fit: cover; border: 1px solid #E2E8F0; flex-shrink: 0;" />'
        )
    else:
        avatar_html = (
            '<div style="width: 34px; height: 34px; border-radius: 50%; background: #EFF6FF; color: #2563EB; '
            'font-weight: 700; font-size: 14px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; border: 1px solid #BFDBFE;">'
            f'{initial}</div>'
        )

    card_html = (
        '<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 10px 12px; margin-bottom: 10px;">'
        '<div style="display: flex; align-items: center; gap: 10px;">'
        f'{avatar_html}'
        '<div style="min-width: 0; flex: 1;">'
        f'<div style="font-size: 13px; font-weight: 700; color: #0F172A; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">{escape(full_name)}</div>'
        f'<div style="font-size: 11.5px; color: #64748B; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">{escape(email)}</div>'
        '</div></div>'
        '<div style="display: flex; align-items: center; gap: 6px; margin-top: 8px;">'
        f'{role_badge}'
        f'<span class="badge-soft-neutral" style="font-size: 10px; padding: 2px 7px;">{provider_label}</span>'
        '</div></div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)

    if role == "admin":
        cfg = get_supabase_config()
        admin_url = cfg["admin_app_base_url"]
        admin_link_html = (
            f'<a href="{escape(admin_url)}" target="_blank" style="'
            'display: block; text-align: center; padding: 7px 10px; margin-bottom: 8px; '
            'background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; border-radius: 8px; '
            'font-size: 12.5px; font-weight: 600; text-decoration: none;">'
            'Mở Admin Dashboard ↗</a>'
        )
        st.markdown(admin_link_html, unsafe_allow_html=True)

    if st.button("Đăng xuất", key="sidebar_logout_btn", use_container_width=True):
        clear_auth_session()
        st.rerun()
