"""Run in the isolated PaddleOCR environment. No document upload."""
import json
import sys
from pathlib import Path


def main():
    from paddleocr import PaddleOCR
    model = PaddleOCR(device='cpu',
        text_detection_model_name='PP-OCRv5_mobile_det',
        text_recognition_model_name='latin_PP-OCRv5_mobile_rec',
        use_doc_orientation_classify=True, use_doc_unwarping=False,
        use_textline_orientation=True, enable_mkldnn=False)
    results = []
    for res in model.predict(sys.argv[1]):
        # PaddleOCR 3.x result supports dictionary access.
        for text, score, box in zip(res['rec_texts'], res['rec_scores'], res['rec_boxes']):
            if str(text).strip():
                results.append({'text':str(text), 'score':float(score),
                                'box':[float(v) for v in box]})
    Path(sys.argv[2]).write_text(json.dumps(results, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
