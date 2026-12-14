from functools import lru_cache
from threading import RLock

_LOCK = RLock()

@lru_cache(maxsize=1)
def _load_reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder('BAAI/bge-reranker-v2-m3', device='cpu', max_length=512, trust_remote_code=False)


def rerank(query, rows):
    if not rows:
        return []
    with _LOCK:
        scores = _load_reranker().predict([(query, r['text']) for r in rows], batch_size=4, show_progress_bar=False)
    return sorted([dict(r, reranker_score=float(s)) for r, s in zip(rows, scores)], key=lambda r: -r['reranker_score'])
