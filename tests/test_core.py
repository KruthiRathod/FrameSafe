import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from framesafe.core import copy_tree, write_report, TransferError

class TransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name).resolve()
        self.src=self.base/'source'; self.dst=self.base/'destination'
        self.src.mkdir()
    def tearDown(self): self.tmp.cleanup()
    def test_nested_tree(self):
        (self.src/'DCIM').mkdir(); (self.src/'emptydir').mkdir()
        payload=bytes(range(256))*9000
        (self.src/'DCIM'/'camera.MP4').write_bytes(payload)
        (self.src/'metadata.xml').write_text('test')
        r=copy_tree(self.src,self.dst)
        self.assertEqual(r['status'],'verified',r)
        self.assertEqual(r['total_files'],2)
        self.assertEqual((self.dst/'DCIM'/'camera.MP4').read_bytes(),payload)
        self.assertEqual(next(f['sha256'] for f in r['files'] if f['path']=='DCIM/camera.MP4'),hashlib.sha256(payload).hexdigest())
        self.assertTrue((self.dst/'emptydir').is_dir())
        self.assertEqual((self.src/'DCIM'/'camera.MP4').read_bytes(),payload)
    def test_empty_file(self):
        (self.src/'empty').touch()
        r=copy_tree(self.src,self.dst); self.assertEqual(r['status'],'verified',r)
        self.assertEqual(r['files'][0]['sha256'],hashlib.sha256(b'').hexdigest())
    def test_already_verified(self):
        (self.src/'a').write_bytes(b'x')
        self.assertEqual(copy_tree(self.src,self.dst)['status'],'verified')
        r=copy_tree(self.src,self.dst)
        self.assertEqual(r['files'][0]['status'],'already_verified')
    def test_conflict(self):
        (self.src/'a').write_bytes(b'x'); self.dst.mkdir(); (self.dst/'a').write_bytes(b'y')
        r=copy_tree(self.src,self.dst)
        self.assertEqual(r['status'],'failed')
        self.assertEqual((self.dst/'a').read_bytes(),b'y')
        self.assertEqual((self.src/'a').read_bytes(),b'x')
    def test_same_root(self):
        self.assertEqual(copy_tree(self.src,self.src)['status'],'failed')
    def test_nested_destination(self):
        d=self.src/'nested'
        self.assertEqual(copy_tree(self.src,d)['status'],'failed')
        self.assertFalse(d.exists())
    def test_parent_destination(self):
        self.assertEqual(copy_tree(self.src,self.base)['status'],'failed')
    def test_cancel_before_copy(self):
        (self.src/'a').write_bytes(b'y')
        self.assertEqual(copy_tree(self.src,self.dst,cancel=lambda:True)['status'],'cancelled')
        self.assertFalse(self.dst.exists())
    def test_cancel_during_copy(self):
        (self.src/'a').write_bytes(b'x'*3000000)
        stop=[False]
        def event(p):
            if p['phase']=='copying': stop[0]=True
        r=copy_tree(self.src,self.dst,cancel=lambda:stop[0],progress=event)
        self.assertEqual(r['status'],'cancelled')
        self.assertFalse((self.dst/'a').exists())
        self.assertEqual(list(self.dst.glob('*.part')),[])
        self.assertEqual(copy_tree(self.src,self.dst)['status'],'verified')
    def test_modified_source(self):
        path=self.src/'a'; path.write_bytes(b'x'*3000000)
        def event(p):
            if p['phase']=='copying': path.write_bytes(b'new')
        r=copy_tree(self.src,self.dst,progress=event)
        self.assertEqual(r['status'],'failed',r)
        self.assertFalse((self.dst/'a').exists())
    def test_corrupt_temporary_copy(self):
        (self.src/'a').write_bytes(b'x'*1200000)
        changed=[False]
        def event(p):
            if p['phase']=='copying' and not changed[0]:
                tmp=next(self.dst.glob('.framesafe-*.part'))
                with tmp.open('r+b') as f: f.write(b'Z')
                changed[0]=True
        # Windows may disallow opening a file already held by a writer; test
        # corruption through a digest perturbation there.
        if os.name=='nt':
            from framesafe import core
            real=core._digest
            def bad(path,*a,**kw):
                h,s=real(path,*a,**kw)
                return ('0'*64,s) if path.suffix=='.part' else (h,s)
            with patch.object(core,'_digest',side_effect=bad):
                r=copy_tree(self.src,self.dst)
        else:
            r=copy_tree(self.src,self.dst,progress=event)
        self.assertEqual(r['status'],'failed',r)
        self.assertFalse((self.dst/'a').exists())
    def test_symlink_rejected(self):
        (self.src/'a').write_bytes(b'x')
        try: (self.src/'alias').symlink_to(self.src/'a')
        except OSError: self.skipTest('symlink creation unavailable')
        self.assertEqual(copy_tree(self.src,self.dst)['status'],'failed')
        self.assertFalse(self.dst.exists())
    def test_dest_link_rejected(self):
        (self.src/'a').write_bytes(b'x'); self.dst.mkdir()
        original=self.base/'outside'; original.write_bytes(b'x')
        try: (self.dst/'a').symlink_to(original)
        except OSError: self.skipTest('symlink creation unavailable')
        self.assertEqual(copy_tree(self.src,self.dst)['status'],'failed')
    def test_publish_collision(self):
        (self.src/'a').write_bytes(b'x')
        def event(p):
            if p['phase']=='verifying copy' and not (self.dst/'a').exists():
                (self.dst/'a').write_bytes(b'other')
        r=copy_tree(self.src,self.dst,progress=event)
        self.assertEqual(r['status'],'failed',r)
        self.assertEqual((self.dst/'a').read_bytes(),b'other')
    def test_report_no_overwrite_no_source_write(self):
        (self.src/'a').write_bytes(b'a')
        r=copy_tree(self.src,self.dst)
        report=self.base/'report.json'
        write_report(r,report)
        self.assertEqual(json.loads(report.read_text())['status'],'verified')
        with self.assertRaises(FileExistsError): write_report(r,report)
        with self.assertRaises(TransferError): write_report(r,self.src/'report.json')
        self.assertFalse((self.src/'report.json').exists())
    def test_new_source_detected(self):
        (self.src/'a').write_bytes(b'x')
        def event(p):
            if p['phase']=='verified': (self.src/'b').write_bytes(b'new')
        r=copy_tree(self.src,self.dst,progress=event)
        self.assertEqual(r['status'],'failed',r)
        self.assertEqual((self.dst/'a').read_bytes(),b'x')
    def test_directory_conflict(self):
        (self.src/'sub').mkdir(); self.dst.mkdir(); (self.dst/'sub').write_bytes(b'x')
        self.assertEqual(copy_tree(self.src,self.dst)['status'],'failed')

if __name__=='__main__': unittest.main()
