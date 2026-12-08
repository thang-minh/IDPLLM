# # logic/document_classifier_logic.py
# import streamlit as st
# from transformers import AutoTokenizer, AutoModelForSequenceClassification
# import torch

# # Đường dẫn đến mô hình đã được fine-tune
# MODEL_PATH = "models/phobert_document_classifier"

# @st.cache_resource # RẤT QUAN TRỌNG: Dùng cache để load model chỉ một lần
# def load_phobert_model_and_tokenizer():
#     """
#     Load mô hình PhoBERT đã fine-tune và tokenizer.
#     Hàm này được cache lại để tăng hiệu năng.
#     """
#     try:
#         tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH)
#         model = AutoModelForSequenceClassification.from_pretrained(MODEL_PATH)
#         return model, tokenizer
#     except Exception as e:
#         # Nếu không load được model, có thể là do chưa train
#         st.error(f"Lỗi khi tải mô hình phân loại tự huấn luyện: {e}. Vui lòng chạy script 'train_classifier.py' trước.")
#         return None, None

# def classify_document_phobert(text: str):
#     """
#     Phân loại một đoạn văn bản sử dụng mô hình PhoBERT đã fine-tune.
#     """
#     model, tokenizer = load_phobert_model_and_tokenizer()
    
#     if model is None or tokenizer is None:
#         return "Lỗi: Không thể tải mô hình."

#     # Tiền xử lý và tokenization
#     inputs = tokenizer(text, return_tensors="pt", truncation=True, padding=True, max_length=256)

#     # Đưa ra dự đoán
#     with torch.no_grad(): # Không cần tính gradient khi dự đoán
#         logits = model(**inputs).logits
    
#     # Lấy nhãn có xác suất cao nhất
#     predicted_class_id = logits.argmax().item()
    
#     # Chuyển ID thành tên nhãn
#     predicted_label = model.config.id2label[predicted_class_id]
    
#     return predicted_label.replace("_", " ") # Trả về tên nhãn đã được làm đẹp

# logic/document_classifier_logic.py

# import streamlit as st
# from transformers import AutoTokenizer, AutoModelForSequenceClassification
# import torch
# import torch.nn.functional as F


# MODEL_PATH = "models/phobert_document_classifier"
# MAX_LENGTH = 256


# @st.cache_resource
# # def load_phobert_model_and_tokenizer():
# #     """
# #     Load mô hình PhoBERT đã fine-tune và tokenizer.
# #     Cache giúp model chỉ load một lần trong Streamlit.
# #     """
# #     try:
# #         tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH)
# #         model = AutoModelForSequenceClassification.from_pretrained(MODEL_PATH)
# #         model.eval()
# #         return model, tokenizer
# #     except Exception as e:
# #         st.error(
# #             f"Lỗi khi tải mô hình phân loại PhoBERT: {e}. "
# #             f"Vui lòng kiểm tra thư mục model: {MODEL_PATH}"
# #         )
# #         return None, None
# @st.cache_resource
# def load_phobert_model_and_tokenizer():
#     import traceback

#     try:
#         print(f"[PhoBERT] Loading model from: {MODEL_PATH}")

#         tokenizer = AutoTokenizer.from_pretrained(
#             MODEL_PATH
#         )

#         print("[PhoBERT] Tokenizer loaded successfully")

#         model = AutoModelForSequenceClassification.from_pretrained(
#             MODEL_PATH
#         )

#         model.eval()

#         print("[PhoBERT] Model loaded successfully")

#         return model, tokenizer

#     except Exception as e:
#         print("\n[PhoBERT] MODEL LOADING ERROR")
#         traceback.print_exc()

#         st.error(f"Không thể tải PhoBERT: {e}")

#         return None, None

# def classify_document_phobert(text: str):
#     """
#     Phân loại văn bản bằng PhoBERT fine-tune.

#     Output:
#     {
#         "label": "Hoa_don_GTGT",
#         "display_label": "Hoa don GTGT",
#         "confidence": 0.98,
#         "probabilities": {
#             "Bien_ban_hop": 0.01,
#             "Hoa_don_GTGT": 0.98,
#             "Hop_dong_lao_dong": 0.01
#         }
#     }
#     """
#     model, tokenizer = load_phobert_model_and_tokenizer()

#     if model is None or tokenizer is None:
#         return {
#             "error": "Không thể tải mô hình PhoBERT."
#         }

#     if not text or not text.strip():
#         return {
#             "error": "Văn bản đầu vào đang rỗng."
#         }

#     inputs = tokenizer(
#         text,
#         return_tensors="pt",
#         truncation=True,
#         padding="max_length",
#         max_length=MAX_LENGTH
#     )

#     with torch.no_grad():
#         outputs = model(**inputs)
#         logits = outputs.logits
#         probs = F.softmax(logits, dim=1)[0]

#     predicted_class_id = torch.argmax(probs).item()
#     predicted_label = model.config.id2label[predicted_class_id]
#     confidence = probs[predicted_class_id].item()

#     probabilities = {}

#     for idx, prob in enumerate(probs):
#         label_name = model.config.id2label[idx]
#         probabilities[label_name] = float(prob.item())

#     return {
#         "label": predicted_label,
#         "display_label": predicted_label.replace("_", " "),
#         "confidence": confidence,
#         "probabilities": probabilities
#     }


import os
import re
import json
import traceback
import unicodedata
from pathlib import Path
from threading import Lock

import streamlit as st
import torch
import torch.nn.functional as F

from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification
)


# ==========================================
# CONFIGURATION
# ==========================================

MODEL_PATH = Path("models/phobert_document_classifier").resolve()
VNCORENLP_PATH = Path("models/vncorenlp").resolve()

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

DISPLAY_LABELS = {
    "Bien_ban_hop": "Biên bản họp",
    "Hoa_don_GTGT": "Hóa đơn GTGT",
    "Hop_dong_lao_dong": "Hợp đồng lao động",
    "cv": "CV",
    "khac": "Khác",
    "Khác": "Khác"
}


# ==========================================
# TEXT PREPROCESSING
# ==========================================

def normalize_text(text: str) -> str:
    """
    Chuẩn hóa giống notebook huấn luyện V3.
    """

    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


# ==========================================
# LOAD PHOBERT MODEL
# ==========================================

@st.cache_resource
def load_phobert_model_and_tokenizer():

    print(f"[PhoBERT] Loading model: {MODEL_PATH}")
    print(f"[PhoBERT] Device: {DEVICE}")

    if not MODEL_PATH.is_dir():
        raise FileNotFoundError(
            f"Không tìm thấy thư mục model: {MODEL_PATH}"
        )

    # Đọc cấu hình tiền xử lý từ notebook V3
    config_path = MODEL_PATH / "preprocessing_config.json"

    if not config_path.is_file():
        raise FileNotFoundError(
            "Thiếu file preprocessing_config.json"
        )

    with open(config_path, "r", encoding="utf-8") as f:
        preprocessing_config = json.load(f)

    max_length = int(
        preprocessing_config["max_length"]
    )

    use_word_segmentation = preprocessing_config[
        "use_word_segmentation"
    ]

    # Load tokenizer
    tokenizer = AutoTokenizer.from_pretrained(
        str(MODEL_PATH),
        local_files_only=True
    )

    # Load fine-tuned model
    model = AutoModelForSequenceClassification.from_pretrained(
        str(MODEL_PATH),
        local_files_only=True
    )

    # Kiểm tra có đúng model 5 nhãn không
    if model.config.num_labels != 5:
        raise ValueError(
            f"Model hiện tại có {model.config.num_labels} nhãn, "
            "yêu cầu model V3 có 5 nhãn."
        )

    # Kiểm tra mapping nhãn
    expected_mapping = preprocessing_config["label2id"]

    if model.config.label2id != expected_mapping:
        raise ValueError(
            "Label mapping không khớp với cấu hình training."
        )

    model.to(DEVICE)
    model.eval()

    # ======================================
    # LOAD VNCORENLP
    # ======================================

    segmenter = None

    if use_word_segmentation:

        import py_vncorenlp

        jar_path = VNCORENLP_PATH / "VnCoreNLP-1.2.jar"

        segmenter_path = (
            VNCORENLP_PATH
            / "models"
            / "wordsegmenter"
            / "wordsegmenter.rdr"
        )

        if not jar_path.is_file() or not segmenter_path.is_file():
            raise FileNotFoundError(
                f"Chưa cài đặt VnCoreNLP tại: {VNCORENLP_PATH}"
            )

        current_dir = os.getcwd()

        try:
            segmenter = py_vncorenlp.VnCoreNLP(
                annotators=["wseg"],
                save_dir=str(VNCORENLP_PATH)
            )
        finally:
            os.chdir(current_dir)

        print("[PhoBERT] VnCoreNLP loaded successfully")

    print("[PhoBERT] Model loaded successfully")
    print("[PhoBERT] Labels:", model.config.id2label)
    print("[PhoBERT] Max length:", max_length)
    print("[PhoBERT] Word segmentation:", use_word_segmentation)

    return (
        model,
        tokenizer,
        segmenter,
        max_length,
        Lock()
    )


# ==========================================
# DOCUMENT CLASSIFICATION
# ==========================================

def classify_document_phobert(text: str):
    """
    Phân loại tài liệu tiếng Việt bằng PhoBERT V3.

    Supported labels:
        - Bien_ban_hop
        - Hoa_don_GTGT
        - Hop_dong_lao_dong
        - cv
        - khac hoặc Khác
    """

    if not isinstance(text, str) or not text.strip():
        return {
            "error": "Văn bản đầu vào đang rỗng hoặc không hợp lệ."
        }

    try:

        (
            model,
            tokenizer,
            segmenter,
            max_length,
            segmenter_lock
        ) = load_phobert_model_and_tokenizer()

        # Bước 1: Chuẩn hóa văn bản OCR
        processed_text = normalize_text(text)

        # Bước 2: Tách từ tiếng Việt
        if segmenter is not None:

            with segmenter_lock:
                segmented_sentences = segmenter.word_segment(
                    processed_text
                )

            processed_text = " ".join(segmented_sentences)

        if not processed_text.strip():
            return {
                "error": "Văn bản rỗng sau khi tiền xử lý."
            }

        # Bước 3: Tokenization
        inputs = tokenizer(
            processed_text,
            return_tensors="pt",
            truncation=True,
            padding=False,
            max_length=max_length
        )

        inputs = inputs.to(DEVICE)

        # Bước 4: Model inference
        with torch.inference_mode():

            outputs = model(**inputs)

            logits = outputs.logits

            probs = F.softmax(
                logits.float(),
                dim=-1
            )[0].cpu()

        # Bước 5: Lấy nhãn có xác suất cao nhất
        predicted_class_id = torch.argmax(probs).item()

        predicted_label = model.config.id2label[
            predicted_class_id
        ]

        confidence = float(
            probs[predicted_class_id].item()
        )

        # Bước 6: Xác suất của tất cả 5 nhãn
        probabilities = {}

        for idx, prob in enumerate(probs):

            label_name = model.config.id2label[idx]

            probabilities[label_name] = float(prob.item())

        # Sắp xếp xác suất giảm dần
        probabilities = dict(
            sorted(
                probabilities.items(),
                key=lambda item: item[1],
                reverse=True
            )
        )

        display_label = DISPLAY_LABELS.get(
            predicted_label,
            predicted_label.replace("_", " ")
        )

        # Giữ cấu trúc output tương thích code cũ
        return {
            "label": predicted_label,
            "display_label": display_label,
            "confidence": confidence,
            "probabilities": probabilities
        }

    except Exception as e:

        print("\n[PhoBERT] CLASSIFICATION ERROR")
        traceback.print_exc()

        return {
            "error": f"Không thể phân loại tài liệu: {str(e)}"
        }
