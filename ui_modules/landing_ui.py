# ui_modules/landing_ui.py
"""
Landing Page Enterprise SaaS cho nền tảng IDPLLM (SmartDoc AI).
Hiển thị tại `/` khi người dùng chưa đăng nhập (không ảnh hưởng Google OAuth PKCE
và vẫn bảo toàn hệ thống xác thực, Workspace cá nhân/doanh nghiệp và Platform Admin).
"""

from html import escape
import streamlit as st

from ui_utils.ui_components import render_svg_icon


def _landing_css() -> str:
    return """
    <style>
    /* Ẩn sidebar và thu gọn chrome mặc định khi hiển thị Landing Page công khai */
    [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] {
        display: none !important;
    }
    [data-testid="stMainBlockContainer"], .main .block-container {
        max-width: 1200px !important;
        padding-top: 1.25rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
    }

    html { scroll-behavior: smooth; }

    .lp-shell {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        color: #0F172A;
    }

    /* A. Header / Navigation */
    .lp-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        padding: 12px 20px;
        background: rgba(255, 255, 255, 0.94);
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        margin-bottom: 28px;
        flex-wrap: wrap;
    }
    .lp-brand {
        display: inline-flex;
        align-items: center;
        gap: 10px;
        text-decoration: none !important;
        color: #0F172A !important;
    }
    .lp-logo-mark {
        width: 36px;
        height: 36px;
        border-radius: 10px;
        background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%);
        color: #FFFFFF;
        font-weight: 800;
        font-size: 16px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
    }
    .lp-brand-title {
        font-size: 15.5px;
        font-weight: 800;
        letter-spacing: -0.02em;
        line-height: 1.15;
    }
    .lp-brand-sub {
        font-size: 11px;
        color: #64748B;
        font-weight: 500;
    }
    .lp-nav-links {
        display: flex;
        align-items: center;
        gap: 22px;
        flex-wrap: wrap;
    }
    .lp-nav-link {
        font-size: 13.5px;
        font-weight: 600;
        color: #475569 !important;
        text-decoration: none !important;
        transition: color 0.15s ease;
    }
    .lp-nav-link:hover { color: #2563EB !important; }
    .lp-nav-actions {
        display: flex;
        align-items: center;
        gap: 10px;
    }
    .lp-btn-ghost {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: 8px 14px;
        border-radius: 9px;
        border: 1px solid #CBD5E1;
        background: #FFFFFF;
        color: #0F172A !important;
        font-size: 13px;
        font-weight: 600;
        text-decoration: none !important;
        transition: all 0.15s ease;
    }
    .lp-btn-ghost:hover {
        background: #F8FAFC;
        border-color: #94A3B8;
    }
    .lp-btn-primary {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: 9px 18px;
        border-radius: 9px;
        border: 1px solid #2563EB;
        background: #2563EB;
        color: #FFFFFF !important;
        font-size: 13px;
        font-weight: 600;
        text-decoration: none !important;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.22);
        transition: all 0.15s ease;
    }
    .lp-btn-primary:hover {
        background: #1D4ED8;
        border-color: #1D4ED8;
        transform: translateY(-1px);
    }

    /* B. Hero Section */
    .lp-hero {
        display: grid;
        grid-template-columns: 1.08fr 0.92fr;
        gap: 32px;
        align-items: center;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 18px;
        padding: 40px 36px;
        box-shadow: 0 8px 24px -8px rgba(15, 23, 42, 0.06);
        margin-bottom: 40px;
    }
    .lp-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 11px;
        border-radius: 999px;
        background: #EFF6FF;
        border: 1px solid #BFDBFE;
        color: #1D4ED8;
        font-size: 11.5px;
        font-weight: 700;
        letter-spacing: 0.03em;
        margin-bottom: 14px;
    }
    .lp-hero-h1 {
        font-size: 36px;
        font-weight: 800;
        line-height: 1.15;
        letter-spacing: -0.03em;
        color: #0F172A;
        margin: 0 0 14px 0;
    }
    .lp-hero-p {
        font-size: 15px;
        line-height: 1.65;
        color: #475569;
        margin: 0 0 22px 0;
    }
    .lp-hero-ctas {
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
        margin-bottom: 20px;
    }
    .lp-hero-note {
        font-size: 12px;
        color: #64748B;
        line-height: 1.5;
    }

    /* Product UI Dashboard Preview Mockup */
    .lp-mockup {
        background: #F8FAFC;
        border: 1px solid #CBD5E1;
        border-radius: 14px;
        padding: 14px;
        box-shadow: 0 10px 28px -10px rgba(15, 23, 42, 0.12);
    }
    .lp-mockup-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding-bottom: 10px;
        border-bottom: 1px solid #E2E8F0;
        margin-bottom: 12px;
    }
    .lp-dots { display: flex; gap: 5px; }
    .lp-dot { width: 8px; height: 8px; border-radius: 50%; background: #CBD5E1; }
    .lp-mock-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
        margin-bottom: 10px;
    }
    .lp-mock-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 10px 12px;
    }
    .lp-mock-k { font-size: 11px; color: #64748B; font-weight: 600; margin-bottom: 4px; }
    .lp-mock-v { font-size: 13.5px; color: #0F172A; font-weight: 700; }
    .lp-mock-pill {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 10.5px;
        font-weight: 600;
        background: #ECFDF5;
        color: #047857;
        border: 1px solid #A7F3D0;
        margin-top: 4px;
    }
    .lp-mock-pill-blue {
        background: #EFF6FF;
        color: #1D4ED8;
        border-color: #BFDBFE;
    }
    .lp-mock-list {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 10px 12px;
        font-size: 12px;
        color: #334155;
    }
    .lp-mock-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 5px 0;
        border-bottom: 1px dashed #E2E8F0;
    }
    .lp-mock-row:last-child { border-bottom: none; }

    /* Shared Section Chrome */
    .lp-section { margin-bottom: 44px; }
    .lp-sec-head {
        text-align: center;
        max-width: 680px;
        margin: 0 auto 24px auto;
    }
    .lp-sec-tag {
        font-size: 11.5px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        color: #2563EB;
        margin-bottom: 6px;
    }
    .lp-sec-title {
        font-size: 26px;
        font-weight: 800;
        color: #0F172A;
        letter-spacing: -0.02em;
        margin: 0 0 8px 0;
    }
    .lp-sec-sub {
        font-size: 14px;
        color: #475569;
        line-height: 1.6;
        margin: 0;
    }

    /* C. Features 4x2 Grid */
    .lp-grid-4 {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 16px;
    }
    .lp-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 18px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
        transition: border-color 0.15s ease, transform 0.15s ease;
    }
    .lp-card:hover {
        border-color: #93C5FD;
        transform: translateY(-2px);
    }
    .lp-icon-box {
        width: 36px;
        height: 36px;
        border-radius: 9px;
        background: #EFF6FF;
        border: 1px solid #BFDBFE;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        margin-bottom: 12px;
    }
    .lp-card-title {
        font-size: 14.5px;
        font-weight: 700;
        color: #0F172A;
        margin: 0 0 6px 0;
    }
    .lp-card-desc {
        font-size: 12.8px;
        line-height: 1.55;
        color: #475569;
        margin: 0 0 10px 0;
    }
    .lp-badge-impl {
        display: inline-block;
        font-size: 10.5px;
        font-weight: 600;
        padding: 2px 8px;
        border-radius: 999px;
        background: #F1F5F9;
        color: #334155;
        border: 1px solid #E2E8F0;
    }

    /* D. Enterprise Solutions */
    .lp-grid-2 {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 20px;
        align-items: stretch;
    }
    .lp-sol-list {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 22px;
    }
    .lp-sol-item {
        display: flex;
        gap: 12px;
        padding: 10px 0;
        border-bottom: 1px solid #F1F5F9;
    }
    .lp-sol-item:last-child { border-bottom: none; padding-bottom: 0; }
    .lp-sol-title { font-size: 14px; font-weight: 700; color: #0F172A; margin-bottom: 3px; }
    .lp-sol-desc { font-size: 12.8px; color: #475569; line-height: 1.5; }

    /* E. How It Works (5 Steps) */
    .lp-steps {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: 12px;
    }
    .lp-step-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 16px 14px;
        position: relative;
    }
    .lp-step-num {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 24px;
        height: 24px;
        border-radius: 999px;
        background: #2563EB;
        color: #FFFFFF;
        font-size: 11.5px;
        font-weight: 700;
        margin-bottom: 10px;
    }

    /* F. Security Section */
    .lp-security-box {
        background: #0F172A;
        color: #F8FAFC;
        border-radius: 16px;
        padding: 32px 28px;
    }
    .lp-sec-card-dark {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 12px;
        padding: 18px;
    }

    /* G. CTA */
    .lp-cta-banner {
        background: linear-gradient(135deg, #EFF6FF 0%, #FFFFFF 100%);
        border: 1px solid #BFDBFE;
        border-radius: 16px;
        padding: 34px 28px;
        text-align: center;
        margin-bottom: 32px;
    }

    /* H. Footer */
    .lp-footer {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 24px;
        display: grid;
        grid-template-columns: 1.4fr 1fr 1fr;
        gap: 24px;
        font-size: 12.8px;
        color: #475569;
    }
    .lp-footer h4 {
        font-size: 13px;
        font-weight: 700;
        color: #0F172A;
        margin: 0 0 10px 0;
    }
    .lp-footer a {
        display: block;
        color: #475569 !important;
        text-decoration: none !important;
        margin-bottom: 6px;
    }
    .lp-footer a:hover { color: #2563EB !important; }

    /* Responsive Tablet & Mobile */
    @media (max-width: 1024px) {
        .lp-hero { grid-template-columns: 1fr; padding: 28px 22px; }
        .lp-grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .lp-steps { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .lp-grid-2 { grid-template-columns: 1fr; }
        .lp-footer { grid-template-columns: 1fr 1fr; }
    }
    @media (max-width: 640px) {
        [data-testid="stMainBlockContainer"], .main .block-container {
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
        }
        .lp-header { padding: 12px 14px; }
        .lp-nav-links { gap: 12px; width: 100%; }
        .lp-hero { padding: 20px 16px; }
        .lp-hero-h1 { font-size: 25px; }
        .lp-grid-4, .lp-steps, .lp-mock-grid, .lp-footer {
            grid-template-columns: 1fr;
        }
    }
    </style>
    """


def render_landing_page() -> None:
    """Hiển thị Landing Page Enterprise SaaS tại `/` khi người dùng chưa đăng nhập."""
    cleaned_css = "\n".join(
        line.lstrip() for line in _landing_css().splitlines() if line.strip()
    )
    st.markdown(cleaned_css, unsafe_allow_html=True)

    features = [
        ("scan", "Intelligent OCR & Text Extraction", "Đọc text layer bằng PyMuPDF và hỗ trợ Tesseract OCR đa trang (cần cài Tesseract/Poppler trên máy chủ).", "Đã triển khai"),
        ("cpu", "AI Document Classification", "Tích hợp pipeline PhoBERT cho văn bản và EfficientNetV2B0 cho ảnh (hoạt động khi có model checkpoint cục bộ).", "Cần nạp model"),
        ("message", "AI Document Q&A / RAG", "Chỉ mục FAISS + Sentence Transformers + LangChain kèm lọc quyền truy cập theo doanh nghiệp phía ứng dụng.", "Cần API Key LLM"),
        ("network", "Knowledge Graph", "Bóc tách thực thể bằng Regex & LLM, trực quan hóa mạng lưới liên kết chéo giữa nhiều tài liệu PDF.", "Đã triển khai"),
        ("file", "Smart Form Extraction", "Trích xuất dữ liệu có cấu trúc JSON cho CCCD/CMND, Hóa đơn, CV qua Groq/OpenRouter API.", "Cần API Key LLM"),
        ("shield", "PII Detection & PDF Redaction", "Phát hiện 8 nhóm thông tin nhạy cảm theo từng vị trí (Regex + OCR), xem trước và xóa lớp text/pixel bằng PyMuPDF.", "Đã triển khai"),
        ("folder", "Document Version Management", "Lưu trữ lịch sử phiên bản không ghi đè, hỗ trợ so sánh, khôi phục và lưu Private Storage cho doanh nghiệp.", "Đã triển khai"),
        ("lock", "Enterprise Access Control", "Quản lý đa doanh nghiệp, phòng ban, vai trò mặc định/tùy chỉnh và phân quyền chi tiết cấp tài liệu.", "Đã triển khai"),
    ]

    feature_cards_html = "".join(
        f'<div class="lp-card">'
        f'<div class="lp-icon-box">{render_svg_icon(icon, 18, "#2563EB")}</div>'
        f'<div class="lp-card-title">{escape(title)}</div>'
        f'<p class="lp-card-desc">{escape(desc)}</p>'
        f'<span class="lp-badge-impl">{escape(badge)}</span>'
        f"</div>"
        for icon, title, desc, badge in features
    )

    html_parts = f"""
    <div class="lp-shell">
        <!-- A. HEADER / NAVIGATION -->
        <header class="lp-header" id="top">
            <a class="lp-brand" href="#top">
                <span class="lp-logo-mark">S</span>
                <div>
                    <div class="lp-brand-title">IDPLLM</div>
                    <div class="lp-brand-sub">SmartDoc AI Platform</div>
                </div>
            </a>
            <nav class="lp-nav-links" aria-label="Điều hướng chính">
                <a class="lp-nav-link" href="#top">Trang chủ</a>
                <a class="lp-nav-link" href="#features">Tính năng</a>
                <a class="lp-nav-link" href="#solutions">Giải pháp</a>
                <a class="lp-nav-link" href="#security">Giới thiệu</a>
            </nav>
            <div class="lp-nav-actions">
                <a class="lp-btn-ghost" href="/login" target="_self">Đăng nhập</a>
                <a class="lp-btn-primary" href="/register" target="_self">Bắt đầu sử dụng</a>
            </div>
        </header>

        <!-- B. HERO SECTION -->
        <section class="lp-hero">
            <div>
                <div class="lp-eyebrow">ENTERPRISE AI DOCUMENT PLATFORM</div>
                <h1 class="lp-hero-h1">Intelligent Document Management Powered by AI</h1>
                <p class="lp-hero-p">
                    Nền tảng IDPLLM giúp cá nhân và doanh nghiệp xử lý PDF thông minh: trích xuất OCR,
                    phân loại tài liệu, hỏi đáp RAG có kiểm soát quyền, phát hiện và che vĩnh viễn thông tin nhạy cảm
                    cùng hệ thống lưu trữ phiên bản tách biệt theo từng tổ chức.
                </p>
                <div class="lp-hero-ctas">
                    <a class="lp-btn-primary" href="/register" target="_self">Bắt đầu ngay →</a>
                    <a class="lp-btn-ghost" href="#features">Khám phá nền tảng</a>
                </div>
                <div class="lp-hero-note">
                    Hỗ trợ cả <strong>Không gian Cá nhân</strong> (dùng ngay các công cụ AI/PDF) và
                    <strong>Không gian Doanh nghiệp</strong> (đăng ký tổ chức, phòng ban &amp; phân quyền nhân viên).
                </div>
            </div>

            <div class="lp-mockup" aria-label="Minh họa giao diện sản phẩm IDPLLM">
                <div class="lp-mockup-bar">
                    <div style="display:flex;align-items:center;gap:8px;">
                        <div class="lp-dots"><span class="lp-dot"></span><span class="lp-dot"></span><span class="lp-dot"></span></div>
                        <span style="font-size:12px;font-weight:700;color:#0F172A;">SmartDoc Workspace</span>
                    </div>
                    <span class="lp-mock-pill lp-mock-pill-blue">Multi-Tenant + Personal</span>
                </div>
                <div class="lp-mock-grid">
                    <div class="lp-mock-card">
                        <div class="lp-mock-k">Xử lý PDF &amp; OCR</div>
                        <div class="lp-mock-v">PyMuPDF + Tesseract</div>
                        <span class="lp-mock-pill">Auto Text / Scan Probe</span>
                    </div>
                    <div class="lp-mock-card">
                        <div class="lp-mock-k">Bảo mật PII Có Lựa chọn</div>
                        <div class="lp-mock-v">8 Nhóm + Xem trước</div>
                        <span class="lp-mock-pill">New Version Safe</span>
                    </div>
                </div>
                <div class="lp-mock-list">
                    <div style="font-weight:700;color:#0F172A;margin-bottom:6px;">Kho Tài liệu &amp; Trạng thái Pipeline</div>
                    <div class="lp-mock-row">
                        <span>Hop_dong_lao_dong_v2.pdf</span>
                        <span class="lp-mock-pill">Hoàn thành · v2</span>
                    </div>
                    <div class="lp-mock-row">
                        <span>Ho_so_khach_hang_redacted.pdf</span>
                        <span class="lp-mock-pill lp-mock-pill-blue">Đã che PII · ACL</span>
                    </div>
                    <div class="lp-mock-row">
                        <span>Chứng từ RAG (FAISS Index)</span>
                        <span style="font-size:11px;color:#475569;font-weight:600;">Cô lập theo quyền</span>
                    </div>
                </div>
            </div>
        </section>

        <!-- C. FEATURES SECTION -->
        <section class="lp-section" id="features">
            <div class="lp-sec-head">
                <div class="lp-sec-tag">TÍNH NĂNG CỐT LÕI</div>
                <h2 class="lp-sec-title">Hệ sinh thái Công cụ AI &amp; Quản trị Tài liệu</h2>
                <p class="lp-sec-sub">
                    Các mô-đun được phát triển trực tiếp trên Python &amp; Streamlit, thể hiện rõ trạng thái sẵn sàng và điều kiện cấu hình thực tế.
                </p>
            </div>
            <div class="lp-grid-4">
                {feature_cards_html}
            </div>
        </section>

        <!-- D. ENTERPRISE SOLUTIONS & E. HOW IT WORKS -->
        <section class="lp-section" id="solutions">
            <div class="lp-sec-head">
                <div class="lp-sec-tag">GIẢI PHÁP DOANH NGHIỆP</div>
                <h2 class="lp-sec-title">Tổ chức Kho Tài liệu Độc lập cho Nhiều Doanh nghiệp</h2>
                <p class="lp-sec-sub">
                    Phù hợp cho cả người dùng cá nhân lẫn doanh nghiệp có nhiều phòng ban và nhân sự cộng tác.
                </p>
            </div>
            <div class="lp-grid-2">
                <div class="lp-sol-list">
                    <div class="lp-sol-item">
                        <div>{render_svg_icon("folder", 18, "#2563EB")}</div>
                        <div>
                            <div class="lp-sol-title">Quản lý tài liệu tập trung &amp; Danh mục</div>
                            <div class="lp-sol-desc">Lưu trữ tệp PDF theo danh mục, loại tài liệu, phòng ban và hỗ trợ tìm kiếm lọc đa tiêu chí.</div>
                        </div>
                    </div>
                    <div class="lp-sol-item">
                        <div>{render_svg_icon("layers", 18, "#2563EB")}</div>
                        <div>
                            <div class="lp-sol-title">Nhiều doanh nghiệp &amp; Phòng ban</div>
                            <div class="lp-sol-desc">Một tài khoản có thể tham gia nhiều doanh nghiệp, chuyển đổi không gian làm việc mà không rò rỉ cache phiên trước.</div>
                        </div>
                    </div>
                    <div class="lp-sol-item">
                        <div>{render_svg_icon("lock", 18, "#2563EB")}</div>
                        <div>
                            <div class="lp-sol-title">Phân quyền nhân viên linh hoạt</div>
                            <div class="lp-sol-desc">Tách biệt vai trò mặc định, vai trò tùy chỉnh theo từng doanh nghiệp và quyền ACL ở mức từng tài liệu.</div>
                        </div>
                    </div>
                </div>
                <div class="lp-sol-list">
                    <div class="lp-sol-item">
                        <div>{render_svg_icon("shield", 18, "#2563EB")}</div>
                        <div>
                            <div class="lp-sol-title">Bảo mật và kiểm soát truy cập</div>
                            <div class="lp-sol-desc">Kiểm tra quyền ở cả tầng giao diện, hàm nghiệp vụ và Supabase Row Level Security trước mọi thao tác.</div>
                        </div>
                    </div>
                    <div class="lp-sol-item">
                        <div>{render_svg_icon("activity", 18, "#2563EB")}</div>
                        <div>
                            <div class="lp-sol-title">Theo dõi lịch sử hoạt động &amp; Xử lý AI</div>
                            <div class="lp-sol-desc">Ghi nhận nhật ký thao tác doanh nghiệp (company_audit_logs), lịch sử phiên bản và trạng thái job AI (chờ, chạy, xong, lỗi, hủy).</div>
                        </div>
                    </div>
                    <div class="lp-sol-item">
                        <div>{render_svg_icon("sparkles", 18, "#2563EB")}</div>
                        <div>
                            <div class="lp-sol-title">Dùng ngay ở Không gian Cá nhân</div>
                            <div class="lp-sol-desc">Người dùng cá nhân sau khi đăng nhập có thể dùng ngay bộ 18 công cụ AI/PDF hiện có mà không cần tạo doanh nghiệp.</div>
                        </div>
                    </div>
                </div>
            </div>
        </section>

        <!-- E. HOW IT WORKS -->
        <section class="lp-section">
            <div class="lp-sec-head">
                <div class="lp-sec-tag">QUY TRÌNH VẬN HÀNH</div>
                <h2 class="lp-sec-title">5 Bước Xử lý Tài liệu Khép kín</h2>
            </div>
            <div class="lp-steps">
                <div class="lp-step-card">
                    <div class="lp-step-num">1</div>
                    <div class="lp-card-title">Upload Document</div>
                    <p class="lp-card-desc">Kiểm tra quyền tải lên, định dạng hợp lệ và chữ ký tệp trước khi tiếp nhận.</p>
                </div>
                <div class="lp-step-card">
                    <div class="lp-step-num">2</div>
                    <div class="lp-card-title">AI Processing</div>
                    <p class="lp-card-desc">Kiểm tra text layer hoặc chạy OCR cho PDF quét, phân loại và theo dõi trạng thái xử lý.</p>
                </div>
                <div class="lp-step-card">
                    <div class="lp-step-num">3</div>
                    <div class="lp-card-title">Data Extraction</div>
                    <p class="lp-card-desc">Trích xuất biểu mẫu JSON, phát hiện thực thể hoặc rà soát 8 nhóm thông tin nhạy cảm.</p>
                </div>
                <div class="lp-step-card">
                    <div class="lp-step-num">4</div>
                    <div class="lp-card-title">Secure Storage</div>
                    <p class="lp-card-desc">Lưu trữ trên Private Storage tách thư mục doanh nghiệp và tạo phiên bản mới không ghi đè.</p>
                </div>
                <div class="lp-step-card">
                    <div class="lp-step-num">5</div>
                    <div class="lp-card-title">Search &amp; Analysis</div>
                    <p class="lp-card-desc">Hỏi đáp FAISS RAG, sơ đồ tri thức và đối chiếu trích dẫn theo phạm vi được cấp quyền.</p>
                </div>
            </div>
        </section>

        <!-- F. SECURITY SECTION -->
        <section class="lp-section" id="security">
            <div class="lp-security-box">
                <div class="lp-sec-head" style="margin-bottom:22px;">
                    <div class="lp-sec-tag" style="color:#93C5FD;">KIẾN TRÚC BẢO MẬT ĐÃ XÁC MINH</div>
                    <h2 class="lp-sec-title" style="color:#FFFFFF;">Thiết kế Bảo mật Đa Tầng cho Doanh nghiệp</h2>
                    <p class="lp-sec-sub" style="color:#CBD5E1;">
                        Tổng hợp các cơ chế bảo mật đã được cài đặt và kiểm thử trong mã nguồn cùng Supabase PostgreSQL.
                    </p>
                </div>
                <div class="lp-grid-4">
                    <div class="lp-sec-card-dark">
                        <div class="lp-card-title" style="color:#FFFFFF;">Role-Based Access Control</div>
                        <p class="lp-card-desc" style="color:#CBD5E1;">33 khóa quyền chi tiết theo 5 nhóm, 7 vai trò mẫu, ghi đè cá nhân (allow/deny có thời hạn) và kiểm tra quyền cấp tài liệu.</p>
                    </div>
                    <div class="lp-sec-card-dark">
                        <div class="lp-card-title" style="color:#FFFFFF;">Organization Data Isolation</div>
                        <p class="lp-card-desc" style="color:#CBD5E1;">Chính sách Supabase RLS kiểm tra thành viên doanh nghiệp và trigger chặn tự leo thang quyền trên user_profiles.</p>
                    </div>
                    <div class="lp-sec-card-dark">
                        <div class="lp-card-title" style="color:#FFFFFF;">Secure Document Storage</div>
                        <p class="lp-card-desc" style="color:#CBD5E1;">Bucket riêng tư tách đường dẫn theo UUID doanh nghiệp, Signed URL ngắn hạn và lưu phiên JWT mã hóa Fernet phía máy chủ.</p>
                    </div>
                    <div class="lp-sec-card-dark">
                        <div class="lp-card-title" style="color:#FFFFFF;">Activity Audit Logs</div>
                        <p class="lp-card-desc" style="color:#CBD5E1;">Ghi vết upload, chỉnh sửa, phân quyền, tải phiên bản, quét/che PII và che dấu thông tin nhạy cảm trước khi lưu nhật ký.</p>
                    </div>
                </div>
            </div>
        </section>

        <!-- G. CALL TO ACTION -->
        <section class="lp-cta-banner">
            <h2 class="lp-sec-title" style="margin-bottom:8px;">Sẵn sàng trải nghiệm IDPLLM cho Cá nhân hoặc Doanh nghiệp?</h2>
            <p class="lp-sec-sub" style="max-width:600px;margin:0 auto 20px auto;">
                Đăng ký tài khoản mới hoặc đăng nhập bằng Email / Google để bắt đầu xử lý và bảo mật tài liệu ngay.
            </p>
            <div class="lp-hero-ctas" style="justify-content:center;margin-bottom:0;">
                <a class="lp-btn-primary" href="/register" target="_self">Tạo tài khoản miễn phí</a>
                <a class="lp-btn-ghost" href="/login" target="_self">Đăng nhập hệ thống</a>
            </div>
        </section>

        <!-- H. FOOTER -->
        <footer class="lp-footer">
            <div>
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
                    <span class="lp-logo-mark" style="width:28px;height:28px;font-size:13px;">S</span>
                    <strong style="color:#0F172A;font-size:14.5px;">IDPLLM (SmartDoc AI)</strong>
                </div>
                <p style="margin:0;line-height:1.6;">
                    Nền tảng quản lý, phân tích và bảo mật tài liệu tích hợp AI xây dựng trên Python, Streamlit và Supabase.
                </p>
            </div>
            <div>
                <h4>Điều hướng nhanh</h4>
                <a href="#top">Trang chủ</a>
                <a href="#features">Tính năng</a>
                <a href="#solutions">Giải pháp doanh nghiệp</a>
                <a href="/login" target="_self">Đăng nhập</a>
                <a href="/register" target="_self">Đăng ký tài khoản</a>
            </div>
            <div>
                <h4>Bảo mật &amp; Hỗ trợ</h4>
                <a href="#security">Kiến trúc bảo mật &amp; Phân quyền</a>
                <a href="/forgot-password" target="_self">Khôi phục mật khẩu</a>
                <a href="/feedback" target="_self">Kênh phản hồi trong ứng dụng</a>
                <span style="display:block;color:#64748B;margin-top:6px;">Liên hệ hỗ trợ qua mục Gửi phản hồi sau khi đăng nhập.</span>
            </div>
        </footer>
    </div>
    """
    # Nén HTML thành chuỗi phẳng không thụt dòng để CommonMark không bao giờ tách thành code block
    cleaned_html = " ".join(
        line.strip()
        for line in html_parts.splitlines()
        if line.strip() and not line.strip().startswith("<!--")
    )
    st.markdown(cleaned_html, unsafe_allow_html=True)
