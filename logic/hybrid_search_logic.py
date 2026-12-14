"""Local BM25 and reciprocal rank fusion; no additional search dependency."""
from collections import Counter
from math import log
import re
import unicodedata


def tokenize(text):
    # Preserve IDs such as HD-2026-001, and support accent-insensitive search.
    text = unicodedata.normalize('NFD', str(text).casefold()).replace('đ', 'd')
    text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
    return re.findall(r'[a-z0-9]+(?:[-_/][a-z0-9]+)*', text)


class BM25:
    def __init__(self, chunks, k1=1.5, b=.75):
        self.ids = [c['metadata']['chunk_id'] for c in chunks]
        self.counts = [Counter(tokenize(c['text'] + ' ' + c['metadata'].get('source', ''))) for c in chunks]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.avgdl = max(1, sum(self.lengths) / max(1, len(self.lengths)))
        df = Counter(term for counts in self.counts for term in counts)
        self.idf = {term: log(1 + (len(self.ids)-n+.5)/(n+.5)) for term, n in df.items()}
        self.k1, self.b = k1, b

    def search(self, query, k=15):
        terms = set(tokenize(query))
        scores = []
        for cid, counts, dl in zip(self.ids, self.counts, self.lengths):
            norm = self.k1 * (1-self.b+self.b*dl/self.avgdl)
            score = sum(self.idf.get(t, 0) * counts[t]*(self.k1+1)/(counts[t]+norm) for t in terms if counts[t])
            if score > 0:
                scores.append((cid, score))
        return sorted(scores, key=lambda x: (-x[1], x[0]))[:k]


def reciprocal_rank_fusion(rankings, constant=60):
    scores = Counter()
    for ranking in rankings:
        seen = set()
        for i, cid in enumerate(ranking, 1):
            if cid not in seen:
                scores[cid] += 1/(constant+i)
                seen.add(cid)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))
