"""Local feedback storage. Feedback and attachments commit in one transaction."""
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import sqlite3
import uuid
import warnings

from PIL import Image, UnidentifiedImageError

DB_PATH = Path(__file__).resolve().parents[1] / 'data' / 'user_feedback.db'
FEEDBACK_TYPES = ('Báo lỗi', 'Góp ý', 'Khác')
MIN_CHARS = 10
MAX_CHARS = 2000
MAX_IMAGES = 2
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 25_000_000
IMAGE_TYPES = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}


def validate_attachment(filename, data):
    if not isinstance(data, bytes) or not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError('Mỗi ảnh phải có dung lượng từ 1 byte đến 5 MB.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                fmt = image.format
                if fmt not in IMAGE_TYPES:
                    raise ValueError('Chỉ hỗ trợ ảnh PNG, JPEG hoặc WEBP.')
                if image.width * image.height > MAX_PIXELS:
                    raise ValueError('Ảnh vượt giới hạn 25 megapixel.')
                if getattr(image, 'is_animated', False):
                    raise ValueError('Chỉ hỗ trợ ảnh tĩnh.')
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('Ảnh không hợp lệ hoặc bị hỏng.') from exc
    # Filename is metadata only; never used to construct a disk path.
    name = str(filename).replace('\\', '/').rsplit('/', 1)[-1][:255] or 'attachment'
    return name, IMAGE_TYPES[fmt], data


def save_feedback(feedback_type, content, attachments=(), *, db_path=DB_PATH):
    if feedback_type not in FEEDBACK_TYPES:
        raise ValueError('Loại phản hồi không hợp lệ.')
    if not isinstance(content, str) or not MIN_CHARS <= len(content.strip()) <= MAX_CHARS:
        raise ValueError('Nội dung phản hồi cần từ 10 đến 2.000 ký tự.')
    if len(content) > MAX_CHARS:
        raise ValueError('Nội dung phản hồi vượt quá 2.000 ký tự.')
    attachments = list(attachments)
    if len(attachments) > MAX_IMAGES:
        raise ValueError('Chỉ được đính kèm tối đa 2 ảnh.')
    validated = [validate_attachment(name, data) for name, data in attachments]
    feedback_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        with conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS user_feedback (
                id TEXT PRIMARY KEY,
                feedback_type TEXT NOT NULL CHECK(feedback_type IN ('Báo lỗi','Góp ý','Khác')),
                content TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )''')
            conn.execute('''CREATE TABLE IF NOT EXISTS feedback_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feedback_id TEXT NOT NULL REFERENCES user_feedback(id) ON DELETE CASCADE,
                filename TEXT NOT NULL, mime_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL, image_data BLOB NOT NULL
            )''')
            conn.execute('''CREATE INDEX IF NOT EXISTS ix_feedback_attachments_feedback
                            ON feedback_attachments(feedback_id)''')
            conn.execute('INSERT INTO user_feedback (id,feedback_type,content,status,created_at) VALUES (?,?,?,?,?)',
                         (feedback_id, feedback_type, content.strip(), 'new', created_at))
            conn.executemany('''INSERT INTO feedback_attachments
                (feedback_id,filename,mime_type,size_bytes,image_data) VALUES (?,?,?,?,?)''',
                [(feedback_id, name, mime, len(data), sqlite3.Binary(data)) for name, mime, data in validated])
    return feedback_id
