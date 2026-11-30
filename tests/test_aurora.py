import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aurora

class AuroraTests(unittest.TestCase):
    def test_release_is_dynamic_and_selects_standard_apk(self):
        version='9.12.3'
        tag,url=aurora.release_asset({'tag_name':version,'description':'[AuroraStore-'+version+'.apk](/uploads/abc123/AuroraStore-'+version+'.apk)'})
        self.assertEqual(tag,version)
        self.assertEqual(url,'https://gitlab.com/api/v4/projects/6922885/uploads/abc123/AuroraStore-'+version+'.apk')
    def test_prerelease_and_nonstandard_attachment_rejected(self):
        for value in ({'tag_name':'4.9.0-beta'}, {'tag_name':'4.9.0','upcoming_release':True},
                      {'tag_name':'4.9.0','description':'[AuroraStore-hw-4.9.0.apk](/uploads/abc/AuroraStore-hw-4.9.0.apk)'}):
            with self.assertRaises(ValueError):aurora.release_asset(value)
