import asyncio
import io
import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from logic.document_extraction_logic import extract_pdf_pages, extract_documents, fingerprint, prepare_files
from logic.hybrid_search_logic import BM25, tokenize, reciprocal_rank_fusion
from logic.multi_doc_qna_logic import (split_by_tokens,get_text_chunks,RAGIndex,search_similar_chunks,
    build_context,get_answer_from_llm_with_context,NO_ANSWER)

class WordTokenizer:
    def __call__(self,text,**kwargs):
        return {'offset_mapping':[(m.start(),m.end()) for m in re.finditer(r'\S+',text)]}
    def encode(self,text,**kwargs):
        return text.split()


def row(cid,text,page=1):
    return {'text':text,'metadata':{'chunk_id':cid,'source':'contract.pdf','page':page}}


class FakeFAISS:
    def __init__(self,rows): self.rows=rows
    def similarity_search_with_score(self,q,k):
        return [(SimpleNamespace(page_content=r['text'],metadata=r['metadata']),score) for r,score in self.rows[:k]]


class RAGTest(unittest.TestCase):
    def pdf(self,encrypted=False):
        import fitz
        doc=fitz.open()
        p=doc.new_page(); p.insert_text((50,50),'Native document text contains sufficient words for the OCR decision.')
        doc.new_page()
        p=doc.new_page(); p.insert_text((50,50),'Third page has enough characters for native text extraction to proceed.')
        data=doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256,owner_pw='owner',user_pw='secret') if encrypted else doc.tobytes()
        doc.close()
        return data

    def test_hybrid_pdf_page_sources(self):
        pages,warnings,count=extract_pdf_pages(self.pdf(),ocr=lambda p:'Hop dong lao dong trang scan')
        self.assertEqual(count,3); self.assertFalse(warnings)
        self.assertEqual([p['page'] for p in pages],[1,2,3]); self.assertEqual(pages[1]['extraction_method'],'ocr')

    def test_ocr_failure_partial(self):
        def fail(p): raise RuntimeError('test')
        pages,warnings,count=extract_pdf_pages(self.pdf(),ocr=fail)
        self.assertEqual([p['page'] for p in pages],[1,3]); self.assertTrue(warnings)

    def test_pdf_password(self):
        with self.assertRaises(ValueError): extract_pdf_pages(self.pdf(True))

    def test_duplicate_and_bad_pdf(self):
        data=self.pdf()
        docs,reports=extract_documents([('a.pdf',data),('b.pdf',data),('broken.pdf',b'bad')],ocr=lambda p:'scanned text')
        self.assertEqual(len(docs),1); self.assertEqual([r['status'] for r in reports],['indexed','duplicate','failed'])

    def test_fingerprint_removal_and_replacement(self):
        files=[('a.pdf',b'a'),('b.pdf',b'b')]
        self.assertEqual(fingerprint(files),fingerprint(files[::-1]))
        self.assertNotEqual(fingerprint(files),fingerprint(files[:1]))
        self.assertNotEqual(fingerprint(files),fingerprint([('a.pdf',b'c'),files[1]]))

    def test_file_limit(self):
        with self.assertRaises(ValueError): prepare_files([])
        with self.assertRaises(ValueError): prepare_files([SimpleNamespace(name='a.pdf',getvalue=lambda:b'')])

    def test_chunk_coverage(self):
        words=[f'w{i}' for i in range(820)]
        chunks=split_by_tokens(' '.join(words),WordTokenizer(),350,50)
        self.assertTrue(all(len(c.split())<=350 for c in chunks))
        self.assertEqual(set(' '.join(chunks).split()),set(words))
        self.assertEqual(chunks[0].split()[-50:],chunks[1].split()[:50])

    def test_page_metadata(self):
        model=SimpleNamespace(tokenizer=WordTokenizer(),max_seq_length=512)
        docs=[{'name':'a.pdf','document_id':'abc','pages':[{'text':'page one','page':1},{'text':'page two','page':2}]}]
        chunks=get_text_chunks(docs,model)
        self.assertEqual([r['metadata']['page'] for r in chunks],[1,2]); self.assertNotEqual(chunks[0]['metadata']['chunk_id'],chunks[1]['metadata']['chunk_id'])

    def test_bm25_exact_id(self):
        rows=[row('a','Hợp đồng HD-2026-001'),row('b','Hợp đồng HD-2026-002')]
        self.assertEqual(BM25(rows).search('HD-2026-002')[0][0],'b')
        self.assertIn('hd-2026-002',tokenize('Hợp đồng HD-2026-002'))
        self.assertIn('dong',tokenize('Đồng'))

    def test_rrf(self):
        ranked=reciprocal_rank_fusion([['a','b'],['b','c']])
        self.assertEqual(ranked[0][0],'b')

    def test_hybrid_retrieves_lexical(self):
        a=row('a','quy dinh cham cong'); b=row('b','ma HD-2026-001')
        idx=RAGIndex(FakeFAISS([(a,.3),(b,.9)]),{'a':a,'b':b},BM25([a,b]))
        self.assertEqual([r['metadata']['chunk_id'] for r in search_similar_chunks('HD-2026-001',idx,mode='fast')],['a'])
        self.assertIn('b',[r['metadata']['chunk_id'] for r in search_similar_chunks('HD-2026-001',idx)])

    def test_irrelevant_query(self):
        a=row('a','hop dong lao dong')
        idx=RAGIndex(FakeFAISS([(a,1.1)]),{'a':a},BM25([a]))
        self.assertEqual(search_similar_chunks('thoi tiet Paris',idx),[])

    def test_deep_reranking_mock(self):
        a=row('a','hop dong lao dong'); b=row('b','hop dong tien luong')
        idx=RAGIndex(FakeFAISS([(a,.1),(b,.2)]),{'a':a,'b':b},BM25([a,b]))
        with patch('logic.rag_reranker_logic.rerank',side_effect=lambda q,rows: list(reversed(rows))) as f:
            self.assertEqual(len(search_similar_chunks('hop dong',idx,mode='deep')),2); f.assert_called_once()

    def test_context_budget_and_ids(self):
        context,sources=build_context([row('a','x'*5000),row('b','salary',3)],max_chars=200)
        self.assertEqual(json.loads(context)[0]['id'],1); self.assertEqual(sources[0]['metadata']['page'],3)
        self.assertLessEqual(len(context),200)

    def test_llm_citations(self):
        gen=AsyncMock(return_value='Mức lương 15 triệu [1].')
        answer=asyncio.run(get_answer_from_llm_with_context('mock','Mức lương?', [row('a','Mức lương 15 triệu',3)],generator=gen))
        self.assertIn('[1]',answer); self.assertEqual(gen.await_count,1)
        self.assertEqual(json.loads(gen.call_args.args[1])['sources'][0]['page'],3)
        gen.return_value='Bịa [99]'; self.assertIn('chưa trả về trích dẫn',asyncio.run(get_answer_from_llm_with_context('mock','Mức lương?',[row('a','x')],generator=gen)))

    def test_no_context_no_api(self):
        gen=AsyncMock()
        self.assertEqual(asyncio.run(get_answer_from_llm_with_context('mock','question',[],generator=gen)),NO_ANSWER)
        gen.assert_not_called()

if __name__=='__main__': unittest.main()
