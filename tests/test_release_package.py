import hashlib
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from scripts.package_release import package_release
from funtime_finance import __version__
from funtime_finance.updates import extract_bundle

class ReleasePackageTests(unittest.TestCase):
    def test_archive_manifest_and_updater_layout_agree(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            bundle=root/'program'
            (bundle/'_internal').mkdir(parents=True)
            (bundle/'_internal/runtime.bin').write_bytes(b'runtime')
            (bundle/'FunTimeFinance.exe').write_bytes(b'program')
            archive=package_release(bundle,root/'release','windows-x64')
            self.assertEqual(archive.name,f'FunTimeFinance-{__version__}-windows-x64.zip')
            manifest=json.loads((archive.parent/'manifest-windows-x64.json').read_text())
            self.assertEqual(manifest['sha256'],hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertEqual(manifest['size'],archive.stat().st_size)
            unpacked=extract_bundle(archive,root/'unpacked','windows-x64')
            self.assertEqual((unpacked/'FunTimeFinance.exe').read_bytes(),b'program')

    def test_packaging_rejects_user_database(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            bundle=root/'program'
            (bundle/'_internal').mkdir(parents=True)
            (bundle/'FunTimeFinance.exe').write_bytes(b'program')
            (bundle/'finance.db').write_bytes(b'private data')
            with self.assertRaisesRegex(ValueError,'User data'):
                package_release(bundle,root/'release','windows-x64')
            self.assertFalse((root/'release').exists())

    @unittest.skipUnless(os.name=='posix','Linux library symlink packaging')
    def test_internal_linux_library_links_become_regular_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            bundle=root/'program'
            (bundle/'_internal').mkdir(parents=True)
            (bundle/'FunTimeFinance').write_bytes(b'program')
            library=bundle/'_internal/library.so.1'
            library.write_bytes(b'library')
            (bundle/'_internal/library.so').symlink_to('library.so.1')
            archive=package_release(bundle,root/'release','linux-x64')
            with zipfile.ZipFile(archive) as z:
                info=z.getinfo('FunTimeFinance/_internal/library.so')
                self.assertEqual(stat.S_IFMT(info.external_attr>>16),stat.S_IFREG)
            unpacked=extract_bundle(archive,root/'unpacked','linux-x64')
            self.assertEqual((unpacked/'_internal/library.so').read_bytes(),b'library')

if __name__=='__main__':unittest.main()
