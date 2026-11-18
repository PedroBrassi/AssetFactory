"""Managed MIA installation in WSL; no token is copied into Linux or the repo."""
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(4*1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def run(command,cwd=None):
    subprocess.run([str(x) for x in command],cwd=cwd,check=True)


def install(project,check=False):
    project=Path(project);manifest=json.loads((project/'config/setup-manifest.json').read_text())
    base=Path('/opt/assetfactory-mia');repo=base/'Make-It-Animatable'
    spec=next(r for r in manifest['repositories'] if r['name']=='mia')
    if not repo.exists():
        if check:raise RuntimeError('Fonte MIA ausente')
        run(['git','clone','--no-checkout',spec['url'],repo])
        run(['git','checkout','--detach',spec['revision']],repo)
        run(['git','submodule','update','--init','--recursive'],repo)
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()
    if revision!=spec['revision']:raise RuntimeError('MIA gerenciado em revisao diferente. Preservado.')
    lock=project/'config/mia-linux.lock';marker=base/'environment.sha256'
    if not marker.exists() or marker.read_text().strip()!=sha(lock):
        if check:raise RuntimeError('Ambiente MIA sem validacao do lock atual')
        run([sys.executable,'-m','pip','install','-r',lock])
        marker.write_text(sha(lock))
    run([sys.executable,'-m','pip','check'])
    for group in manifest['models']:
        if group['component']!='mia':continue
        encoder=group['repo']=='tencent/Hunyuan3D-2.1'
        for f in group['files']:
            if encoder:
                dest=base/'hf/hub/models--tencent--Hunyuan3D-2.1/snapshots'/group['revision']/f['file']
            else:
                relative=Path(f['target']).relative_to('tools/setup/mia_payload')
                dest=repo/relative
            if dest.exists():
                if sha(dest)!=f['sha256']:raise RuntimeError('Arquivo MIA divergente, preservado: '+str(dest))
            elif check:raise RuntimeError('Arquivo MIA ausente: '+str(dest))
            else:
                src=project/f['target']
                if sha(src)!=f['sha256']:raise RuntimeError('Payload MIA invalido: '+str(src))
                dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dest)
            if encoder and not check:
                refs=base/'hf/hub/models--tencent--Hunyuan3D-2.1/refs'
                refs.mkdir(parents=True,exist_ok=True);(refs/'main').write_text(group['revision'])
    binary=repo/'util/FBX2glTF'
    if not binary.exists():
        if check:raise RuntimeError('FBX2glTF ausente')
        binary.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(project/'tools/setup/mia_payload/util/FBX2glTF',binary)
    if sha(binary)!=manifest['fbx2gltf']['sha256']:raise RuntimeError('SHA256 FBX2glTF invalido')
    if not check:binary.chmod(0o755)
    # Also probe compiled dependencies: import success alone on Windows is insufficient.
    run([sys.executable,'-c',"import torch,bpy,pytorch3d,torch_cluster,xformers,gradio; assert torch.cuda.is_available(); print('MIA CUDA e dependencias OK')"])
    for line in lock.read_text().splitlines():
        if '==' in line and not line.startswith(('#','-')):
            name,expected=line.split('==',1)
            if metadata.version(name)!=expected:raise RuntimeError('Versao MIA divergente: '+name)
    print('MIA instalado e verificado. Nenhum servidor iniciado.')


if __name__=='__main__':
    try:install(sys.argv[1],check='--check' in sys.argv[2:])
    except Exception as error:
        print('MIA pendente: '+str(error),file=sys.stderr);raise SystemExit(1)
