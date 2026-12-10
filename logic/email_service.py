# logic/email_service.py
"""
Dịch vụ gửi email phản hồi trực tiếp từ Admin Dashboard tới email người dùng.
Hỗ trợ:
- Gmail / Custom SMTP (STARTTLS cổng 587 hoặc SSL cổng 465) bằng smtplib chuẩn Python.
- Hỗ trợ tùy chọn Resend HTTP API nếu cấu hình RESEND_API_KEY.
"""

from email.message import EmailMessage
from html import escape
import os
import smtplib
import ssl
from typing import Dict, Optional, Tuple

from dotenv import load_dotenv
import requests


def get_smtp_config(overrides: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Đọc cấu hình SMTP từ biến môi trường (hoặc từ cấu hình tạm trên UI Admin)."""
    load_dotenv(override=True)
    ovr = overrides or {}
    host = (ovr.get("host") or os.getenv("SMTP_HOST", "smtp.gmail.com")).strip()
    port = str(ovr.get("port") or os.getenv("SMTP_PORT", "587")).strip() or "587"
    user = (ovr.get("user") or os.getenv("SMTP_USER", "")).strip()
    # Gmail App Password thường có khoảng trắng khi copy từ Google -> tự loại bỏ khoảng trắng
    raw_pw = ovr.get("password") or os.getenv("SMTP_PASSWORD", "")
    password = raw_pw.replace(" ", "").strip() if "gmail" in host.lower() else raw_pw.strip()
    from_email = (ovr.get("from_email") or os.getenv("SMTP_FROM_EMAIL", "") or user).strip()
    from_name = (ovr.get("from_name") or os.getenv("SMTP_FROM_NAME", "SmartDoc AI Support")).strip()
    resend_key = (ovr.get("resend_api_key") or os.getenv("RESEND_API_KEY", "")).strip()
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from_email": from_email,
        "from_name": from_name,
        "resend_api_key": resend_key,
    }


def is_email_configured(overrides: Optional[Dict[str, str]] = None) -> bool:
    cfg = get_smtp_config(overrides)
    if cfg["resend_api_key"] and cfg["from_email"]:
        return True
    return bool(cfg["host"] and cfg["user"] and cfg["password"])


def save_smtp_config_to_env(host: str, port: str, user: str, password: str, from_name: str = "SmartDoc AI Support") -> Tuple[bool, str]:
    """Lưu hoặc cập nhật cấu hình SMTP vào file .env ở thư mục gốc dự án."""
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    clean_pw = password.replace(" ", "").strip() if "gmail" in host.lower() else password.strip()
    updates = {
        "SMTP_HOST": host.strip() or "smtp.gmail.com",
        "SMTP_PORT": str(port).strip() or "587",
        "SMTP_USER": user.strip(),
        "SMTP_PASSWORD": clean_pw,
        "SMTP_FROM_EMAIL": user.strip(),
        "SMTP_FROM_NAME": from_name.strip() or "SmartDoc AI Support",
    }

    try:
        lines = []
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()

        seen = set()
        new_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in line:
                new_lines.append(line)
                continue
            key = line.split("=", 1)[0].strip()
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                seen.add(key)
            else:
                new_lines.append(line)

        missing = [k for k in updates if k not in seen]
        if missing:
            if new_lines and new_lines[-1].strip():
                new_lines.append("")
            new_lines.append("# Cấu hình gửi Email phản hồi Feedback (SMTP)")
            for k in missing:
                new_lines.append(f"{k}={updates[k]}")

        with open(env_path, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")

        for k, v in updates.items():
            os.environ[k] = v

        return True, "Đã lưu cấu hình SMTP vào file .env thành công!"
    except OSError as exc:
        return False, f"Không thể ghi file .env: {exc}"


def send_feedback_reply_email(
    to_email: str,
    user_name: str,
    feedback_type: str,
    original_content: str,
    reply_content: str,
    feedback_id: str,
    admin_email: str = "",
    subject: Optional[str] = None,
    overrides: Optional[Dict[str, str]] = None,
) -> Tuple[bool, str]:
    """
    Gửi email phản hồi trực tiếp tới địa chỉ email của người đã gửi feedback.
    """
    recipient = (to_email or "").strip()
    if not recipient or "@" not in recipient:
        return False, "Địa chỉ email người nhận không hợp lệ."

    if not (reply_content or "").strip():
        return False, "Nội dung phản hồi email không được để trống."

    cfg = get_smtp_config(overrides)
    if not is_email_configured(overrides):
        return False, "Chưa cấu hình SMTP gửi mail (SMTP_USER / SMTP_PASSWORD trong .env hoặc phần Cấu hình SMTP)."

    short_id = str(feedback_id)[:8]
    mail_subject = (subject or "").strip() or f"[SmartDoc AI] Phản hồi {feedback_type.lower()} #{short_id}"
    greeting_name = (user_name or "").strip() or recipient.split("@")[0]

    plain_body = (
        f"Xin chào {greeting_name},\n\n"
        f"Cảm ơn bạn đã gửi {feedback_type.lower()} cho SmartDoc AI.\n"
        f"Quản trị viên đã xem xét và phản hồi nội dung của bạn như sau:\n\n"
        f"--- PHẢN HỒI TỪ SMARTDOC AI ---\n"
        f"{reply_content.strip()}\n\n"
        f"--- NỘI DUNG FEEDBACK GỐC (#{short_id}) ---\n"
        f"Loại: {feedback_type}\n"
        f"{original_content.strip()}\n\n"
        f"Trân trọng,\n"
        f"{cfg['from_name']}\n"
    )

    html_reply = escape(reply_content.strip()).replace("\n", "<br/>")
    html_orig = escape(original_content.strip()).replace("\n", "<br/>")
    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background:#F8FAFC; padding:24px; color:#0F172A;">
      <div style="max-width:600px; margin:0 auto; background:#FFFFFF; border:1px solid #E2E8F0; border-radius:12px; overflow:hidden;">
        <div style="background:linear-gradient(135deg,#0F172A 0%,#2563EB 100%); padding:20px 24px; color:#FFFFFF;">
          <div style="font-size:12px; font-weight:700; letter-spacing:0.05em; opacity:0.85; text-transform:uppercase;">SmartDoc AI Support</div>
          <h2 style="margin:6px 0 0 0; font-size:20px; font-weight:700; color:#FFFFFF;">Phản hồi từ Quản trị viên</h2>
        </div>
        <div style="padding:24px;">
          <p style="margin:0 0 12px 0; font-size:14.5px;">Xin chào <strong>{escape(greeting_name)}</strong>,</p>
          <p style="margin:0 0 16px 0; font-size:14px; color:#475569; line-height:1.6;">
            Cảm ơn bạn đã gửi <strong>{escape(feedback_type.lower())}</strong> tới hệ thống SmartDoc AI. Dưới đây là phản hồi dành cho bạn:
          </p>
          <div style="background:#EFF6FF; border-left:4px solid #2563EB; padding:14px 16px; border-radius:6px; margin-bottom:20px; font-size:14.5px; line-height:1.65; color:#0F172A;">
            {html_reply}
          </div>
          <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:12px 14px; font-size:13px; color:#475569;">
            <div style="font-weight:700; color:#334155; margin-bottom:6px;">Nội dung bạn đã gửi (#{escape(short_id)} · {escape(feedback_type)})</div>
            <div style="line-height:1.55;">{html_orig}</div>
          </div>
          <p style="margin:20px 0 0 0; font-size:12.5px; color:#64748B;">
            Trân trọng,<br/>
            <strong>{escape(cfg['from_name'])}</strong>
          </p>
        </div>
      </div>
    </div>
    """

    # Ưu tiên Resend API nếu có cấu hình RESEND_API_KEY
    if cfg["resend_api_key"] and cfg["from_email"]:
        try:
            resp = requests.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {cfg['resend_api_key']}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": f"{cfg['from_name']} <{cfg['from_email']}>",
                    "to": [recipient],
                    "subject": mail_subject,
                    "text": plain_body,
                    "html": html_body,
                    **({"reply_to": admin_email} if admin_email and "@" in admin_email else {}),
                },
                timeout=15,
            )
            if resp.status_code in (200, 201):
                return True, f"Đã gửi email phản hồi tới {recipient} thành công!"
            return False, f"Resend API lỗi (HTTP {resp.status_code}): {resp.text[:200]}"
        except requests.RequestException as exc:
            return False, f"Lỗi kết nối Resend API: {exc}"

    # Gửi qua SMTP chuẩn (Gmail / Custom SMTP)
    msg = EmailMessage()
    msg["Subject"] = mail_subject
    msg["From"] = f"{cfg['from_name']} <{cfg['from_email']}>"
    msg["To"] = recipient
    if admin_email and "@" in admin_email:
        msg["Reply-To"] = admin_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        port_num = int(cfg["port"])
    except ValueError:
        port_num = 587

    try:
        context = ssl.create_default_context()
        if port_num == 465:
            with smtplib.SMTP_SSL(cfg["host"], port_num, context=context, timeout=20) as server:
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg["host"], port_num, timeout=20) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)
        return True, f"Đã gửi email phản hồi trực tiếp tới {recipient} thành công!"
    except smtplib.SMTPAuthenticationError:
        return (
            False,
            "Xác thực SMTP thất bại (sai email hoặc App Password). "
            "Nếu dùng Gmail, hãy bật Xác minh 2 bước và tạo Mật khẩu ứng dụng (App Password 16 ký tự).",
        )
    except Exception as exc:
        return False, f"Gửi email thất bại: {exc}"
