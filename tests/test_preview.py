import shutil, subprocess, tempfile, unittest
from pathlib import Path
from framesafe.preview import thumbnail
from framesafe.core import copy_tree
class ThumbnailTests(unittest.TestCase):
    def test_nonmedia_and_outside_path(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'source'; src.mkdir()
            (src/'test.txt').write_text('test')
            (Path(t)/'outside.png').write_bytes(b'no')
            self.assertIsNone(thumbnail(src,'test.txt'))
            self.assertIsNone(thumbnail(src,'../outside.png'))
    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg optional")
    def test_actual_video_thumbnail_no_source_changes(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'source';src.mkdir()
            clip=src/'synthetic.mp4'
            subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','lavfi','-i','color=c=teal:s=320x180:r=24','-t','0.1','-c:v','mpeg4',str(clip)],check=True)
            old=clip.read_bytes()
            thumb=thumbnail(src,'synthetic.mp4')
            self.assertIsNotNone(thumb)
            self.assertTrue(thumb.startswith(b'\x89PNG\r\n\x1a\n'))
            self.assertEqual(clip.read_bytes(),old)
            r=copy_tree(src,Path(t)/'dest')
            self.assertEqual(r['status'],'verified',r)
            self.assertEqual((Path(t)/'dest'/'synthetic.mp4').read_bytes(),old)
if __name__=='__main__':unittest.main()
