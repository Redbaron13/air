import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch

from pipeline.air import publish


class PublicRelease(unittest.TestCase):
    def test_pinned_bytes_before_upload_and_remote_verification(self):
        with TemporaryDirectory() as d:
            src=Path(d)/"sample.webp";src.write_bytes(b"derivative")
            copies=[dict(path=str(src),object_key="bam/web/stills/job/1.webp",sha256=hashlib.sha256(src.read_bytes()).hexdigest())]
            client=Mock()
            client.get_object.side_effect=lambda **kw:{"Body":io.BytesIO(b"derivative")}
            sdk=Mock();sdk.client.return_value=client
            creds=dict(endpoint="test",bucket="test",access_key="test",secret_key="test")
            with patch.dict("sys.modules",{"boto3":sdk}):
                self.assertEqual(publish._upload(creds,copies),1)
                client.get_object.side_effect=lambda **kw:{"Body":io.BytesIO(b"damaged")}
                with self.assertRaisesRegex(RuntimeError,"Remote"):publish._upload(creds,copies)
                client.upload_fileobj.reset_mock();src.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError,"differs"):publish._upload(creds,copies)
                client.upload_fileobj.assert_not_called()
