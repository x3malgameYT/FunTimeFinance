import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from funtime_finance import __version__
from scripts.build_installer import build_installer
from scripts.test_installer import test_installer as run_installer_test

class InstallerPackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.bundle=self.root/'program with spaces'
        (self.bundle/'_internal').mkdir(parents=True)
        (self.bundle/'FunTimeFinance.exe').write_bytes(b'program')
        self.output=self.root/'release with spaces'
        self.output.mkdir()
        self.zip_name=f'FunTimeFinance-{__version__}-windows-x64.zip'
        (self.output/self.zip_name).write_bytes(b'portable archive')
        self.checksums=self.output/'SHA256SUMS-windows-x64.txt'
        self.zip_line=f'{hashlib.sha256(b"portable archive").hexdigest()}  {self.zip_name}\n'
        self.checksums.write_text(self.zip_line,encoding='ascii')

    def tearDown(self):self.temp.cleanup()

    def test_setup_and_zip_are_preserved_with_both_checksums(self):
        expected=self.output/f'FunTimeFinance-{__version__}-windows-x64-setup.exe'
        def compile(args,**kwargs):
            self.assertIn(f'/DBundleDir={self.bundle.resolve()}',args)
            self.assertIn(f'/DOutputDir={self.output.resolve()}',args)
            self.assertTrue(kwargs['check'])
            self.assertNotIn('shell',kwargs)
            expected.write_bytes(b'compiled installer')
        with patch('scripts.build_installer.subprocess.run',side_effect=compile):
            actual=build_installer(self.bundle,self.output,self.root/'ISCC.exe')
        self.assertEqual(actual,expected.resolve())
        self.assertEqual((self.output/self.zip_name).read_bytes(),b'portable archive')
        self.assertIn(self.zip_line.strip(),self.checksums.read_text())
        self.assertIn(hashlib.sha256(b'compiled installer').hexdigest(),self.checksums.read_text())
        manifest=json.loads((self.output/'manifest-windows-installer.json').read_text())
        self.assertEqual(manifest['type'],'per-user-installer')
        self.assertEqual(manifest['version'],__version__)

    def test_installer_cannot_package_user_data(self):
        (self.bundle/'finance.db').write_bytes(b'private data')
        with patch('scripts.build_installer.subprocess.run') as compiler:
            with self.assertRaisesRegex(ValueError,'User data'):build_installer(self.bundle,self.output,self.root/'ISCC.exe')
        compiler.assert_not_called()

    def test_portable_zip_is_required_before_building_setup(self):
        (self.output/self.zip_name).unlink()
        with patch('scripts.build_installer.subprocess.run') as compiler:
            with self.assertRaisesRegex(ValueError,'portable ZIP'):build_installer(self.bundle,self.output,self.root/'ISCC.exe')
        compiler.assert_not_called()

    def test_destructive_installer_test_refuses_a_user_computer(self):
        with patch.dict(os.environ,{'GITHUB_ACTIONS':'false','RUNNER_OS':'Windows'}):
            with self.assertRaisesRegex(RuntimeError,'disposable'):run_installer_test(self.root/'never executed.exe')

if __name__=='__main__':unittest.main()
