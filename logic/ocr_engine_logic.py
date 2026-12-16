"""Adaptive OCR with isolated Paddle process and local Tesseract fallback."""
import json
import logging
import math
import os
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from statistics import median
from time import perf_counter

LOG = logging.getLogger(__name__)
MAX_PIXELS = 20_000_000


def preprocess(image):
    """Mild upscaling and low-contrast enhancement; avoid destructive binarization."""
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(image).convert('RGB')
    w, h = image.size
    if w*h > MAX_PIXELS:
        raise ValueError('Ảnh vượt giới hạn 20 megapixel.')
    factor = min(2.5, max(1.0, 1600/w), (MAX_PIXELS/(w*h))**0.5)
    if factor > 1.01:
        image = image.resize((max(1,int(w*factor)),max(1,int(h*factor))), Image.Resampling.LANCZOS)
    gray = ImageOps.grayscale(image)
    lo, hi = gray.getextrema()
    if hi-lo < 150:
        try:
            import cv2
            import numpy as np
            gray = Image.fromarray(cv2.createCLAHE(clipLimit=1.6,tileGridSize=(8,8)).apply(np.asarray(gray)))
        except ImportError:
            gray = ImageOps.autocontrast(gray, cutoff=1)
        return gray.convert('RGB')
    return image


def layout_text(regions):
    """Approximate reading order: group aligned boxes into lines; preserve field labels."""
    rows=[]
    for item in regions:
        text=str(item['text']).strip()
        score=float(item['score'])
        x1,y1,x2,y2=map(float,item['box'])
        if not text or not all(map(math.isfinite,(x1,y1,x2,y2,score))) or not 0<=score<=1:
            continue
        rows.append((x1,(y1+y2)/2,max(1,y2-y1),text,score))
    if not rows: return '', None
    lines=[]
    for row in sorted(rows,key=lambda r:(r[1],r[0])):
        if lines:
            last=lines[-1]
            center=median([r[1] for r in last])
            height=median([r[2] for r in last])
            if abs(row[1]-center)<=0.45*min(height,row[2]):
                last.append(row); continue
        lines.append([row])
    text='\n'.join('  '.join(r[3] for r in sorted(line,key=lambda r:r[0])) for line in lines)
    confidence=sum(r[4]*len(r[3]) for r in rows)/sum(len(r[3]) for r in rows)
    return unicodedata.normalize('NFC',text),confidence


def text_quality(text):
    """Heuristic coverage/noise, not measured accuracy or calibrated confidence."""
    chars=[c for c in text if not c.isspace()]
    if not chars: return 0.0
    useful=sum(c.isalnum() for c in chars)
    noise=sum(c=='\ufffd' or unicodedata.category(c).startswith('C') for c in chars)
    return min(useful,1500)*(useful/len(chars))**2*(1-noise/len(chars))


def _paddle(image):
    exe=os.getenv('SMARTDOC_OCR_PYTHON','').strip()
    if not exe or not Path(exe).is_file():
        raise RuntimeError('SMARTDOC_OCR_PYTHON chưa trỏ đến Python của PaddleOCR.')
    worker=Path(__file__).with_name('paddle_ocr_worker.py')
    with tempfile.TemporaryDirectory(prefix='smartdoc_ocr_') as tmp:
        inp=Path(tmp)/'page.png'; out=Path(tmp)/'result.json'
        preprocess(image).save(inp)
        # The separate interpreter prevents Paddle/Torch DLL conflicts in the main app.
        proc=subprocess.run([exe,str(worker),str(inp),str(out)], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,timeout=180,check=False)
        if proc.returncode or not out.is_file():
            raise RuntimeError(f'Paddle worker exit code {proc.returncode}. Run standalone smoke test.')
        regions=json.loads(out.read_text(encoding='utf-8'))
        return layout_text(regions)


def _tesseract(image, language):
    import pytesseract
    return unicodedata.normalize('NFC',pytesseract.image_to_string(image,lang=language,timeout=60).strip())


def recognize_image(image, language='vie+eng', mode=None):
    """Return text, chosen engine, model score when available, elapsed time, warnings."""
    if image.width*image.height > MAX_PIXELS:
        raise ValueError('Ảnh vượt giới hạn 20 megapixel.')
    start=perf_counter(); warnings=[]
    mode=(mode or os.getenv('SMARTDOC_OCR_MODE','smart')).strip().lower()
    if mode not in {'fast','smart','deep'}: raise ValueError('OCR mode must be fast, smart or deep.')
    ptext=''; confidence=None; ttext=''; engine='paddleocr'
    if mode!='fast':
        try:
            ptext,confidence=_paddle(image)
        except Exception as exc:
            warnings.append(f'PaddleOCR unavailable ({type(exc).__name__}); Tesseract fallback.')
    # Only compare shared heuristic scores; confidence from one model is not accuracy.
    if mode in {'fast','deep'} or not ptext or confidence is None or confidence<.80 or text_quality(ptext)<15:
        try:
            ttext=_tesseract(image,language)
            if mode=='deep' or text_quality(ttext)<15:
                enhanced=_tesseract(preprocess(image),language)
                if text_quality(enhanced)>text_quality(ttext)*1.15: ttext=enhanced
        except Exception as exc:
            warnings.append(f'Tesseract error ({type(exc).__name__}).')
    if not ptext or (ttext and text_quality(ttext)>text_quality(ptext)*1.30):
        engine='tesseract'; text=ttext; chosen_confidence=None
    else:
        text=ptext; chosen_confidence=confidence
    if not text.strip(): warnings.append('OCR returned no text.')
    if engine=='paddleocr' and confidence is not None and confidence<.80:
        warnings.append('Low PaddleOCR recognition score; review against source.')
    for warning in warnings: LOG.warning('%s',warning)
    LOG.info('OCR engine=%s chars=%d elapsed=%.2fs',engine,len(text),perf_counter()-start)
    return {'text':text,'engine':engine,'confidence':chosen_confidence,
            'warnings':warnings,'elapsed_seconds':perf_counter()-start}
