"""Verified downloads for the portable Reforged trainer."""
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPException
import json
import logging
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from war3_metadata import APP_VERSION
from war3_ui_preferences import DOWNLOAD_URL

REPO = 'dc114154qq/war3-reforged-trainer'
SITE = DOWNLOAD_URL.rstrip('/')
GITHUB = 'https://api.github.com/repos/' + REPO + '/releases'
LOG = logging.getLogger(__name__)


class ReleaseRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != 'https' or url.netloc not in {
            'twomengxi.xyz', 'www.twomengxi.xyz', 'github.com', 'api.github.com',
            'release-assets.githubusercontent.com', 'objects.githubusercontent.com',
        }:
            raise ValueError('Unexpected update redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, timeout):
    req = Request(url, headers={'User-Agent': 'War3ReforgedTrainer/' + APP_VERSION,
                                'Cache-Control': 'no-cache'})
    return build_opener(ReleaseRedirects()).open(req, timeout=timeout)


def version(tag):
    if isinstance(tag, str) and re.fullmatch(r'v?[1-9][0-9]{0,3}[.][0-9]{1,5}[.][0-9]{1,5}', tag):
        return tuple(map(int, tag.lstrip('v').split('.')))
    return ()


@dataclass(frozen=True)
class Release:
    tag: str
    source: str
    name: str
    url: str
    digest: str
    size: int


def release(source, tag=None):
    url = SITE + '/releases.json' if source == 'site' else GITHUB + ('/tags/' + tag if tag else '/latest')
    with request(url, 8) as response:
        data = json.loads(response.read(4 * 1024 * 1024))
    if source == 'site':
        if data.get('repository') != REPO:
            raise ValueError('Unexpected trainer repository')
        rows = [r for r in data['releases'] if not r.get('prerelease') and not r.get('draft')
                and version(r.get('tag')) >= (2, 0, 0)]
        row = max(rows, key=lambda r: version(r['tag']))
        tag = row['tag']
        asset = row['asset']
        digest = asset['sha256'].lower()
        link = SITE + asset['url']
        expected = SITE + '/downloads/' + asset['name']
        if link not in (expected, expected + '?sha256=' + digest):
            raise ValueError('Unexpected website download path')
    else:
        if data.get('draft') or data.get('prerelease') or (tag and tag != data['tag_name']):
            raise ValueError('Not a matching stable release')
        tag = data['tag_name']
        asset, = [a for a in data['assets'] if a['name'].startswith('War3ReforgedTrainer-')
                  and a['name'].endswith('.exe')]
        digest = asset['digest'].removeprefix('sha256:').lower()
        link = asset['browser_download_url']
        if link != f'https://github.com/{REPO}/releases/download/{tag}/' + asset['name']:
            raise ValueError('Unexpected GitHub download path')
    name, size = asset['name'], asset['size']
    if (version(tag) < (2, 0, 0) or not re.fullmatch('[a-f0-9]{64}', digest)
            or type(size) is not int or not 0 < size <= 256 * 1024 * 1024
            or name != f'War3ReforgedTrainer-v{tag.lstrip("v")}-{digest[:12].upper()}.exe'):
        raise ValueError('Invalid release asset')
    return Release(tag, source, name, link, digest, size)


def latest():
    try:
        return release('site')
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError):
        return release('github')


def download(item, folder, report):
    target = folder / item.name
    if target.exists():
        if target.is_symlink() or target.stat().st_size != item.size or sha256(target.read_bytes()).hexdigest() != item.digest:
            raise FileExistsError('Unexpected existing update file')
        return target
    stream = tempfile.NamedTemporaryFile(dir=folder, suffix='.part', delete=False)
    path = Path(stream.name)
    try:
        digest = sha256()
        total = 0
        with stream, request(item.url, 18) as response:
            while block := response.read(256 * 1024):
                total += len(block)
                if total > item.size:
                    raise ValueError('Oversized download')
                digest.update(block)
                stream.write(block)
                report(total * 100 // item.size)
        if total != item.size or digest.hexdigest() != item.digest:
            raise ValueError('Release verification failed')
        path.rename(target)
        return target
    finally:
        path.unlink(missing_ok=True)


def fetch(item, folder, report):
    try:
        return download(item, folder, lambda percent: report(item.source, percent))
    except (InterruptedError, FileExistsError, PermissionError):
        raise
    except (OSError, HTTPException, ValueError):
        if item.source != 'site':
            raise
    report('github', 0)
    mirror = release('github', item.tag)
    if (mirror.digest, mirror.size) != (item.digest, item.size):
        raise ValueError('Release mirrors differ')
    return download(mirror, folder, lambda percent: report('github', percent))


class TrainerUpdates:
    def __init__(self):
        self.item = None
        self.status = {'phase': 'idle'}
        self.closed = threading.Event()

    def start(self, action):
        phase = self.status['phase']
        if action == 'check' and phase in ('idle', 'current', 'unavailable'):
            self.status = {'phase': 'checking'}
            threading.Thread(target=self.check, daemon=True).start()
        elif action == 'download' and phase in ('available', 'failed'):
            self.progress(self.item.source, 0)
            threading.Thread(target=self.transfer, daemon=True).start()
        return dict(self.status)

    def check(self):
        try:
            item = latest()
            self.item = item
            phase = 'available' if version(item.tag) > version(APP_VERSION) else 'current'
            self.status = dict(phase=phase, version=item.tag, source=item.source)
        except Exception:
            LOG.warning('Cannot check for a trainer update', exc_info=True)
            self.status = {'phase': 'unavailable'}

    def progress(self, source, percent):
        if self.closed.is_set():
            raise InterruptedError('Trainer closed')
        self.status = dict(phase='downloading', source=source, percent=percent, version=self.item.tag)

    def transfer(self):
        try:
            if not getattr(sys, 'frozen', False) or version(self.item.tag) <= version(APP_VERSION):
                raise ValueError('A newer portable build is required')
            folder = Path(sys.executable).resolve().parent
            target = fetch(self.item, folder, self.progress)
            if self.closed.is_set():
                return
            from war3_update_install import handoff_environment
            env = handoff_environment(Path(sys.executable).resolve(), self.item.digest)
            subprocess.Popen([str(target)], cwd=folder, env=env)
            self.status = dict(phase='launched', version=self.item.tag)
        except Exception:
            LOG.warning('Cannot download or launch the trainer update', exc_info=True)
            self.status = dict(phase='failed', version=self.item.tag)
