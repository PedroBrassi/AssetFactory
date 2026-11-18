"""Resumable, manifest-driven full Windows installation. Never starts AI servers."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ('app','blender','comfyui','hunyuan','mia')


class SetupPending(RuntimeError):
    """An external requirement is unresolved; setup must not report success."""


def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def save(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8');temp.replace(path)


def target(root,relative):
    p=(Path(root)/relative).resolve()
    if not p.is_relative_to(Path(root).resolve()) or p==Path(root).resolve(): raise ValueError('Destino fora do projeto')
    if p.relative_to(Path(root).resolve()).parts[0] not in ('tools','models'): raise ValueError('Destino fora de tools/models')
    return p


def load_manifest(root):
    m=json.loads((Path(root)/'config/setup-manifest.json').read_text(encoding='utf-8'))
    if m.get('schema')!=1: raise ValueError('Manifesto de setup incompatível')
    for resource in [m['python'],m['vcredist'],m['sevenzip'],m['blender'],m['miniforge'],m['u2net'],m['fbx2gltf'],*m['hunyuan']['archives']]:
        if not resource['url'].startswith('https://') or not re.fullmatch('[0-9a-f]{64}',resource['sha256']): raise ValueError('Download sem HTTPS/SHA256')
    for repo in m['repositories']:
        if not repo['url'].startswith('https://github.com/') or not re.fullmatch('[0-9a-f]{40}',repo['revision']): raise ValueError('Repositório sem revisão fixa')
    for group in m['models']:
        if not re.fullmatch('[0-9a-f]{40}',group['revision']): raise ValueError('Modelo sem revisão fixa')
        for f in group['files']:
            target(root,f['target'])
            if not re.fullmatch('[0-9a-f]{64}',f['sha256']): raise ValueError('Modelo sem SHA256')
    return m


def download(resource,destination,session=None):
    """Resume a known HTTPS artifact; never execute or promote unverified bytes."""
    import requests
    session=session or requests.Session();dest=Path(destination)
    if dest.is_file():
        if sha256(dest)!=resource['sha256']: raise ValueError('Arquivo existente divergente, preservado: '+str(dest))
        return dest
    dest.parent.mkdir(parents=True,exist_ok=True);part=dest.with_name(dest.name+'.part')
    for attempt in range(4):
        offset=part.stat().st_size if part.exists() else 0
        headers={'Range':f'bytes={offset}-'} if offset else {}
        try:
            with session.get(resource['url'],headers=headers,stream=True,timeout=(20,120)) as response:
                if response.status_code==416:
                    if part.exists() and sha256(part)==resource['sha256']: part.replace(dest);return dest
                    raise ValueError('Download parcial incompatível: '+str(part))
                response.raise_for_status()
                append=offset>0 and response.status_code==206
                if response.status_code==206 and not response.headers.get('Content-Range','').startswith(f'bytes {offset}-'):
                    raise ValueError('Resposta Range incompatível')
                with part.open('ab' if append else 'wb') as out:
                    for chunk in response.iter_content(1024*1024):
                        if chunk: out.write(chunk)
            if sha256(part)!=resource['sha256']: raise ValueError('SHA256 inválido: '+str(part))
            part.replace(dest);return dest
        except requests.RequestException:
            if attempt==3: raise
            time.sleep(min(2**attempt,10))
    raise RuntimeError('Download não concluído')


def extract_zip(archive,destination):
    destination=Path(destination).resolve()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            p=PurePosixPath(info.filename)
            if p.is_absolute() or '..' in p.parts or ':' in info.filename or '\\' in info.filename:
                raise ValueError('Caminho inseguro no ZIP')
            resolved=(destination/info.filename).resolve()
            if not resolved.is_relative_to(destination): raise ValueError('ZIP fora do destino')
        z.extractall(destination)


def apply_hunyuan_patch(path,patch):
    path=Path(path);original=path.read_bytes();normalized=original.replace(b'\r\n',b'\n')
    actual=hashlib.sha256(normalized).hexdigest()
    if actual==patch['after_sha256']:
        if original!=normalized:path.write_bytes(normalized)
        return
    if actual!=patch['before_sha256']: raise SetupPending('gradio_app.py difere da versão fixada; arquivo preservado.')
    data=normalized.replace(patch['old'].encode(),patch['new'].encode())
    if hashlib.sha256(data).hexdigest()!=patch['after_sha256']: raise ValueError('Patch Hunyuan inválido')
    path.write_bytes(data)


def redact(text):
    text=str(text)
    text=re.sub(r'hf_[A-Za-z0-9]+','[TOKEN]',text)
    return re.sub(r'(https?://[^\s?]+)\?[^\s]+',r'\1?[redacted]',text)


class Installer:
    def __init__(self,root=ROOT,check=False,system_install=True,desktop=True):
        self.root=Path(root).resolve();self.manifest=load_manifest(self.root)
        self.check=check;self.system_install=system_install;self.desktop=desktop
        self.cache=self.root/'tools/setup/downloads';self.report={'schema':1,'manifest_sha256':sha256(self.root/'config/setup-manifest.json'),'components':{}}

    def run(self,command,cwd=None,env=None):
        subprocess.run([str(x) for x in command],cwd=str(cwd or self.root),env=env,check=True)

    def capture(self,command,cwd=None):
        return subprocess.check_output([str(x) for x in command],cwd=str(cwd or self.root),text=True,encoding='utf-8',errors='replace').strip()

    def require(self,path):
        if not Path(path).is_file(): raise SetupPending('Ausente: '+str(path))

    def artifact(self,key,name):
        return download(self.manifest[key],self.cache/name)

    def repo(self,name):
        spec=next(r for r in self.manifest['repositories'] if r['name']==name)
        dest=target(self.root,spec['target'])
        if dest.exists():
            revision=self.capture(['git','rev-parse','HEAD'],dest)
            if revision!=spec['revision']: raise SetupPending(f'{name}: revisão existente diferente, preservada.')
            if self.capture(['git','status','--porcelain','--untracked-files=no'],dest):
                raise SetupPending(f'{name}: código local modificado, preservado.')
            return dest
        if self.check: raise SetupPending('Repositório ausente: '+name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        self.run(['git','clone','--no-checkout',spec['url'],dest])
        self.run(['git','checkout','--detach',spec['revision']],dest)
        self.run(['git','submodule','update','--init','--recursive'],dest)
        return dest

    def models(self,component):
        from huggingface_hub import hf_hub_download
        for group in self.manifest['models']:
            if group['component']!=component: continue
            for f in group['files']:
                dest=target(self.root,f['target'])
                if dest.exists():
                    if sha256(dest)!=f['sha256']: raise SetupPending('Modelo existente divergente, preservado: '+str(dest))
                    continue
                if self.check: raise SetupPending('Modelo ausente: '+f['file'])
                print('Baixando',group['repo'],f['file'],flush=True)
                # SDK writes a resumable local cache beside each model. One file at a time.
                temp=target(self.root,'tools/setup/hf-local/'+group['repo'])
                got=Path(hf_hub_download(repo_id=group['repo'],filename=f['file'],revision=group['revision'],
                    repo_type=group['kind'],local_dir=temp))
                if sha256(got)!=f['sha256']: raise ValueError('Modelo com SHA256 inválido: '+f['file'])
                dest.parent.mkdir(parents=True,exist_ok=True)
                # move, not copy, to avoid retaining a second complete set of weights.
                shutil.move(str(got),str(dest))

    def check_gates(self,selected):
        from huggingface_hub import get_token
        import requests
        gates=[g for g in self.manifest['models'] if g['gated'] and g['component'] in selected]
        if not gates or self.check: return
        token=get_token()
        if not token and sys.stdin.isatty():
            self.run([sys.executable,'-c','from huggingface_hub import login; login(add_to_git_credential=False)'])
            token=get_token()
        if not token: raise SetupPending('Defina HF_TOKEN ou faça hf auth login. Libere acesso ao FLUX e ao dataset Mixamo na sua conta.')
        for g in gates:
            prefix='datasets/' if g['kind']=='dataset' else ''
            url='https://huggingface.co/'+prefix+g['repo']+'/resolve/'+g['revision']+'/'+g['files'][0]['file']
            r=requests.head(url,headers={'Authorization':'Bearer '+token},allow_redirects=False,timeout=20)
            if r.status_code not in (200,302,307):
                raise SetupPending('Acesso pendente: https://huggingface.co/'+prefix+g['repo']+' — libere o acesso e execute setup novamente.')

    def preflight(self,selected):
        if selected==['app']: return
        if not shutil.which('git'): raise SetupPending('Instale Git para Windows e execute setup novamente.')
        if not self.check:
            free=shutil.disk_usage(self.root).free/2**30
            required=self.manifest['minimum_free_gib']
            if (self.root/'tools/setup/status.json').exists():
                remaining=sum(f['bytes'] for g in self.manifest['models'] if g['component'] in selected for f in g['files'] if not target(self.root,f['target']).exists())
                required=20+remaining/2**30
            if free<required:
                raise SetupPending(f'Espaço insuficiente: {free:.1f} GiB livres; reserve {required:.1f} GiB para continuar.')
        if any(c in selected for c in ('comfyui','hunyuan','mia')):
            if not shutil.which('nvidia-smi'): raise SetupPending('Instale/atualize o driver NVIDIA no Windows e reinicie antes de continuar.')
            print('GPU:',self.capture(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader']),flush=True)
            cap=float(self.capture(['nvidia-smi','--query-gpu=compute_cap','--format=csv,noheader']).splitlines()[0])
            if not 7.5<=cap<10:
                raise SetupPending('Este perfil CUDA cobre Turing/Ampere/Ada/Hopper (RTX 20/30/40). RTX 50, GPUs antigas e AMD exigem outro perfil; nenhum modelo foi baixado.')

    def app(self):
        self.require(self.root/'.venv/Scripts/python.exe')
        if not self.check:
            for name in ('input','output','export','logs'):(self.root/name).mkdir(exist_ok=True)
        dest=Path.home()/'.u2net/u2net.onnx'
        if self.check:
            self.require(dest)
            if sha256(dest)!=self.manifest['u2net']['sha256']: raise SetupPending('U2NET divergente')
        else: download(self.manifest['u2net'],dest)
        if self.desktop and not self.check:
            self.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',self.root/'scripts/create_desktop_app.ps1'])

    def blender(self):
        dest=target(self.root,'tools/Blender/blender-5.3.0-windows-x64')
        exe=dest/'blender.exe'
        if not exe.exists():
            if self.check: raise SetupPending('Blender portátil ausente')
            archive=self.artifact('blender','blender-5.3.0-windows-x64.zip')
            extract_zip(archive,dest.parent)
        self.require(exe)
        self.run([exe,'--background','--factory-startup','--python-exit-code','1','--python-expr',
            "import bpy; bpy.ops.preferences.addon_enable(module='rigify'); assert bpy.app.version >= (5,3,0); print('Blender/Rigify OK')"])

    def comfyui(self):
        source=self.repo('comfyui');self.repo('ipadapter')
        env=target(self.root,'tools/ComfyUI/.venv');python=env/'Scripts/python.exe'
        lock=self.root/'config/comfyui-windows.lock';marker=env/'assetfactory-lock.sha256'
        expected=sha256(lock)
        if not python.exists():
            if self.check: raise SetupPending('Ambiente ComfyUI ausente')
            self.run([sys.executable,'-m','venv',env])
            (env/'assetfactory-managed').touch()
        if not marker.exists() or marker.read_text().strip()!=expected:
            if self.check: raise SetupPending('Ambiente ComfyUI sem validação do lock atual')
            # An existing unmarked installation is verified instead of upgraded in place.
            installed=self.capture([python,'-m','pip','freeze'])
            wanted={x for x in lock.read_text().splitlines() if '==' in x}
            if not wanted.issubset(set(installed.splitlines())):
                if any(line.strip() for line in installed.splitlines()) and not (env/'assetfactory-managed').is_file():
                    raise SetupPending('Ambiente ComfyUI já existe com versões diferentes; preservado. Use uma instalação limpa.')
                self.run([python,'-m','pip','install','-r',lock])
            marker.write_text(expected)
        self.run([python,'-m','pip','check'])
        self.run([python,'-c',"import torch,torchvision; assert torch.cuda.is_available(), 'CUDA indisponivel'; print(torch.__version__)"])
        self.models('comfyui')

    def ensure_compilers(self):
        vswhere=Path(os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'))/'Microsoft Visual Studio/Installer/vswhere.exe'
        def vcvars():
            if not vswhere.exists(): return None
            found=self.capture([vswhere,'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'])
            p=Path(found)/'VC/Auxiliary/Build/vcvars64.bat'
            return p if p.is_file() else None
        compiler=vcvars()
        cuda=Path(os.environ.get('ProgramFiles','C:/Program Files'))/'NVIDIA GPU Computing Toolkit/CUDA/v12.9'
        for key,needed in [('msvc',compiler is None),('cuda',not (cuda/'bin/nvcc.exe').is_file())]:
            if not needed: continue
            if self.check or not self.system_install: raise SetupPending('Compilador ausente: '+key+'; execute setup permitindo instalações de sistema.')
            if not shutil.which('winget'): raise SetupPending('Instale o App Installer/winget do Windows para preparar MSVC/CUDA.')
            package=self.manifest['system_packages'][key]
            command=['winget','install','--exact','--id',package['id'],'--version',package['version'],'--silent','--accept-package-agreements','--accept-source-agreements']
            if key=='msvc': command+=['--override','--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended']
            self.run(command)
        compiler=vcvars()
        if compiler is None or not (cuda/'bin/nvcc.exe').is_file(): raise SetupPending('Compiladores ainda indisponíveis. Reinicie o Windows e execute setup novamente.')
        return compiler,cuda

    def hunyuan(self):
        u2net=Path.home()/'.u2net/u2net.onnx'
        if self.check:self.require(u2net)
        else:download(self.manifest['u2net'],u2net)
        base=target(self.root,'tools/Hunyuan3D/Hunyuan3D2_WinPortable')
        python=base/'python_standalone/python.exe';source=base/'Hunyuan3D-2'
        fresh=not base.exists()
        if fresh:
            if self.check: raise SetupPending('Runtime Hunyuan ausente')
            seven=self.artifact('sevenzip','7zr.exe');archives=[]
            for a in self.manifest['hunyuan']['archives']: archives.append(download(a,self.cache/Path(a['url']).name))
            base.parent.mkdir(parents=True,exist_ok=True)
            self.run([seven,'x','-y',archives[0],'-o'+str(base.parent)])
        self.require(python);self.require(source/'gradio_app.py')
        revision=self.capture(['git','rev-parse','HEAD'],source)
        if revision!=self.manifest['hunyuan']['revision']:
            if not fresh: raise SetupPending('Fonte Hunyuan existente difere da revisão fixada; preservada.')
            self.run(['git','fetch','origin',self.manifest['hunyuan']['revision']],source)
            self.run(['git','checkout','--detach',self.manifest['hunyuan']['revision']],source)
        if self.check:
            if sha256(source/'gradio_app.py')!=self.manifest['hunyuan']['patch']['after_sha256']: raise SetupPending('Patch Hunyuan não aplicado')
        else: apply_hunyuan_patch(source/'gradio_app.py',self.manifest['hunyuan']['patch'])
        env=os.environ.copy();raster=source/'hy3dgen/texgen/custom_rasterizer'
        env['PYTHONPATH']=os.pathsep.join([str(raster),str(raster.parent)])
        probe="import torch,custom_rasterizer; import hy3dgen.texgen.differentiable_renderer.mesh_processor; assert torch.cuda.is_available(); print('Hunyuan CUDA/extensoes OK')"
        result=subprocess.run([str(python),'-s','-c',probe],cwd=str(source),env=env,capture_output=True)
        if result.returncode:
            if self.check: raise SetupPending('Extensões CUDA Hunyuan indisponíveis')
            compiler,cuda=self.ensure_compilers()
            for value in (self.root,compiler,cuda):
                if any(c in str(value) for c in '%!^&|<>\r\n'): raise SetupPending('Para compilar, use uma pasta sem caracteres especiais de shell.')
            env.update(CUDA_HOME=str(cuda),CUDA_PATH=str(cuda),TORCH_CUDA_ARCH_LIST=self.capture(['nvidia-smi','--query-gpu=compute_cap','--format=csv,noheader']).splitlines()[0])
            env['PATH']=str(cuda/'bin')+os.pathsep+env['PATH']
            build=self.root/'tools/setup/build_hunyuan.cmd';build.parent.mkdir(parents=True,exist_ok=True)
            commands=['@echo off',f'call "{compiler}"', 'if errorlevel 1 exit /b %errorlevel%']
            for folder in (raster,source/'hy3dgen/texgen/differentiable_renderer'):
                commands += [f'"{python}" -s -m pip install --no-build-isolation "{folder}"','if errorlevel 1 exit /b %errorlevel%']
            build.write_text('\n'.join(commands)+'\n',encoding='utf-8')
            self.run(['cmd.exe','/d','/c',str(build)],source,env)
            renderer=source/'hy3dgen/texgen/differentiable_renderer'
            built=list(renderer.glob('build/lib*/mesh_processor*.pyd'))
            if not built:
                installed=self.capture([python,'-s','-c',"import importlib.util; s=importlib.util.find_spec('mesh_processor'); print(s.origin if s else '')"])
                if installed and Path(installed).is_file():built=[Path(installed)]
            for pyd in built:shutil.copy2(pyd,renderer/pyd.name)
            self.run([python,'-s','-c',probe],source,env)
        self.models('hunyuan')

    def mia(self):
        distro='Ubuntu-24.04'
        probe=subprocess.run(['wsl.exe','-d',distro,'-u','root','--exec','/bin/true'],capture_output=True)
        if probe.returncode:
            if self.check or not self.system_install: raise SetupPending('Ubuntu-24.04/WSL2 indisponível')
            # WSL may require elevation/reboot; never hide a pending state as successful setup.
            # This fixed command asks Windows for UAC only when WSL is missing.
            self.run(['powershell.exe','-NoProfile','-Command',
                "$p = Start-Process -FilePath 'wsl.exe' -ArgumentList '--install -d Ubuntu-24.04 --no-launch' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode"])
            raise SetupPending('WSL preparado. Reinicie/abra Ubuntu se solicitado e execute setup novamente.')
        from services.mia_animation import wsl_path
        if not self.check:
            self.artifact('miniforge','Miniforge3-Linux-x86_64.sh')
            self.models('mia')
            download(self.manifest['fbx2gltf'],self.root/'tools/setup/mia_payload/util/FBX2glTF')
        script=self.root/'scripts/setup_mia_linux.sh'
        command=['wsl.exe','-d',distro,'-u','root','--exec','bash',wsl_path(script),wsl_path(self.root)]
        if self.check: command+=['--check']
        elif not self.system_install: command+=['--no-system-install']
        self.run(command)
        if not self.check:
            from services.settings import ENV_KEYS,load_settings
            values={'ASSETFACTORY_MIA_PYTHON':'/opt/assetfactory-mia/miniforge/envs/assetfactory-mia/bin/python',
                'ASSETFACTORY_MIA_APP':'/opt/assetfactory-mia/Make-It-Animatable',
                'ASSETFACTORY_MIA_HF_HOME':'/opt/assetfactory-mia/hf'}
            path=self.root/'.env';text=path.read_text(encoding='utf-8-sig') if path.exists() else ''
            # Preserve all user settings, tokens and overrides.
            existing={line.partition('=')[0].strip() for line in text.splitlines() if '=' in line}
            settings=load_settings(self.root)
            additions=[key+'='+value for key,value in values.items() if key not in existing and not settings.data['mia'][ENV_KEYS[key][1]]]
            if additions: path.write_text(text.rstrip()+'\n'+'\n'.join(additions)+'\n',encoding='utf-8')

    def execute(self,selected):
        self.report['selected']=selected
        self.report['status']='running'
        try:
            self.preflight(selected);self.check_gates(selected)
        except Exception as error:
            self.report['preflight']={'status':'pending','detail':redact(error)}
            self.report['status']='pending'
            if not self.check:save(self.root/'tools/setup/status.json',self.report)
            print('Setup pendente: '+redact(error),flush=True)
            return 1
        ok=True
        for component in selected:
            print('\n=== '+component+' ===',flush=True)
            self.report['current']=component
            if not self.check:save(self.root/'tools/setup/status.json',self.report)
            try:
                getattr(self,component)()
                record={'status':'ready'}
            except Exception as error:
                ok=False;record={'status':'pending','detail':redact(error)}
                print('PENDENTE:',record['detail'],flush=True)
            self.report['components'][component]=record
            if not self.check: save(self.root/'tools/setup/status.json',self.report)
        self.report['status']='ready' if ok else 'pending'
        self.report.pop('current',None)
        if not self.check:save(self.root/'tools/setup/status.json',self.report)
        print('Componentes selecionados prontos.' if ok else 'Instalação incompleta: resolva as pendências e execute setup novamente.',flush=True)
        return 0 if ok else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--components',default='all')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--no-system-install',action='store_true')
    parser.add_argument('--no-desktop',action='store_true')
    args=parser.parse_args()
    selected=list(COMPONENTS) if args.components=='all' else args.components.split(',')
    if not selected or any(c not in COMPONENTS for c in selected): parser.error('Componente inválido')
    try:
        installer=Installer(check=args.check,system_install=not args.no_system_install,desktop=not args.no_desktop)
        return installer.execute(selected)
    except Exception as error:
        print('Setup pendente: '+redact(error),file=sys.stderr);return 1


if __name__=='__main__': raise SystemExit(main())
