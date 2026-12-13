"""Opt-in GitHub Releases updates. No credentials, telemetry or background HTTP.

New versions are installed beside the current app, never over user data or a
running executable. GitHub's SHA-256 asset digest is mandatory. This verifies
download integrity over HTTPS, not an independent publisher signature.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
import zipfile

REPOSITORY = 'x3malgameYT/FunTimeFinance'
RELEASES_URL = f'https://github.com/{REPOSITORY}/releases'
LATEST_URL = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
MAX_DOWNLOAD = 512 * 1024 * 1024
MAX_UNPACKED = 2 * 1024 * 1024 * 1024
MAX_METADATA = 2 * 1024 * 1024
ALLOWED_HOSTS = frozenset({'api.github.com', 'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'})
MARKER = '.funtime-install.json'

class UpdateError(ValueError):
    pass

class UpdateCancelled(UpdateError):
    pass

def version_tuple(value):
    if not isinstance(value,str) or len(value)>32 or not re.fullmatch(r'v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)',value):
        raise UpdateError('Некорректная версия релиза')
    return tuple(int(n) for n in value.removeprefix('v').split('.'))

def platform_key():
    if platform.machine().lower() not in ('amd64','x86_64'):
        raise UpdateError('Готовые обновления пока доступны только для x64')
    if sys.platform=='win32':return 'windows-x64'
    if sys.platform.startswith('linux'):return 'linux-x64'
    raise UpdateError('Обновления поддерживаются на Windows и Linux')

def validate_https(url):
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.hostname not in ALLOWED_HOSTS or parsed.username or parsed.password or parsed.port not in (None,443):
        raise UpdateError('Недопустимый адрес сервера обновлений')
    return url

class SafeRedirects(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        validate_https(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def open_https(url):
    validate_https(url)
    request=Request(url,headers={'User-Agent':'FunTimeFinance-updater','Accept':'application/vnd.github+json' if urlparse(url).hostname=='api.github.com' else 'application/octet-stream'})
    try:
        return build_opener(SafeRedirects()).open(request,timeout=20)
    except HTTPError as exc:
        if exc.code==404:raise UpdateError('Опубликованный релиз пока не найден') from None
        if exc.code in (403,429):raise UpdateError('GitHub временно ограничил запросы. Попробуйте позже') from None
        raise UpdateError(f'Сервер обновлений вернул HTTP {exc.code}') from None
    except (URLError,TimeoutError,OSError) as exc:
        raise UpdateError('Не удалось связаться с GitHub. Проверьте подключение к интернету') from exc

@dataclass(frozen=True)
class Release:
    version: str
    platform: str
    url: str
    size: int
    sha256: str
    release_url: str
    notes: str = ''

@dataclass(frozen=True)
class InstalledUpdate:
    version: str
    executable: Path
    sha256: str

def release_from_metadata(metadata,current_version,target_platform=None):
    if not isinstance(metadata,dict) or metadata.get('draft') or metadata.get('prerelease'):
        raise UpdateError('Стабильный опубликованный релиз не найден')
    tag=metadata.get('tag_name')
    remote=version_tuple(tag)
    if remote<=version_tuple(current_version):return None
    version=tag.removeprefix('v')
    target_platform=target_platform or platform_key()
    if target_platform not in ('windows-x64','linux-x64'):raise UpdateError('Неподдерживаемая платформа')
    name=f'FunTimeFinance-{version}-{target_platform}.zip'
    assets=metadata.get('assets',[])
    if not isinstance(assets,list):raise UpdateError('Некорректный список файлов релиза')
    matches=[a for a in assets if isinstance(a,dict) and a.get('name')==name and a.get('state')=='uploaded']
    if len(matches)!=1:raise UpdateError('Готовая сборка для этой системы ещё не опубликована')
    asset=matches[0]
    digest=asset.get('digest','')
    if not isinstance(digest,str) or not re.fullmatch(r'sha256:[0-9a-fA-F]{64}',digest):
        raise UpdateError('У релиза нет контрольной суммы SHA-256. Установка отменена')
    size=asset.get('size')
    if type(size) is not int or not 0<size<=MAX_DOWNLOAD:raise UpdateError('Недопустимый размер обновления')
    url=asset.get('browser_download_url','')
    expected=f'https://github.com/{REPOSITORY}/releases/download/{tag}/{name}'
    if url!=expected:raise UpdateError('Адрес файла не принадлежит этому релизу')
    validate_https(url)
    return Release(version,target_platform,url,size,digest[7:].lower(),f'{RELEASES_URL}/tag/{tag}',str(metadata.get('body') or '')[:16000])

def check_latest(current_version,target_platform=None):
    with open_https(LATEST_URL) as response:
        content=response.read(MAX_METADATA+1)
    if len(content)>MAX_METADATA:raise UpdateError('Ответ сервера обновлений слишком большой')
    try:metadata=json.loads(content)
    except (ValueError,UnicodeError) as exc:raise UpdateError('Некорректный ответ GitHub') from exc
    return release_from_metadata(metadata,current_version,target_platform)

def _cancelled(cancel):
    if cancel and cancel():raise UpdateCancelled('Обновление отменено')

def _validate_member(name,platform_name):
    if name=='install-linux.sh' and platform_name=='linux-x64':return None
    if not name or '\\' in name or ':' in name or '\x00' in name or name.startswith('/'):
        raise UpdateError('Архив содержит небезопасный путь')
    parts=name.rstrip('/').split('/')
    reserved={'CON','PRN','AUX','NUL'}|{f'COM{i}' for i in range(1,10)}|{f'LPT{i}' for i in range(1,10)}
    for part in parts:
        if part in ('','.','..') or part.rstrip(' .')!=part or any(c in part for c in '<>"|?*') or part.split('.')[0].upper() in reserved:
            raise UpdateError('Архив содержит небезопасное имя файла')
    if parts[0]!='FunTimeFinance':raise UpdateError('Неверная структура архива приложения')
    if parts[-1]==MARKER or parts[-1].lower().endswith(('.db','.sqlite','.sqlite3','.log','-wal','-shm')):
        raise UpdateError('В дистрибутиве обнаружены пользовательские данные')
    return parts

def extract_bundle(archive_path,destination,target_platform,cancel=None):
    destination=Path(destination).resolve()
    with zipfile.ZipFile(archive_path) as archive:
        entries=archive.infolist()
        if not entries or len(entries)>20000:raise UpdateError('Недопустимое количество файлов в архиве')
        total=0
        seen=set()
        checked=[]
        for entry in entries:
            _cancelled(cancel)
            parts=_validate_member(entry.filename,target_platform)
            if parts is None:continue
            key='/'.join(parts).casefold()
            if key in seen:raise UpdateError('Архив содержит повторяющиеся пути')
            seen.add(key)
            mode=stat.S_IFMT(entry.external_attr>>16)
            if mode not in (0,stat.S_IFREG,stat.S_IFDIR):raise UpdateError('Ссылки и специальные файлы в обновлениях запрещены')
            if entry.flag_bits&1:raise UpdateError('Зашифрованные архивы не поддерживаются')
            total+=entry.file_size
            if total>MAX_UNPACKED:raise UpdateError('Распакованное обновление слишком велико')
            checked.append((entry,parts))
        if shutil.disk_usage(destination.parent).free<total+64*1024*1024:
            raise UpdateError('Недостаточно свободного места для обновления')
        destination.mkdir(parents=True,exist_ok=False)
        for entry,parts in checked:
            _cancelled(cancel)
            path=destination.joinpath(*parts)
            if not path.resolve().is_relative_to(destination):raise UpdateError('Выход за каталог установки')
            if entry.is_dir():path.mkdir(parents=True,exist_ok=True);continue
            path.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(entry) as source,path.open('xb') as target:
                while chunk:=source.read(131072):
                    _cancelled(cancel)
                    target.write(chunk)
        bundle=destination/'FunTimeFinance'
        executable=bundle/('FunTimeFinance.exe' if target_platform=='windows-x64' else 'FunTimeFinance')
        if not executable.is_file() or not executable.stat().st_size or not (bundle/'_internal').is_dir():
            raise UpdateError('В обновлении нет полного приложения')
        if target_platform=='linux-x64':executable.chmod(0o755)
        return bundle

def download_and_prepare(release,data_dir,progress=None,cancel=None):
    """Download and stage into a fresh folder; the active program stays intact."""
    version_tuple(release.version)
    if release.platform not in ('windows-x64','linux-x64'):raise UpdateError('Неподдерживаемая платформа')
    parsed=urlparse(validate_https(release.url))
    prefix=f'/{REPOSITORY}/releases/download/'
    name=f'FunTimeFinance-{release.version}-{release.platform}.zip'
    parts=parsed.path.removeprefix(prefix).split('/')
    if parsed.hostname!='github.com' or not parsed.path.startswith(prefix) or len(parts)!=2 or parts[1]!=name or version_tuple(parts[0])!=version_tuple(release.version) or parsed.query or parsed.fragment:
        raise UpdateError('Недопустимый адрес файла релиза')
    if not re.fullmatch('[0-9a-f]{64}',release.sha256) or not 0<release.size<=MAX_DOWNLOAD:
        raise UpdateError('Некорректные параметры обновления')
    data_dir=Path(data_dir).resolve()
    scratch=data_dir/'updates'
    scratch.mkdir(parents=True,exist_ok=True)
    _cancelled(cancel)
    with tempfile.TemporaryDirectory(prefix='staging-',dir=scratch) as directory:
        directory=Path(directory)
        download=directory/'update.zip'
        received=0
        digest=hashlib.sha256()
        with open_https(release.url) as response,download.open('xb') as target:
            while chunk:=response.read(131072):
                _cancelled(cancel)
                received+=len(chunk)
                if received>release.size:raise UpdateError('Размер скачанного файла не совпадает с релизом')
                digest.update(chunk)
                target.write(chunk)
                if progress:progress(min(85,int(received/release.size*85)))
        if received!=release.size or not hmac.compare_digest(digest.hexdigest(),release.sha256):
            raise UpdateError('Контрольная сумма обновления не совпала. Установка отменена')
        _cancelled(cancel)
        if progress:progress(90)
        try:bundle=extract_bundle(download,directory/'unpacked',release.platform,cancel)
        except (zipfile.BadZipFile,RuntimeError) as exc:raise UpdateError('Повреждённый архив обновления') from exc
        _cancelled(cancel)
        versions=data_dir/'app-versions'
        versions.mkdir(exist_ok=True)
        installation=Path(tempfile.mkdtemp(prefix=f'{release.version}-{release.sha256[:8]}-',dir=versions))
        target=installation/'FunTimeFinance'
        try:
            bundle.rename(target)
            (target/MARKER).write_text(json.dumps({'version':release.version,'sha256':release.sha256}),encoding='utf-8')
        except Exception:
            shutil.rmtree(installation)
            raise
        executable=target/('FunTimeFinance.exe' if release.platform=='windows-x64' else 'FunTimeFinance')
        if progress:progress(100)
        return InstalledUpdate(release.version,executable,release.sha256)

def _read_json_file(path):
    with Path(path).open('rb') as f:content=f.read(4097)
    if len(content)>4096:raise UpdateError('Некорректный указатель версии')
    return json.loads(content)

def validate_installation(data_dir,executable,version):
    data_dir=Path(data_dir).resolve()
    executable=Path(executable).resolve()
    expected_name='FunTimeFinance.exe' if os.name=='nt' else 'FunTimeFinance'
    if not executable.is_relative_to(data_dir/'app-versions') or executable.name!=expected_name or not executable.is_file():
        raise UpdateError('Исполняемый файл находится вне каталога обновлений')
    marker=_read_json_file(executable.parent/MARKER)
    if not isinstance(marker,dict) or marker.get('version')!=version or not isinstance(marker.get('sha256'),str) or not re.fullmatch('[0-9a-f]{64}',marker['sha256']):
        raise UpdateError('Не удалось подтвердить установленную версию')
    version_tuple(version)
    return executable

def activate_installation(data_dir,executable,version):
    """Called by a successfully started new GUI, not by the downloading process."""
    data_dir=Path(data_dir).resolve()
    executable=validate_installation(data_dir,executable,version)
    content={'version':version,'executable':str(executable.relative_to(data_dir))}
    fd,path=tempfile.mkstemp(prefix='current-version-',suffix='.tmp',dir=data_dir)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(content,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path,data_dir/'current-version.json')
    finally:
        Path(path).unlink(missing_ok=True)

def active_executable(data_dir,current_version):
    """Local-only startup redirection; never fetches a release automatically."""
    data_dir=Path(data_dir).resolve()
    try:
        pointer=_read_json_file(data_dir/'current-version.json')
        if version_tuple(pointer['version'])<=version_tuple(current_version):return None
        return validate_installation(data_dir,data_dir/pointer['executable'],pointer['version'])
    except (OSError,ValueError,KeyError,TypeError):return None

def launch_installed(installed,data_dir,resume_log=None):
    executable=validate_installation(data_dir,installed.executable,installed.version)
    args=[str(executable),'--data-dir',str(Path(data_dir).resolve()),'--wait-for-update','--activate-update']
    if resume_log:args+=['--resume-log',str(resume_log)]
    options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {'start_new_session':True}
    return subprocess.Popen(args,cwd=executable.parent,**options)
