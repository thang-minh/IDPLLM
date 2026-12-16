import json
import unittest
from unittest.mock import patch, MagicMock
from io import BytesIO
from logic.structured_extraction_logic import (extract_record, sync_records, effective_label, save_review, export_structured_excel, SCHEMAS)
from logic.hybrid_extraction_logic import (target_fields, apply_ai, needs_attention, bulk_eligible, groq_extract, AIError, MAX_AI_CHARS)


def row(label='khac', text='', **kw):
    r={'id':'doc','filename':'demo.jpg','status':'classified','predicted_label':label,'confirmed_label':None,'confidence':.95,'text':text,'empty_pages':[]}
    r.update(kw); return r

# Synthetic example mirroring receipt layout, not the user's full OCR.
RECEIPT='Cửa hàng Demo\n248 C8 Bi - Gia Lâm - Hà Nội\n0901234567\n\nHOA BON BAN HANG\nSO: SON05889\nNgày: 14-08-2020\nTổng cộng: 125.000 VND'

class HybridTest(unittest.TestCase):
    def test_receipt_subtype(self):
        r=row(text=RECEIPT); rec=extract_record(r)
        self.assertEqual(effective_label(r),'khac')
        self.assertEqual(rec['document_type'],'Hoa_don_ban_hang')
        self.assertEqual(rec['classification_label'],'khac')
        self.assertEqual(rec['original']['ten_ben_ban'],'Cửa hàng Demo')
        self.assertEqual(rec['original']['so_hoa_don'],'SON05889')
        self.assertEqual(rec['original']['tong_thanh_toan'],'125000')
        self.assertEqual(rec['original']['so_dien_thoai_ben_ban'],'0901234567')
        self.assertTrue(rec['fields']['ten_ben_ban']['needs_review'])
        self.assertFalse(bulk_eligible(rec,r))
    def test_no_override_confirmed_gtgt(self):
        r=row('khac', RECEIPT,status='reviewed',confirmed_label='Hoa_don_GTGT')
        self.assertEqual(extract_record(r)['document_type'],'Hoa_don_GTGT')
    def test_pending_block(self):
        r=row(text=RECEIPT,status='pending_review'); self.assertIsNone(effective_label(r))
        with self.assertRaises(ValueError): extract_record(r)
    def test_missing_fill_and_original(self):
        r=row('cv','Nguyễn Văn A\nEmail: a@example.com\nPython, SQL')
        rec=extract_record(r); self.assertIn('ho_ten',target_fields(rec,'smart')); self.assertNotIn('email',target_fields(rec,'smart')); self.assertEqual(target_fields(rec,'fast'),[])
        out,n=apply_ai(rec,r,{'ho_ten':{'raw':'Nguyễn Văn A','evidence':'Nguyễn Văn A'}},target_fields(rec))
        self.assertEqual(n,1); self.assertEqual(out['original']['ho_ten'],'Nguyễn Văn A'); self.assertIsNone(out['rules_original']['ho_ten']); self.assertIsNone(rec['original']['ho_ten']); self.assertTrue(needs_attention(out)); self.assertFalse(bulk_eligible(out,r))
    def test_hallucination_and_partial_rejected(self):
        r=row('cv','Nguyễn Văn A\nPhone 0901234567'); rec=extract_record(r)
        out,n=apply_ai(rec,r,{'ho_ten':{'raw':'Nguyễn Văn B','evidence':'Nguyễn Văn B'},'so_dien_thoai':{'raw':'901234567','evidence':'Phone 0901234567'},'unknown':{'raw':'x','evidence':'x'}},target_fields(rec))
        self.assertEqual(n,0); self.assertIsNone(out['original']['ho_ten']); self.assertEqual(set(out['ai_rejected_fields']),{'ho_ten','so_dien_thoai'})
    def test_deep_conflict(self):
        r=row('cv','Họ tên: Nguyễn Văn A\nNgười liên hệ: Trần Văn B'); rec=extract_record(r)
        out,n=apply_ai(rec,r,{'ho_ten':{'raw':'Trần Văn B','evidence':'Người liên hệ: Trần Văn B'}},target_fields(rec,'deep'))
        self.assertEqual(n,0); self.assertEqual(out['original']['ho_ten'],'Nguyễn Văn A'); self.assertTrue(out['fields']['ho_ten']['conflict']); self.assertFalse(bulk_eligible(out,r))
    def test_approval_preserves_rule_and_ai(self):
        r=row('cv','Nguyễn Văn A'); rec=extract_record(r)
        out,_=apply_ai(rec,r,{'ho_ten':{'raw':'Nguyễn Văn A','evidence':'Nguyễn Văn A'}},target_fields(rec))
        self.assertFalse(save_review(out,out['original'],'u1',approve=True)); self.assertEqual(target_fields(out,'deep'),[])
        with self.assertRaises(ValueError): apply_ai(out,r,{},[])
    def test_bulk_guard(self):
        r=row('cv','Họ tên: Nguyễn Văn A'); rec=extract_record(r); self.assertTrue(bulk_eligible(rec,r))
        r['confidence']=.8; self.assertFalse(bulk_eligible(rec,r))
        r['confidence']=.95; rec['empty_pages']=[2]; self.assertFalse(bulk_eligible(rec,r))
    def test_sync_schema_invalidation(self):
        r=row(text=RECEIPT); rec=extract_record(r); records={'doc':rec}
        r['text']='Tiêu đề: Văn bản'; self.assertEqual(sync_records(records,[r]),{})
    def test_excel_receipt(self):
        from openpyxl import load_workbook
        rec=extract_record(row(text=RECEIPT)); wb=load_workbook(BytesIO(export_structured_excel([rec])))
        self.assertEqual(wb.sheetnames,['Hoa don ban hang']); self.assertEqual(wb.active['E2'].value,'SON05889')
    def test_request_json_and_usage(self):
        body={'choices':[{'finish_reason':'stop','message':{'content':'{"ho_ten":null}'}}], 'usage':{'prompt_tokens':100,'completion_tokens':10,'total_tokens':110}}
        with patch('logic.hybrid_extraction_logic._request_groq', return_value=body) as op:
            data,usage=groq_extract('OCR',SCHEMAS['cv'],['ho_ten'],'fake-key')
            self.assertEqual(data,{'ho_ten':None}); self.assertEqual(usage['total_tokens'],110)
            key,payload=op.call_args.args
            self.assertEqual(key,'fake-key'); self.assertEqual(payload['response_format'],{'type':'json_object'}); self.assertNotIn('tools',payload)
    def test_no_key_or_oversize_no_network(self):
        with patch('logic.hybrid_extraction_logic._request_groq') as op:
            with self.assertRaises(AIError): groq_extract('x',SCHEMAS['cv'],['ho_ten'],'')
            with self.assertRaises(AIError): groq_extract('x'*(MAX_AI_CHARS+1),SCHEMAS['cv'],['ho_ten'],'fake')
            op.assert_not_called()
    def test_malformed_response(self):
        with patch('logic.hybrid_extraction_logic._request_groq', return_value={'choices':[{'finish_reason':'stop','message':{'content':'not-json'}}]}):
            with self.assertRaises(AIError): groq_extract('x',SCHEMAS['cv'],['ho_ten'],'fake')
    def test_sdk_options_and_1010(self):
        import sys, types
        from logic.hybrid_extraction_logic import _request_groq
        class StatusError(Exception):
            status_code=403
            response=types.SimpleNamespace(text='error code: 1010')
        sdk=types.SimpleNamespace(Groq=MagicMock(), APIStatusError=StatusError, APIConnectionError=type('ConnectionError',(Exception,),{}))
        with patch.dict(sys.modules, {'groq':sdk}):
            create=sdk.Groq.return_value.__enter__.return_value.chat.completions.create
            create.return_value.model_dump.return_value={'choices':[]}
            self.assertEqual(_request_groq('fake',{'model':'demo'}),{'choices':[]})
            self.assertEqual(sdk.Groq.call_args.kwargs['max_retries'],0)
            self.assertFalse(sdk.Groq.call_args.kwargs['http_client'].follow_redirects)
            create.side_effect=StatusError()
            with self.assertRaisesRegex(AIError,'Cloudflare 1010'):
                _request_groq('fake',{'model':'demo'})

if __name__=='__main__': unittest.main()
