"""Small, dependency-free and transactional Decky plugin updater."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

try:
    from . import tls
except ImportError:  # loaded as a plain module
    import tls

MAX_ASSET=128*1024*1024
MAX_UNPACKED=512*1024*1024
MAX_ENTRIES=5000
PREVIEW_TTL=60*60
_REPO=re.compile(r'^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$')
_VERSION=re.compile(r'^v?(\d+)\.(\d+)\.(\d+)(?:[-.]?([A-Za-z]+)[.-]?(\d+)?)?$')
_PRE={'alpha':0,'a':0,'beta':1,'b':1,'pre':2,'preview':2,'rc':3}


class UpdateError(RuntimeError): pass


def version_key(value):
    match=_VERSION.match(str(value or '').strip())
    if not match: return None
    label=(match.group(4) or '').lower()
    return (int(match.group(1)),int(match.group(2)),int(match.group(3)),
            9 if not label else _PRE.get(label,1),int(match.group(5) or 0))


class PluginUpdater:
    def __init__(self,plugin_root,settings_dir,plugin_name,repo,current_version,
                 base_url='https://github.com',allow_prerelease=True):
        self.root=Path(plugin_root).resolve();self.settings=Path(settings_dir).resolve()
        self.name=str(plugin_name);self.repo=str(repo);self.current=str(current_version)
        self.base=str(base_url).rstrip('/');self.allow_prerelease=bool(allow_prerelease)
        self.work=self.settings/'plugin-update';self.state_path=self.work/'state.json'
        self._lock=threading.RLock()

    def _state(self):
        try:
            value=json.loads(self.state_path.read_text(encoding='utf-8'))
            return value if isinstance(value,dict) and value.get('source') == self.base+'/'+self.repo else {}
        except (OSError,ValueError): return {}

    def _save(self,value):
        value = {**value, 'source': self.base+'/'+self.repo}
        self.work.mkdir(parents=True,exist_ok=True)
        tmp=self.state_path.with_name('.state-'+secrets.token_hex(6)+'.tmp')
        tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        os.chmod(tmp,0o600);os.replace(tmp,self.state_path)

    def _self_install_possible(self):
        return os.access(self.root.parent,os.W_OK) and os.access(self.root,os.W_OK)

    def status(self):
        state=self._state();previous=self.root.parent/f'.{self.root.name}.previous'
        asset_size=(state.get('asset') or {}).get('size')
        if not isinstance(asset_size,int) or isinstance(asset_size,bool) or asset_size<0:
            asset_size=0
        latest=state.get('latest');available=bool(state.get('update_available'))
        # After an update installed by Decky the stored check names the running version.
        latest_key=version_key(str(latest or ''));current_key=version_key(self.current)
        if latest_key is not None and current_key is not None and latest_key<=current_key:
            latest,available=None,False
        asset=state.get('asset') or {}
        sha=str(state.get('asset_sha256') or '')
        url=str(asset.get('url') or '')
        decky_ready=bool(available and re.fullmatch(r'[0-9a-f]{64}',sha) and url.startswith('https://'))
        return {'current':self.current,'latest':latest,
                'update_available':available,
                # Decky Loader runs as root and owns ~/homebrew/plugins;
                # the plugin (no root flag) got « Permission denied » replacing itself.
                # The update is then handed to Decky Loader's own installer.
                'install_method':'self' if self._self_install_possible() else 'decky',
                'asset_url':url if decky_ready else '','asset_sha256':sha if decky_ready else '',
                'plugin_name':self.name,
                'last_error':str(state.get('last_error') or '')[:240],
                'can_rollback':previous.is_dir(),'repo':self.repo,'base_url':self.base,
                'checked_at':float(state.get('checked_at') or 0),
                'confirmation_token':str(state.get('confirmation_token') or '')[:64],
                'release_title':str(state.get('release_title') or '')[:160],
                'release_summary':str(state.get('release_summary') or '')[:600],
                'asset_name':str((state.get('asset') or {}).get('name') or '')[:180],
                'asset_size':asset_size}

    def _get(self,url,limit):
        parsed=urllib.parse.urlsplit(url)
        if parsed.scheme!='https' or parsed.username or parsed.password: raise UpdateError('URL de mise à jour non sûre')
        request=urllib.request.Request(url,headers={'User-Agent':f'{self.name}-Updater/1','Accept':'application/json, application/octet-stream'})
        with tls.opener().open(request,timeout=30) as response:  # system certificate authorities (CachyOS)
            if urllib.parse.urlsplit(response.geturl()).scheme != 'https': raise UpdateError('Redirection non HTTPS refusée')
            length=int(response.headers.get('Content-Length') or 0)
            if length>limit: raise UpdateError('Téléchargement trop volumineux')
            data=response.read(limit+1)
        if len(data)>limit: raise UpdateError('Téléchargement trop volumineux')
        return data

    def check(self):
        with self._lock:
            if not _REPO.fullmatch(self.repo): raise UpdateError('Dépôt de mise à jour invalide')
            url=(f'https://api.github.com/repos/{self.repo}/releases?per_page=30' if self.base=='https://github.com' else f'{self.base}/api/v1/repos/{self.repo}/releases?limit=30')
            try: releases=json.loads(self._get(url,4*1024*1024))
            except (ValueError,UnicodeError) as exc: raise UpdateError('Réponse Gitea invalide') from exc
            current=version_key(self.current)
            choices=[]
            for release in releases if isinstance(releases,list) else []:
                if not isinstance(release,dict) or release.get('draft') or (release.get('prerelease') and not self.allow_prerelease): continue
                tag=str(release.get('tag_name') or '');key=version_key(tag)
                if key is None or current is None or key<=current: continue
                if not self.allow_prerelease and key[3] != 9: continue
                assets=release.get('assets') if isinstance(release.get('assets'),list) else []
                asset_version=tag if tag.lower().startswith('v') else 'v'+tag
                wanted=f'{self.name}-{asset_version}-decky.zip'.lower()
                asset=next((a for a in assets if isinstance(a,dict) and str(a.get('name') or '').lower()==wanted),None)
                if not asset: continue
                checksum=next((a for a in assets if isinstance(a,dict) and str(a.get('name') or '').lower()==wanted+'.sha256'),None)
                if checksum: choices.append((key,tag,asset,checksum,release))
            latest=max(choices,key=lambda item:item[0]) if choices else None
            state={'latest':latest[1] if latest else None,'update_available':bool(latest),'last_error':'',
                   'checked_at':time.time(),'confirmation_token':secrets.token_urlsafe(24) if latest else ''}
            if latest:
                state['asset']={'url':latest[2].get('browser_download_url'),'name':latest[2].get('name'),'size':latest[2].get('size')}
                state['checksum']={'url':latest[3].get('browser_download_url'),'name':latest[3].get('name')}
                # Decky Loader installs the update itself (see install_method) and verifies the
                # archive against this exact SHA-256, read from the published .sha256 asset.
                try:
                    text=self._get(str(state['checksum']['url'] or ''),64*1024).decode('utf-8','replace')
                    found=re.search(r'\b([0-9a-fA-F]{64})\b',text)
                    if found: state['asset_sha256']=found.group(1).lower()
                except (OSError,UpdateError,ValueError):
                    pass
                state['release_title']=str(latest[4].get('name') or latest[1])[:160]
                state['release_summary']=str(latest[4].get('body') or '').strip()[:600]
            self._save(state);return self.status()

    def _extract(self,archive,stage,tag):
        total=0
        with zipfile.ZipFile(archive) as bundle:
            infos=bundle.infolist()
            if not infos or len(infos)>MAX_ENTRIES: raise UpdateError('Nombre de fichiers invalide')
            for info in infos:
                name=info.filename.replace('\\','/');parts=Path(name).parts
                mode=(info.external_attr>>16)&0xFFFF
                file_type=stat.S_IFMT(mode)
                if info.flag_bits&1 or name.startswith('/') or '..' in parts or stat.S_ISLNK(mode) or (file_type and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode))):
                    raise UpdateError('Archive de mise à jour hostile')
                total+=info.file_size
                if total>MAX_UNPACKED: raise UpdateError('Archive décompressée trop volumineuse')
            bundle.extractall(stage)
        roots=[path for path in stage.iterdir()]
        candidate=stage/self.name if (stage/self.name).is_dir() else stage
        if candidate==stage and len(roots)==1 and roots[0].is_dir(): candidate=roots[0]
        manifest=candidate/'plugin.json'
        try: metadata=json.loads(manifest.read_text(encoding='utf-8'))
        except (OSError,ValueError) as exc: raise UpdateError('plugin.json absent ou invalide') from exc
        if str(metadata.get('name') or '').lower()!=self.name.lower(): raise UpdateError('Archive destinée à un autre plugin')
        if str(metadata.get('version') or '')!=tag.lstrip('v'): raise UpdateError('Version de l’archive incohérente')
        for required in ('main.py','dist/index.js','plugin.json','py_modules/splitdeck/update.py'):
            if not (candidate/required).is_file(): raise UpdateError(f'Fichier requis absent : {required}')
        return candidate

    def install(self,tag='',confirmation_token=''):
        with self._lock:
            state=self._state();latest=str(state.get('latest') or '')
            if not latest or (tag and str(tag)!=latest): raise UpdateError('Relancer la vérification de mise à jour')
            expected=str(state.get('confirmation_token') or '')
            checked_at=float(state.get('checked_at') or 0)
            if (not expected or not secrets.compare_digest(str(confirmation_token or ''),expected)
                    or time.time()-checked_at>PREVIEW_TTL):
                raise UpdateError('Confirmation expirée ; relancer la vérification de mise à jour')
            asset=state.get('asset') or {};checksum=state.get('checksum') or {}
            token=secrets.token_hex(8);archive=self.work/f'{token}.zip';stage=self.root.parent/f'.{self.root.name}.staging-{token}'
            previous=self.root.parent/f'.{self.root.name}.previous'
            try:
                data=self._get(str(asset.get('url') or ''),MAX_ASSET)
                expected_text=self._get(str(checksum.get('url') or ''),64*1024).decode('utf-8','replace')
                expected=re.search(r'\b([0-9a-fA-F]{64})\b',expected_text)
                if not expected or hashlib.sha256(data).hexdigest()!=expected.group(1).lower() or (state.get('asset_sha256') and expected.group(1).lower()!=state['asset_sha256']): raise UpdateError('Checksum SHA-256 invalide')
                self.work.mkdir(parents=True,exist_ok=True);archive.write_bytes(data);stage.mkdir(mode=0o700)
                candidate=self._extract(archive,stage,latest)
                if previous.exists(): shutil.rmtree(previous)
                os.replace(self.root,previous)
                try: os.replace(candidate,self.root)
                except Exception:
                    os.replace(previous,self.root);raise
                self._save({'latest':latest,'update_available':False,'installed':latest,'last_error':'',
                            'checked_at':time.time(),'confirmation_token':''})
                return {'ok':True,'installed':latest,'restart_required':True}
            except Exception as exc:
                state['last_error']=str(exc)[:240];self._save(state);raise
            finally:
                try: archive.unlink()
                except OSError: pass
                if stage.exists(): shutil.rmtree(stage,ignore_errors=True)

    def rollback(self):
        with self._lock:
            previous=self.root.parent/f'.{self.root.name}.previous'
            if not previous.is_dir(): raise UpdateError('Aucune version précédente disponible')
            failed=self.root.parent/f'.{self.root.name}.failed-{secrets.token_hex(6)}'
            os.replace(self.root,failed)
            try: os.replace(previous,self.root)
            except Exception:
                os.replace(failed,self.root);raise
            shutil.rmtree(failed,ignore_errors=True)
            self._save({'latest':None,'update_available':False,'rolled_back':True,'last_error':''})
            return {'ok':True,'restart_required':True}
