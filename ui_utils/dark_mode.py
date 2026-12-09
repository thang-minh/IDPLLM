# # ui_utils/dark_mode.py
# import streamlit as st

# SAAS_LIGHT_CSS = """
# <style>
# @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

# /* =========================================================
#    1. DESIGN TOKENS — DOCUMENT STUDIO (INK, PAPER & SCAN BLUE)
#    ========================================================= */
# :root {
#     color-scheme: light !important;
#     --sd-bg: #F6F8FA;
#     --sd-surface: #FFFFFF;
#     --sd-subtle: #F1F5F9;
#     --sd-border: #E2E8F0;
#     --sd-border-strong: #CBD5E1;
#     --sd-ink: #0F172A;
#     --sd-ink-secondary: #475569;
#     --sd-ink-muted: #64748B;
#     --sd-accent: #2563EB;
#     --sd-accent-hover: #1D4ED8;
#     --sd-accent-soft: #EFF6FF;
#     --sd-accent-border: #BFDBFE;
#     --sd-success: #059669;
#     --sd-success-soft: #ECFDF5;
#     --sd-warning: #D97706;
#     --sd-warning-soft: #FFFBEB;
#     --sd-danger: #DC2626;
#     --sd-danger-soft: #FEF2F2;
#     --sd-radius-sm: 8px;
#     --sd-radius-md: 12px;
#     --sd-radius-lg: 16px;
#     --sd-shadow-xs: 0 1px 2px rgba(15, 23, 42, 0.04);
#     --sd-shadow-sm: 0 2px 6px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.03);
#     --sd-shadow-md: 0 8px 24px -6px rgba(15, 23, 42, 0.08), 0 2px 6px rgba(15, 23, 42, 0.04);
# }

# html, body, .stApp {
#     font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
#     background-color: var(--sd-bg) !important;
#     color: var(--sd-ink-secondary) !important;
#     -webkit-font-smoothing: antialiased;
#     -moz-osx-font-smoothing: grayscale;
# }

# code, pre, .stCodeBlock, .sd-mono {
#     font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace !important;
#     font-variant-numeric: tabular-nums;
# }

# /* Main App Container — Comfortable desktop max-width & balanced rhythm */
# .stApp, [data-testid="stAppViewContainer"], [data-testid="stAppViewContainer"] > .main {
#     background-color: var(--sd-bg) !important;
#     color: var(--sd-ink-secondary) !important;
# }

# [data-testid="stMainBlockContainer"],
# .main .block-container {
#     max-width: 1240px !important;
#     padding-top: 2rem !important;
#     padding-bottom: 3.5rem !important;
#     padding-left: 2.25rem !important;
#     padding-right: 2.25rem !important;
# }

# @media (max-width: 768px) {
#     [data-testid="stMainBlockContainer"],
#     .main .block-container {
#         padding-top: 1.25rem !important;
#         padding-left: 1rem !important;
#         padding-right: 1rem !important;
#     }
# }

# /* Headings — Clean hierarchy WITHOUT !important so dark surfaces keep white text */
# h1, h2, h3, h4, h5, h6 {
#     font-family: 'Plus Jakarta Sans', sans-serif !important;
#     color: var(--sd-ink);
#     font-weight: 700;
#     letter-spacing: -0.022em;
#     line-height: 1.28;
# }

# p, li {
#     line-height: 1.6;
# }

# /* Guaranteed high-contrast text inside dark hero / banner blocks */
# .sd-dark-surface {
#     background: linear-gradient(135deg, #0F172A 0%, #1E293B 62%, #1E3A8A 100%) !important;
#     color: #FFFFFF !important;
# }
# .sd-dark-surface h1,
# .sd-dark-surface h2,
# .sd-dark-surface h3,
# .sd-dark-surface h4,
# .sd-dark-surface strong {
#     color: #FFFFFF !important;
# }
# .sd-dark-surface p,
# .sd-dark-surface span,
# .sd-dark-surface div {
#     color: #CBD5E1;
# }

# /* =========================================================
#    2. HEADER, TOOLBAR & SIDEBAR TOGGLE CONTROLS
#    ========================================================= */
# header[data-testid="stHeader"], header {
#     background-color: transparent !important;
#     z-index: 1000 !important;
# }

# #MainMenu, footer, .stDeployButton, [data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] {
#     visibility: hidden !important;
#     display: none !important;
# }

# [data-testid="stExpandSidebarButton"],
# button[aria-label="Expand sidebar"],
# [data-testid="stSidebarCollapsedControl"],
# [data-testid="collapsedControl"] {
#     background-color: var(--sd-surface) !important;
#     border: 1px solid var(--sd-border-strong) !important;
#     border-radius: 8px !important;
#     color: var(--sd-accent) !important;
#     box-shadow: var(--sd-shadow-sm) !important;
#     transition: all 0.16s ease !important;
# }

# [data-testid="stExpandSidebarButton"]:hover,
# button[aria-label="Expand sidebar"]:hover,
# [data-testid="stSidebarCollapsedControl"]:hover {
#     background-color: var(--sd-accent-soft) !important;
#     border-color: var(--sd-accent) !important;
# }

# [data-testid="stExpandSidebarButton"] svg,
# button[aria-label="Expand sidebar"] svg,
# [data-testid="stSidebarCollapsedControl"] svg {
#     fill: var(--sd-accent) !important;
#     stroke: var(--sd-accent) !important;
#     color: var(--sd-accent) !important;
# }

# /* =========================================================
#    3. SIDEBAR — CLEAN WORKSPACE NAVIGATION
#    ========================================================= */
# [data-testid="stSidebar"] {
#     background-color: var(--sd-surface) !important;
#     border-right: 1px solid var(--sd-border) !important;
#     min-width: 268px !important;
#     max-width: 282px !important;
# }

# [data-testid="stSidebar"] > div:first-child {
#     padding-top: 1.15rem !important;
#     padding-left: 0.9rem !important;
#     padding-right: 0.9rem !important;
# }

# [data-testid="stSidebar"] label {
#     color: var(--sd-ink-secondary) !important;
#     font-weight: 600 !important;
#     font-size: 12.5px !important;
# }

# /* Sidebar Navigation Buttons (clean flat list items with active blue bar) */
# [data-testid="stSidebar"] .stButton > button {
#     justify-content: flex-start !important;
#     text-align: left !important;
#     padding: 0.46rem 0.72rem !important;
#     font-size: 13.5px !important;
#     font-weight: 500 !important;
#     border-radius: 8px !important;
#     border: 1px solid transparent !important;
#     background-color: transparent !important;
#     color: var(--sd-ink-secondary) !important;
#     box-shadow: none !important;
#     min-height: 36px !important;
#     transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease !important;
# }

# [data-testid="stSidebar"] .stButton > button:hover {
#     background-color: var(--sd-subtle) !important;
#     color: var(--sd-ink) !important;
#     transform: none !important;
# }

# [data-testid="stSidebar"] .stButton > button[kind="primary"] {
#     background-color: var(--sd-accent-soft) !important;
#     color: var(--sd-accent) !important;
#     border: 1px solid var(--sd-accent-border) !important;
#     font-weight: 700 !important;
#     box-shadow: inset 3px 0 0 0 var(--sd-accent) !important;
# }

# [data-testid="stSidebar"] .stButton > button[kind="primary"] * {
#     color: var(--sd-accent) !important;
# }

# [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
#     background-color: #DBEAFE !important;
# }

# /* Sidebar Group Headings */
# .sd-nav-group-label {
#     font-size: 11px;
#     font-weight: 700;
#     color: #64748B;
#     letter-spacing: 0.04em;
#     text-transform: uppercase;
#     margin: 12px 0 4px 6px;
# }

# /* Sidebar Expanders (compact, subtle) */
# [data-testid="stSidebar"] [data-testid="stExpander"] {
#     border: 1px solid var(--sd-border) !important;
#     border-radius: 10px !important;
#     background-color: #FAFBFC !important;
#     margin-bottom: 6px !important;
# }

# [data-testid="stSidebar"] [data-testid="stExpander"] summary {
#     padding: 0.45rem 0.75rem !important;
#     font-size: 13px !important;
#     font-weight: 600 !important;
#     color: var(--sd-ink) !important;
# }

# /* Sidebar Radio Styling (for Admin Console & legacy views) */
# [data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label {
#     padding: 8px 12px !important;
#     border-radius: 8px !important;
#     margin-bottom: 2px !important;
#     cursor: pointer !important;
#     transition: background-color 0.15s ease !important;
# }

# [data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label:hover {
#     background-color: var(--sd-subtle) !important;
# }

# [data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) {
#     background-color: var(--sd-accent-soft) !important;
# }

# [data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) p {
#     color: var(--sd-accent) !important;
#     font-weight: 700 !important;
# }

# /* =========================================================
#    4. BUTTONS (MAIN CONTENT AREA)
#    ========================================================= */
# .main .stButton > button,
# .main .stDownloadButton > button,
# [data-testid="stMain"] .stButton > button,
# [data-testid="stMain"] .stDownloadButton > button {
#     border-radius: var(--sd-radius-sm) !important;
#     font-weight: 600 !important;
#     font-size: 13.5px !important;
#     padding: 0.52rem 1.15rem !important;
#     min-height: 40px !important;
#     border: 1px solid var(--sd-border-strong) !important;
#     background-color: var(--sd-surface) !important;
#     color: var(--sd-ink) !important;
#     box-shadow: var(--sd-shadow-xs) !important;
#     cursor: pointer !important;
#     transition: background-color 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease !important;
# }

# .main .stButton > button:hover,
# .main .stDownloadButton > button:hover,
# [data-testid="stMain"] .stButton > button:hover,
# [data-testid="stMain"] .stDownloadButton > button:hover {
#     background-color: var(--sd-bg) !important;
#     border-color: #94A3B8 !important;
#     box-shadow: var(--sd-shadow-sm) !important;
# }

# .main .stButton > button:focus-visible,
# [data-testid="stMain"] .stButton > button:focus-visible {
#     outline: 2px solid var(--sd-accent) !important;
#     outline-offset: 2px !important;
# }

# /* Primary CTA — Crisp Scan Blue */
# .main .stButton > button[kind="primary"],
# .main .stFormSubmitButton > button[kind="primary"],
# [data-testid="stMain"] .stButton > button[kind="primary"],
# [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"] {
#     background-color: var(--sd-accent) !important;
#     border: 1px solid var(--sd-accent) !important;
#     color: #FFFFFF !important;
#     box-shadow: 0 2px 6px rgba(37, 99, 235, 0.24) !important;
# }

# .main .stButton > button[kind="primary"]:hover,
# .main .stFormSubmitButton > button[kind="primary"]:hover,
# [data-testid="stMain"] .stButton > button[kind="primary"]:hover,
# [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"]:hover {
#     background-color: var(--sd-accent-hover) !important;
#     border-color: var(--sd-accent-hover) !important;
#     box-shadow: 0 4px 12px rgba(37, 99, 235, 0.30) !important;
#     transform: translateY(-1px) !important;
# }

# .main .stButton > button[kind="primary"] *,
# .main .stFormSubmitButton > button[kind="primary"] *,
# [data-testid="stMain"] .stButton > button[kind="primary"] *,
# [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"] * {
#     color: #FFFFFF !important;
# }

# /* =========================================================
#    5. CARDS, CONTAINERS, TABS & EXPANDERS
#    ========================================================= */
# [data-testid="stVerticalBlockBorderWrapper"] {
#     background-color: var(--sd-surface) !important;
#     border: 1px solid var(--sd-border) !important;
#     border-radius: var(--sd-radius-md) !important;
#     box-shadow: var(--sd-shadow-xs) !important;
# }

# [data-testid="stMetric"] {
#     background-color: var(--sd-surface) !important;
#     border: 1px solid var(--sd-border) !important;
#     border-radius: var(--sd-radius-md) !important;
#     padding: 1rem 1.2rem !important;
#     box-shadow: var(--sd-shadow-xs) !important;
# }

# [data-testid="stMetricLabel"] p {
#     font-size: 12px !important;
#     font-weight: 600 !important;
#     color: var(--sd-ink-muted) !important;
# }

# [data-testid="stMetricValue"] {
#     font-size: 24px !important;
#     font-weight: 800 !important;
#     letter-spacing: -0.025em !important;
#     color: var(--sd-ink) !important;
#     font-variant-numeric: tabular-nums !important;
# }

# /* Tabs — Clean Precision Underline Tabs */
# div[data-baseweb="tab-list"] {
#     gap: 6px !important;
#     border-bottom: 1px solid var(--sd-border) !important;
#     margin-bottom: 1rem !important;
# }

# div[data-baseweb="tab-list"] button {
#     border-radius: 8px 8px 0 0 !important;
#     padding: 0.55rem 1rem !important;
#     font-weight: 600 !important;
#     font-size: 13.5px !important;
#     color: var(--sd-ink-muted) !important;
#     background-color: transparent !important;
#     transition: color 0.15s ease, background-color 0.15s ease !important;
# }

# div[data-baseweb="tab-list"] button:hover {
#     color: var(--sd-ink) !important;
#     background-color: var(--sd-subtle) !important;
# }

# div[data-baseweb="tab-list"] button[aria-selected="true"] {
#     color: var(--sd-accent) !important;
#     background-color: var(--sd-accent-soft) !important;
# }

# div[data-baseweb="tab-highlight"] {
#     background-color: var(--sd-accent) !important;
#     height: 2.5px !important;
# }

# /* Main Content Expanders */
# [data-testid="stMain"] [data-testid="stExpander"] {
#     background-color: var(--sd-surface) !important;
#     border: 1px solid var(--sd-border) !important;
#     border-radius: var(--sd-radius-md) !important;
#     box-shadow: var(--sd-shadow-xs) !important;
# }

# /* =========================================================
#    6. FILE UPLOADER & FORM INPUTS
#    ========================================================= */
# [data-testid="stFileUploader"] {
#     background-color: var(--sd-surface) !important;
#     border: 1.5px dashed #CBD5E1 !important;
#     border-radius: var(--sd-radius-md) !important;
#     padding: 1.35rem 1.5rem !important;
#     transition: border-color 0.18s ease, background-color 0.18s ease, box-shadow 0.18s ease !important;
# }

# [data-testid="stFileUploader"]:hover {
#     border-color: var(--sd-accent) !important;
#     background-color: #FAFCFF !important;
#     box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.07) !important;
# }

# [data-testid="stFileUploader"] section {
#     background-color: transparent !important;
# }

# [data-testid="stFileUploader"] section button {
#     background-color: var(--sd-surface) !important;
#     color: var(--sd-ink) !important;
#     border: 1px solid var(--sd-border-strong) !important;
#     border-radius: 8px !important;
#     font-weight: 600 !important;
#     font-size: 13px !important;
#     padding: 0.4rem 0.95rem !important;
# }

# [data-testid="stFileUploader"] section button:hover {
#     border-color: var(--sd-accent) !important;
#     color: var(--sd-accent) !important;
#     background-color: var(--sd-accent-soft) !important;
# }

# [data-testid="stFileUploader"] small,
# [data-testid="stFileUploader"] span {
#     color: var(--sd-ink-muted) !important;
# }

# /* Selectbox & Dropdowns */
# div[data-baseweb="select"] > div {
#     background-color: var(--sd-surface) !important;
#     border: 1px solid var(--sd-border-strong) !important;
#     border-radius: var(--sd-radius-sm) !important;
#     color: var(--sd-ink) !important;
#     min-height: 40px !important;
# }

# div[data-baseweb="select"] > div:hover {
#     border-color: #94A3B8 !important;
# }

# div[data-baseweb="select"] > div:focus-within {
#     border-color: var(--sd-accent) !important;
#     box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12) !important;
# }

# div[data-baseweb="select"] * {
#     color: var(--sd-ink) !important;
#     background-color: transparent !important;
# }

# div[data-baseweb="popover"],
# div[data-baseweb="popover"] > div,
# ul[data-baseweb="menu"] {
#     background-color: var(--sd-surface) !important;
#     border: 1px solid var(--sd-border) !important;
#     border-radius: 10px !important;
#     box-shadow: var(--sd-shadow-md) !important;
# }

# li[data-baseweb="menu-item"] {
#     background-color: var(--sd-surface) !important;
#     color: var(--sd-ink) !important;
#     font-size: 13.5px !important;
#     font-weight: 500 !important;
#     padding: 8px 14px !important;
# }

# li[data-baseweb="menu-item"]:hover,
# li[data-baseweb="menu-item"][aria-selected="true"] {
#     background-color: var(--sd-accent-soft) !important;
#     color: var(--sd-accent) !important;
# }

# /* Text Inputs & Textareas */
# .stTextInput input,
# .stTextArea textarea,
# .stNumberInput input {
#     background-color: var(--sd-surface) !important;
#     color: var(--sd-ink) !important;
#     border: 1px solid var(--sd-border-strong) !important;
#     border-radius: var(--sd-radius-sm) !important;
#     font-size: 14px !important;
# }

# .stTextInput input:focus,
# .stTextArea textarea:focus,
# .stNumberInput input:focus {
#     border-color: var(--sd-accent) !important;
#     box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12) !important;
# }

# /* =========================================================
#    7. SEMANTIC ALERTS (PRESERVING INFO / SUCCESS / WARN / ERROR)
#    ========================================================= */
# [data-testid="stAlert"] {
#     border-radius: 10px !important;
#     font-size: 13.5px !important;
# }

# /* =========================================================
#    8. SOFT STATUS BADGES (WCAG AA 4.5:1 CONTRAST)
#    ========================================================= */
# .badge-soft-success,
# .badge-soft-warning,
# .badge-soft-danger,
# .badge-soft-info,
# .badge-soft-indigo,
# .badge-soft-neutral {
#     display: inline-flex;
#     align-items: center;
#     gap: 5px;
#     padding: 3px 10px;
#     border-radius: 9999px;
#     font-size: 12px;
#     font-weight: 600;
#     line-height: 1.4;
#     white-space: nowrap;
# }

# .badge-soft-success {
#     background-color: #ECFDF5;
#     color: #047857;
#     border: 1px solid #A7F3D0;
# }

# .badge-soft-warning {
#     background-color: #FFFBEB;
#     color: #B45309;
#     border: 1px solid #FDE68A;
# }

# .badge-soft-danger {
#     background-color: #FEF2F2;
#     color: #B91C1C;
#     border: 1px solid #FECACA;
# }

# .badge-soft-info,
# .badge-soft-indigo {
#     background-color: #EFF6FF;
#     color: #1D4ED8;
#     border: 1px solid #BFDBFE;
# }

# .badge-soft-neutral {
#     background-color: #F1F5F9;
#     color: #334155;
#     border: 1px solid #E2E8F0;
# }

# /* Backward-compatible aliases for any legacy .saas-badge classes */
# .saas-badge {
#     display: inline-flex;
#     align-items: center;
#     gap: 5px;
#     padding: 3px 10px;
#     border-radius: 9999px;
#     font-size: 12px;
#     font-weight: 600;
#     line-height: 1.4;
# }
# .saas-badge-indigo { background-color: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; }
# .saas-badge-success { background-color: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; }
# .saas-badge-warning { background-color: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }
# .saas-badge-danger { background-color: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; }

# /* Dark-surface translucent status pills */
# .sd-dark-pill {
#     display: inline-flex;
#     align-items: center;
#     gap: 6px;
#     padding: 4px 11px;
#     border-radius: 9999px;
#     font-size: 12px;
#     font-weight: 600;
#     background: rgba(255, 255, 255, 0.10);
#     border: 1px solid rgba(255, 255, 255, 0.18);
#     color: #F1F5F9 !important;
# }

# .sd-dot-ok {
#     width: 7px; height: 7px; border-radius: 50%; background: #34D399; display: inline-block;
# }
# .sd-dot-warn {
#     width: 7px; height: 7px; border-radius: 50%; background: #FBBF24; display: inline-block;
# }
# .sd-dot-err {
#     width: 7px; height: 7px; border-radius: 50%; background: #F87171; display: inline-block;
# }

# /* =========================================================
#    9. HORIZONTAL PIPELINE STEPPER
#    ========================================================= */
# .pipeline-step-bar {
#     display: flex;
#     flex-wrap: wrap;
#     align-items: center;
#     gap: 10px 14px;
#     background: var(--sd-surface);
#     border: 1px solid var(--sd-border);
#     border-radius: var(--sd-radius-md);
#     padding: 12px 18px;
#     margin-bottom: 1.35rem;
#     box-shadow: var(--sd-shadow-xs);
# }

# .pipeline-step {
#     display: inline-flex;
#     align-items: center;
#     gap: 8px;
#     font-size: 13.5px;
#     font-weight: 600;
#     color: #94A3B8;
# }

# .pipeline-step-num {
#     width: 22px;
#     height: 22px;
#     border-radius: 9999px;
#     display: inline-flex;
#     align-items: center;
#     justify-content: center;
#     font-size: 11.5px;
#     font-weight: 700;
#     background: #F1F5F9;
#     color: #64748B;
#     border: 1px solid #E2E8F0;
# }

# .pipeline-step.active {
#     color: var(--sd-accent);
# }

# .pipeline-step.active .pipeline-step-num {
#     background: var(--sd-accent);
#     color: #FFFFFF;
#     border-color: var(--sd-accent);
#     box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.16);
# }

# .pipeline-step.completed {
#     color: #047857;
# }

# .pipeline-step.completed .pipeline-step-num {
#     background: #ECFDF5;
#     color: #059669;
#     border-color: #A7F3D0;
# }

# .pipeline-separator {
#     flex: 0 0 24px;
#     height: 1.5px;
#     background: #E2E8F0;
#     display: inline-block;
# }

# /* =========================================================
#    10. REDUCED MOTION ACCESSIBILITY
#    ========================================================= */
# @media (prefers-reduced-motion: reduce) {
#     *, *::before, *::after {
#         transition-duration: 0.01ms !important;
#         animation-duration: 0.01ms !important;
#     }
# }
# </style>
# """


# def manage_dark_mode():
#     st.markdown(SAAS_LIGHT_CSS, unsafe_allow_html=True)
# ui_utils/dark_mode.py
import streamlit as st

SAAS_LIGHT_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

/* =========================================================
   1. DESIGN TOKENS — DOCUMENT STUDIO (INK, PAPER & SCAN BLUE)
   ========================================================= */
:root {
    color-scheme: light !important;
    --sd-bg: #F6F8FA;
    --sd-surface: #FFFFFF;
    --sd-subtle: #F1F5F9;
    --sd-border: #E2E8F0;
    --sd-border-strong: #CBD5E1;
    --sd-ink: #0F172A;
    --sd-ink-secondary: #475569;
    --sd-ink-muted: #64748B;
    --sd-accent: #2563EB;
    --sd-accent-hover: #1D4ED8;
    --sd-accent-soft: #EFF6FF;
    --sd-accent-border: #BFDBFE;
    --sd-success: #059669;
    --sd-success-soft: #ECFDF5;
    --sd-warning: #D97706;
    --sd-warning-soft: #FFFBEB;
    --sd-danger: #DC2626;
    --sd-danger-soft: #FEF2F2;
    --sd-radius-sm: 8px;
    --sd-radius-md: 12px;
    --sd-radius-lg: 16px;
    --sd-shadow-xs: 0 1px 2px rgba(15, 23, 42, 0.04);
    --sd-shadow-sm: 0 2px 6px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.03);
    --sd-shadow-md: 0 8px 24px -6px rgba(15, 23, 42, 0.08), 0 2px 6px rgba(15, 23, 42, 0.04);
}

html, body, .stApp {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    background-color: var(--sd-bg) !important;
    color: var(--sd-ink-secondary) !important;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
}

code, pre, .stCodeBlock, .sd-mono {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace !important;
    font-variant-numeric: tabular-nums;
}

/* Main App Container — Comfortable desktop max-width & balanced rhythm */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stAppViewContainer"] > .main {
    background-color: var(--sd-bg) !important;
    color: var(--sd-ink-secondary) !important;
}

[data-testid="stMainBlockContainer"],
.main .block-container {
    max-width: 1240px !important;
    padding-top: 2rem !important;
    padding-bottom: 3.5rem !important;
    padding-left: 2.25rem !important;
    padding-right: 2.25rem !important;
}

@media (max-width: 768px) {
    [data-testid="stMainBlockContainer"],
    .main .block-container {
        padding-top: 1.25rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
    }
}

/* Headings — Clean hierarchy WITHOUT !important so dark surfaces keep white text */
h1, h2, h3, h4, h5, h6 {
    font-family: 'Plus Jakarta Sans', sans-serif !important;
    color: var(--sd-ink);
    font-weight: 700;
    letter-spacing: -0.022em;
    line-height: 1.28;
}

p, li {
    line-height: 1.6;
}

/* Guaranteed high-contrast text inside dark hero / banner blocks */
.sd-dark-surface {
    background: linear-gradient(135deg, #0F172A 0%, #1E293B 62%, #1E3A8A 100%) !important;
    color: #FFFFFF !important;
}
.sd-dark-surface h1,
.sd-dark-surface h2,
.sd-dark-surface h3,
.sd-dark-surface h4,
.sd-dark-surface strong {
    color: #FFFFFF !important;
}
.sd-dark-surface p,
.sd-dark-surface span,
.sd-dark-surface div {
    color: #CBD5E1;
}

/* =========================================================
   2. HEADER, TOOLBAR & SIDEBAR TOGGLE CONTROLS
   ========================================================= */
header[data-testid="stHeader"], header {
    background-color: transparent !important;
    z-index: 1000 !important;
}

#MainMenu, footer, .stDeployButton, [data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] {
    visibility: hidden !important;
    display: none !important;
}

[data-testid="stExpandSidebarButton"],
button[aria-label="Expand sidebar"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    background-color: var(--sd-surface) !important;
    border: 1px solid var(--sd-border-strong) !important;
    border-radius: 8px !important;
    color: var(--sd-accent) !important;
    box-shadow: var(--sd-shadow-sm) !important;
    transition: all 0.16s ease !important;
}

[data-testid="stExpandSidebarButton"]:hover,
button[aria-label="Expand sidebar"]:hover,
[data-testid="stSidebarCollapsedControl"]:hover {
    background-color: var(--sd-accent-soft) !important;
    border-color: var(--sd-accent) !important;
}

[data-testid="stExpandSidebarButton"] svg,
button[aria-label="Expand sidebar"] svg,
[data-testid="stSidebarCollapsedControl"] svg {
    fill: var(--sd-accent) !important;
    stroke: var(--sd-accent) !important;
    color: var(--sd-accent) !important;
}

/* =========================================================
   3. SIDEBAR — CLEAN WORKSPACE NAVIGATION
   ========================================================= */
[data-testid="stSidebar"] {
    background-color: var(--sd-surface) !important;
    border-right: 1px solid var(--sd-border) !important;
    min-width: 268px !important;
    max-width: 282px !important;
}

[data-testid="stSidebar"] > div:first-child {
    padding-top: 1.15rem !important;
    padding-left: 0.9rem !important;
    padding-right: 0.9rem !important;
}

[data-testid="stSidebar"] label {
    color: var(--sd-ink-secondary) !important;
    font-weight: 600 !important;
    font-size: 12.5px !important;
}

/* Sidebar Navigation Buttons (clean flat list items with active blue bar) */
[data-testid="stSidebar"] .stButton > button {
    justify-content: flex-start !important;
    text-align: left !important;
    padding: 0.46rem 0.72rem !important;
    font-size: 13.5px !important;
    font-weight: 500 !important;
    border-radius: 8px !important;
    border: 1px solid transparent !important;
    background-color: transparent !important;
    color: var(--sd-ink-secondary) !important;
    box-shadow: none !important;
    min-height: 36px !important;
    transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease !important;
}

[data-testid="stSidebar"] .stButton > button:hover {
    background-color: var(--sd-subtle) !important;
    color: var(--sd-ink) !important;
    transform: none !important;
}

[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background-color: var(--sd-accent-soft) !important;
    color: var(--sd-accent) !important;
    border: 1px solid var(--sd-accent-border) !important;
    font-weight: 700 !important;
    box-shadow: inset 3px 0 0 0 var(--sd-accent) !important;
}

[data-testid="stSidebar"] .stButton > button[kind="primary"] * {
    color: var(--sd-accent) !important;
}

[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
    background-color: #DBEAFE !important;
}

/* Sidebar Group Headings */
.sd-nav-group-label {
    font-size: 11px;
    font-weight: 700;
    color: #64748B;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    margin: 12px 0 4px 6px;
}

/* Sidebar Expanders (compact, subtle) */
[data-testid="stSidebar"] [data-testid="stExpander"] {
    border: 1px solid var(--sd-border) !important;
    border-radius: 10px !important;
    background-color: #FAFBFC !important;
    margin-bottom: 6px !important;
}

[data-testid="stSidebar"] [data-testid="stExpander"] summary {
    padding: 0.45rem 0.75rem !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    color: var(--sd-ink) !important;
}

/* Sidebar Radio Styling (for Admin Console & legacy views) */
[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label {
    padding: 8px 12px !important;
    border-radius: 8px !important;
    margin-bottom: 2px !important;
    cursor: pointer !important;
    transition: background-color 0.15s ease !important;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label:hover {
    background-color: var(--sd-subtle) !important;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) {
    background-color: var(--sd-accent-soft) !important;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) p {
    color: var(--sd-accent) !important;
    font-weight: 700 !important;
}

/* =========================================================
   4. BUTTONS (MAIN CONTENT AREA)
   ========================================================= */
.main .stButton > button,
.main .stDownloadButton > button,
[data-testid="stMain"] .stButton > button,
[data-testid="stMain"] .stDownloadButton > button {
    border-radius: var(--sd-radius-sm) !important;
    font-weight: 600 !important;
    font-size: 13.5px !important;
    padding: 0.52rem 1.15rem !important;
    min-height: 40px !important;
    border: 1px solid var(--sd-border-strong) !important;
    background-color: var(--sd-surface) !important;
    color: var(--sd-ink) !important;
    box-shadow: var(--sd-shadow-xs) !important;
    cursor: pointer !important;
    transition: background-color 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease !important;
}

.main .stButton > button:hover,
.main .stDownloadButton > button:hover,
[data-testid="stMain"] .stButton > button:hover,
[data-testid="stMain"] .stDownloadButton > button:hover {
    background-color: var(--sd-bg) !important;
    border-color: #94A3B8 !important;
    box-shadow: var(--sd-shadow-sm) !important;
}

.main .stButton > button:focus-visible,
[data-testid="stMain"] .stButton > button:focus-visible {
    outline: 2px solid var(--sd-accent) !important;
    outline-offset: 2px !important;
}

/* Primary CTA — Crisp Scan Blue */
.main .stButton > button[kind="primary"],
.main .stFormSubmitButton > button[kind="primary"],
[data-testid="stMain"] .stButton > button[kind="primary"],
[data-testid="stMain"] .stFormSubmitButton > button[kind="primary"] {
    background-color: var(--sd-accent) !important;
    border: 1px solid var(--sd-accent) !important;
    color: #FFFFFF !important;
    box-shadow: 0 2px 6px rgba(37, 99, 235, 0.24) !important;
}

.main .stButton > button[kind="primary"]:hover,
.main .stFormSubmitButton > button[kind="primary"]:hover,
[data-testid="stMain"] .stButton > button[kind="primary"]:hover,
[data-testid="stMain"] .stFormSubmitButton > button[kind="primary"]:hover {
    background-color: var(--sd-accent-hover) !important;
    border-color: var(--sd-accent-hover) !important;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.30) !important;
    transform: translateY(-1px) !important;
}

.main .stButton > button[kind="primary"] *,
.main .stFormSubmitButton > button[kind="primary"] *,
[data-testid="stMain"] .stButton > button[kind="primary"] *,
[data-testid="stMain"] .stFormSubmitButton > button[kind="primary"] * {
    color: #FFFFFF !important;
}

/* =========================================================
   5. CARDS, CONTAINERS, TABS & EXPANDERS
   ========================================================= */
/* Layout wrappers are not cards. Do not apply border, background or shadow
   to stVerticalBlockBorderWrapper: Streamlit uses it for ordinary layout too.
   Explicit st.container(border=True) keeps its native card border. */

[data-testid="stMetric"] {
    background-color: var(--sd-surface) !important;
    border: 1px solid var(--sd-border) !important;
    border-radius: var(--sd-radius-md) !important;
    padding: 1rem 1.2rem !important;
    box-shadow: var(--sd-shadow-xs) !important;
}

[data-testid="stMetricLabel"] p {
    font-size: 12px !important;
    font-weight: 600 !important;
    color: var(--sd-ink-muted) !important;
}

[data-testid="stMetricValue"] {
    font-size: 24px !important;
    font-weight: 800 !important;
    letter-spacing: -0.025em !important;
    color: var(--sd-ink) !important;
    font-variant-numeric: tabular-nums !important;
}

/* Tabs — Clean Precision Underline Tabs */
div[data-baseweb="tab-list"] {
    gap: 6px !important;
    border-bottom: 1px solid var(--sd-border) !important;
    margin-bottom: 1rem !important;
}

div[data-baseweb="tab-list"] button {
    border-radius: 8px 8px 0 0 !important;
    padding: 0.55rem 1rem !important;
    font-weight: 600 !important;
    font-size: 13.5px !important;
    color: var(--sd-ink-muted) !important;
    background-color: transparent !important;
    transition: color 0.15s ease, background-color 0.15s ease !important;
}

div[data-baseweb="tab-list"] button:hover {
    color: var(--sd-ink) !important;
    background-color: var(--sd-subtle) !important;
}

div[data-baseweb="tab-list"] button[aria-selected="true"] {
    color: var(--sd-accent) !important;
    background-color: var(--sd-accent-soft) !important;
}

div[data-baseweb="tab-highlight"] {
    background-color: var(--sd-accent) !important;
    height: 2.5px !important;
}

/* Main Content Expanders */
[data-testid="stMain"] [data-testid="stExpander"] {
    background-color: var(--sd-surface) !important;
    border: 1px solid var(--sd-border) !important;
    border-radius: var(--sd-radius-md) !important;
    box-shadow: var(--sd-shadow-xs) !important;
}

/* =========================================================
   6. FILE UPLOADER & FORM INPUTS
   ========================================================= */
[data-testid="stFileUploader"] {
    background-color: var(--sd-surface) !important;
    border: 1.5px dashed #CBD5E1 !important;
    border-radius: var(--sd-radius-md) !important;
    padding: 1.35rem 1.5rem !important;
    transition: border-color 0.18s ease, background-color 0.18s ease, box-shadow 0.18s ease !important;
}

[data-testid="stFileUploader"]:hover {
    border-color: var(--sd-accent) !important;
    background-color: #FAFCFF !important;
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.07) !important;
}

[data-testid="stFileUploader"] section {
    background-color: transparent !important;
}

[data-testid="stFileUploader"] section button {
    background-color: var(--sd-surface) !important;
    color: var(--sd-ink) !important;
    border: 1px solid var(--sd-border-strong) !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
    padding: 0.4rem 0.95rem !important;
}

[data-testid="stFileUploader"] section button:hover {
    border-color: var(--sd-accent) !important;
    color: var(--sd-accent) !important;
    background-color: var(--sd-accent-soft) !important;
}

[data-testid="stFileUploader"] small,
[data-testid="stFileUploader"] span {
    color: var(--sd-ink-muted) !important;
}

/* Selectbox & Dropdowns */
div[data-baseweb="select"] > div {
    background-color: var(--sd-surface) !important;
    border: 1px solid var(--sd-border-strong) !important;
    border-radius: var(--sd-radius-sm) !important;
    color: var(--sd-ink) !important;
    min-height: 40px !important;
}

div[data-baseweb="select"] > div:hover {
    border-color: #94A3B8 !important;
}

div[data-baseweb="select"] > div:focus-within {
    border-color: var(--sd-accent) !important;
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12) !important;
}

div[data-baseweb="select"] * {
    color: var(--sd-ink) !important;
    background-color: transparent !important;
}

div[data-baseweb="popover"],
div[data-baseweb="popover"] > div,
ul[data-baseweb="menu"] {
    background-color: var(--sd-surface) !important;
    border: 1px solid var(--sd-border) !important;
    border-radius: 10px !important;
    box-shadow: var(--sd-shadow-md) !important;
}

li[data-baseweb="menu-item"] {
    background-color: var(--sd-surface) !important;
    color: var(--sd-ink) !important;
    font-size: 13.5px !important;
    font-weight: 500 !important;
    padding: 8px 14px !important;
}

li[data-baseweb="menu-item"]:hover,
li[data-baseweb="menu-item"][aria-selected="true"] {
    background-color: var(--sd-accent-soft) !important;
    color: var(--sd-accent) !important;
}

/* Text Inputs & Textareas */
.stTextInput input,
.stTextArea textarea,
.stNumberInput input {
    background-color: var(--sd-surface) !important;
    color: var(--sd-ink) !important;
    border: 1px solid var(--sd-border-strong) !important;
    border-radius: var(--sd-radius-sm) !important;
    font-size: 14px !important;
}

.stTextInput input:focus,
.stTextArea textarea:focus,
.stNumberInput input:focus {
    border-color: var(--sd-accent) !important;
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12) !important;
}

/* =========================================================
   7. SEMANTIC ALERTS (PRESERVING INFO / SUCCESS / WARN / ERROR)
   ========================================================= */
[data-testid="stAlert"] {
    border-radius: 10px !important;
    font-size: 13.5px !important;
}

/* =========================================================
   8. SOFT STATUS BADGES (WCAG AA 4.5:1 CONTRAST)
   ========================================================= */
.badge-soft-success,
.badge-soft-warning,
.badge-soft-danger,
.badge-soft-info,
.badge-soft-indigo,
.badge-soft-neutral {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: 9999px;
    font-size: 12px;
    font-weight: 600;
    line-height: 1.4;
    white-space: nowrap;
}

.badge-soft-success {
    background-color: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
}

.badge-soft-warning {
    background-color: #FFFBEB;
    color: #B45309;
    border: 1px solid #FDE68A;
}

.badge-soft-danger {
    background-color: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}

.badge-soft-info,
.badge-soft-indigo {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
}

.badge-soft-neutral {
    background-color: #F1F5F9;
    color: #334155;
    border: 1px solid #E2E8F0;
}

/* Backward-compatible aliases for any legacy .saas-badge classes */
.saas-badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: 9999px;
    font-size: 12px;
    font-weight: 600;
    line-height: 1.4;
}
.saas-badge-indigo { background-color: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; }
.saas-badge-success { background-color: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; }
.saas-badge-warning { background-color: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }
.saas-badge-danger { background-color: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; }

/* Dark-surface translucent status pills */
.sd-dark-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 11px;
    border-radius: 9999px;
    font-size: 12px;
    font-weight: 600;
    background: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.18);
    color: #F1F5F9 !important;
}

.sd-dot-ok {
    width: 7px; height: 7px; border-radius: 50%; background: #34D399; display: inline-block;
}
.sd-dot-warn {
    width: 7px; height: 7px; border-radius: 50%; background: #FBBF24; display: inline-block;
}
.sd-dot-err {
    width: 7px; height: 7px; border-radius: 50%; background: #F87171; display: inline-block;
}

/* =========================================================
   9. HORIZONTAL PIPELINE STEPPER
   ========================================================= */
.pipeline-step-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 14px;
    background: var(--sd-surface);
    border: 1px solid var(--sd-border);
    border-radius: var(--sd-radius-md);
    padding: 12px 18px;
    margin-bottom: 1.35rem;
    box-shadow: var(--sd-shadow-xs);
}

.pipeline-step {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 13.5px;
    font-weight: 600;
    color: #94A3B8;
}

.pipeline-step-num {
    width: 22px;
    height: 22px;
    border-radius: 9999px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 11.5px;
    font-weight: 700;
    background: #F1F5F9;
    color: #64748B;
    border: 1px solid #E2E8F0;
}

.pipeline-step.active {
    color: var(--sd-accent);
}

.pipeline-step.active .pipeline-step-num {
    background: var(--sd-accent);
    color: #FFFFFF;
    border-color: var(--sd-accent);
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.16);
}

.pipeline-step.completed {
    color: #047857;
}

.pipeline-step.completed .pipeline-step-num {
    background: #ECFDF5;
    color: #059669;
    border-color: #A7F3D0;
}

.pipeline-separator {
    flex: 0 0 24px;
    height: 1.5px;
    background: #E2E8F0;
    display: inline-block;
}

/* =========================================================
   10. REDUCED MOTION ACCESSIBILITY
   ========================================================= */
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        transition-duration: 0.01ms !important;
        animation-duration: 0.01ms !important;
    }
}
</style>
"""


def manage_dark_mode():
    # A style-only HTML block does not consume space in the page layout.
    if hasattr(st, "html"):
        st.html(SAAS_LIGHT_CSS)
    else:
        st.markdown(SAAS_LIGHT_CSS, unsafe_allow_html=True)
