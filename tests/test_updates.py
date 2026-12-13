"""No network or real program execution: release metadata and ZIPs are local."""
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile
from funtime_finance.updates import (
    REPOSITORY,Release,UpdateError,UpdateCancelled,version_tuple,validate_https,
    release_from_metadata,check_latest,download_and_prepare,extract_bundle,
    activate_installation,active_executable,launch_installed,MAX_METADATA,MARKER)

def metadata(version='1.2.0',platform='windows-x64',content=b'archive'):
    name=f'FunTimeFinance-{version}-{platform}.zip'
    return {'tag_name':'v'+version,'draft':False,'prerelease':False,'body':'Описание версии',
            'assets':[{'name':name,'state':'uploaded','size':len(content),
                       'digest':'sha256:'+hashlib.sha256(content).hexdigest(),
                       'browser_download_url':f'https://github.com/{REPOSITORY}/releases/download/v{version}/{name}'}]}

def zip_bytes(entries=None,target='windows-x64'):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        exe='FunTimeFinance.exe' if target=='windows-x64' else 'FunTimeFinance'
        for name,content in (entries or [(f'FunTimeFinance/{exe}',b'fake executable'),('FunTimeFinance/_internal/runtime.bin',b'fake runtime')]):z.writestr(name,content)
    return stream.getvalue()

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.data=self.root/'data with spaces'
        self.data.mkdir()
        self.db=self.data/'finance.db'
        self.db.write_bytes(b'untouched user database')

    def tearDown(self):self.temp.cleanup()

    def release(self,payload,target='windows-x64'):
        return release_from_metadata(metadata(platform=target,content=payload),'1.1.0',target)

    def prepare(self,payload=None,target=None):
        target=target or ('windows-x64' if os.name=='nt' else 'linux-x64')
        payload=payload or zip_bytes(target=target)
        release=self.release(payload,target)
        with patch('funtime_finance.updates.open_https',return_value=io.BytesIO(payload)):
            installed=download_and_prepare(release,self.data)
        return installed

    def test_semantic_versions_and_no_downgrades(self):
        self.assertGreater(version_tuple('v1.10.0'),version_tuple('1.9.99'))
        for version in ('','latest','1.2','01.2.3','1.2.3-beta','1.2.3/../x'):
            with self.assertRaises(UpdateError):version_tuple(version)
        for current in ('1.2.0','2.0.0'):
            self.assertIsNone(release_from_metadata(metadata(),current,'windows-x64'))

    def test_selects_uploaded_platform_asset_with_digest(self):
        raw=metadata()
        release=release_from_metadata(raw,'1.1.0','windows-x64')
        self.assertEqual(release.version,'1.2.0')
        self.assertEqual(release.sha256,hashlib.sha256(b'archive').hexdigest())
        with self.assertRaises(UpdateError):release_from_metadata(raw,'1.1.0','linux-x64')

    def test_installer_asset_does_not_change_portable_update_selection(self):
        raw=metadata()
        raw['assets'].insert(0,{'name':'FunTimeFinance-1.2.0-windows-x64-setup.exe','state':'uploaded','size':100,'digest':None})
        release=release_from_metadata(raw,'1.1.0','windows-x64')
        self.assertTrue(release.url.endswith('FunTimeFinance-1.2.0-windows-x64.zip'))

    def test_drafts_prereleases_wrong_hosts_and_missing_hash_rejected(self):
        for change in ({'draft':True},{'prerelease':True},{'tag_name':'not a version'}):
            with self.assertRaises(UpdateError):release_from_metadata(dict(metadata(),**change),'1.1.0','windows-x64')
        for change in ({'digest':None},{'digest':'sha256:123'},{'size':True},{'size':-1},{'state':'new'},{'browser_download_url':'https://evil.example/update.zip'}):
            raw=metadata();raw['assets'][0].update(change)
            with self.assertRaises(UpdateError):release_from_metadata(raw,'1.1.0','windows-x64')

    def test_https_allowlist_blocks_redirect_to_other_hosts(self):
        for url in ('http://github.com/file','https://github.com.evil.example/file','file:///tmp/file','https://user:pass@github.com/file','https://github.com:444/file'):
            with self.assertRaises(UpdateError):validate_https(url)
        self.assertEqual(validate_https('https://release-assets.githubusercontent.com/file'),'https://release-assets.githubusercontent.com/file')

    def test_metadata_fetch_and_size_limit(self):
        with patch('funtime_finance.updates.open_https',return_value=io.BytesIO(json.dumps(metadata()).encode())):
            self.assertEqual(check_latest('1.1.0','windows-x64').version,'1.2.0')
        for payload in (b'not json',b'x'*(MAX_METADATA+1)):
            with patch('funtime_finance.updates.open_https',return_value=io.BytesIO(payload)):
                with self.assertRaises(UpdateError):check_latest('1.1.0','windows-x64')

    def test_download_verifies_and_stages_without_changing_database(self):
        installed=self.prepare()
        self.assertTrue(installed.executable.is_file())
        self.assertTrue(installed.executable.resolve().is_relative_to((self.data/'app-versions').resolve()))
        self.assertFalse((self.data/'current-version.json').exists())
        self.assertEqual(self.db.read_bytes(),b'untouched user database')
        self.assertEqual(list((self.data/'updates').iterdir()),[])

    def test_corrupt_truncated_or_oversized_download_is_not_installed(self):
        payload=zip_bytes();good=self.release(payload)
        for bad in (replace(good,sha256='0'*64),replace(good,size=len(payload)+1),replace(good,size=len(payload)-1)):
            with patch('funtime_finance.updates.open_https',return_value=io.BytesIO(payload)):
                with self.assertRaises(UpdateError):download_and_prepare(bad,self.data)
        self.assertFalse((self.data/'app-versions').exists())
        self.assertEqual(self.db.read_bytes(),b'untouched user database')

    def test_download_cannot_be_retargeted_to_another_repository(self):
        release=self.release(zip_bytes())
        wrong=replace(release,url=release.url.replace(REPOSITORY,'other/project'))
        with patch('funtime_finance.updates.open_https') as network:
            with self.assertRaises(UpdateError):download_and_prepare(wrong,self.data)
        network.assert_not_called()

    def test_cancel_does_not_launch_or_install(self):
        release=self.release(zip_bytes())
        with patch('funtime_finance.updates.open_https') as network:
            with self.assertRaises(UpdateCancelled):download_and_prepare(release,self.data,cancel=lambda:True)
        network.assert_not_called()
        self.assertEqual(self.db.read_bytes(),b'untouched user database')

    def test_traversal_absolute_devices_and_user_data_rejected(self):
        for name in ('../escape','FunTimeFinance/../escape','/absolute','C:/escape','FunTimeFinance\\escape','Other/app.exe','FunTimeFinance/CON.txt','FunTimeFinance/trailing.','FunTimeFinance/finance.db','FunTimeFinance/application.log'):
            archive=self.root/'bad.zip'
            archive.write_bytes(zip_bytes([(name,b'bad')]))
            with self.assertRaises(UpdateError,msg=name):extract_bundle(archive,self.root/'unpack','windows-x64')
            self.assertFalse((self.root/'escape').exists())
        self.assertEqual(self.db.read_bytes(),b'untouched user database')

    def test_symlink_and_duplicate_case_insensitive_paths_rejected(self):
        archive=self.root/'bad.zip'
        with zipfile.ZipFile(archive,'w') as z:
            entry=zipfile.ZipInfo('FunTimeFinance/link')
            entry.external_attr=(stat.S_IFLNK|0o777)<<16
            z.writestr(entry,'../../finance.db')
        with self.assertRaises(UpdateError):extract_bundle(archive,self.root/'unpack','windows-x64')
        archive.write_bytes(zip_bytes([('FunTimeFinance/a',b'a'),('FunTimeFinance/A',b'b')]))
        with self.assertRaises(UpdateError):extract_bundle(archive,self.root/'unpack','windows-x64')

    def test_missing_executable_and_low_disk_space_rejected(self):
        archive=self.root/'incomplete.zip'
        archive.write_bytes(zip_bytes([('FunTimeFinance/readme.txt',b'text')]))
        with self.assertRaises(UpdateError):extract_bundle(archive,self.root/'unpack','windows-x64')
        archive.write_bytes(zip_bytes())
        with patch('funtime_finance.updates.shutil.disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaises(UpdateError):extract_bundle(archive,self.root/'other','windows-x64')

    def test_activation_redirects_only_to_successfully_started_newer_installation(self):
        installed=self.prepare()
        self.assertIsNone(active_executable(self.data,'1.1.0'))
        activate_installation(self.data,installed.executable,installed.version)
        self.assertEqual(active_executable(self.data,'1.1.0'),installed.executable.resolve())
        self.assertIsNone(active_executable(self.data,'1.2.0'))
        self.assertIsNone(active_executable(self.data,'1.3.0'))
        self.assertEqual(self.db.read_bytes(),b'untouched user database')

    def test_tampered_pointer_or_marker_never_runs_outside_installations(self):
        pointer=self.data/'current-version.json'
        outside=self.root/('FunTimeFinance.exe' if os.name=='nt' else 'FunTimeFinance')
        outside.write_bytes(b'never run')
        for content in ('broken',json.dumps({'version':'1.2.0','executable':str(outside)})):
            pointer.write_text(content)
            self.assertIsNone(active_executable(self.data,'1.1.0'))
        installed=self.prepare()
        activate_installation(self.data,installed.executable,installed.version)
        for malformed in ('{}','[]','null','"invalid"','{"version":"1.2.0","sha256":123}'):
            (installed.executable.parent/MARKER).write_text(malformed)
            self.assertIsNone(active_executable(self.data,'1.1.0'))

    def test_failed_activation_preserves_previous_pointer(self):
        installed=self.prepare()
        activate_installation(self.data,installed.executable,installed.version)
        before=(self.data/'current-version.json').read_bytes()
        with self.assertRaises(UpdateError):activate_installation(self.data,installed.executable,'9.9.9')
        self.assertEqual((self.data/'current-version.json').read_bytes(),before)

    def test_launch_passes_data_directory_as_arguments_and_waits_for_old_lock(self):
        installed=self.prepare()
        with patch('funtime_finance.updates.subprocess.Popen') as process:
            launch_installed(installed,self.data,Path('my game')/'latest.log')
        args=process.call_args.args[0]
        self.assertEqual(args[0],str(installed.executable.resolve()))
        self.assertEqual(args[args.index('--data-dir')+1],str(self.data.resolve()))
        self.assertIn('--wait-for-update',args)
        self.assertIn('--activate-update',args)
        self.assertEqual(args[-1],str(Path('my game')/'latest.log'))
        self.assertNotIn('shell',process.call_args.kwargs)

if __name__=='__main__':unittest.main()
