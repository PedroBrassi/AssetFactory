"""Installer behavior with fake downloads/processes; never installs GPU tools."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

import requests
from scripts.setup_all import Installer, SetupPending, apply_hunyuan_patch, download, extract_zip, load_manifest, redact, target
from scripts.setup_environment import prepare
from services.settings import ROOT, find_blender, load_settings


class Response:
    def __init__(self,body,status=200,headers=None,interrupt=False):
        self.body,self.status_code,self.headers,self.interrupt=body,status,headers or {},interrupt
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def raise_for_status(self):pass
    def iter_content(self,*args):
        yield self.body
        if self.interrupt:raise requests.ConnectionError('interrupted')


class FullSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'config').mkdir()
        shutil.copyfile(ROOT/'config/setup-manifest.json',self.root/'config/setup-manifest.json')
    def resource(self,body=b'abcd'):
        return {'url':'https://example.org/file','sha256':hashlib.sha256(body).hexdigest()}

    def test_manifest_pins_every_model_source_and_required_weights(self):
        m=load_manifest(self.root)
        repos={x['repo'] for x in m['models']}
        self.assertIn('black-forest-labs/flux-3-image-klein-comfy',repos)
        self.assertIn('jasongzy/Mixamo',repos)
        config=json.loads((ROOT/'config/application.json').read_text())
        files={Path(f['target']).name for g in m['models'] for f in g['files']}
        for key in ('sdxl_checkpoint','ipadapter','clip_vision','flux_unet','flux_text_encoder','flux_vae','flux_upsampler'):
            self.assertIn(config['models'][key],files)
        self.assertEqual(64,len(m['python']['sha256']))

    def test_paths_cannot_overwrite_user_data_or_escape_project(self):
        for value in ('../escape','output/model.glb','input/source.png','.git/config'):
            with self.assertRaises(ValueError):target(self.root,value)
        self.assertEqual(self.root/'tools/example',target(self.root,'tools/example'))

    def test_download_resumes_interrupted_range_and_verifies_hash(self):
        session=Mock();session.get.side_effect=[Response(b'ab',interrupt=True),Response(b'cd',206,{'Content-Range':'bytes 2-3/4'})]
        dest=self.root/'download'
        with patch('scripts.setup_all.time.sleep'):download(self.resource(),dest,session)
        self.assertEqual(b'abcd',dest.read_bytes())
        self.assertEqual({'Range':'bytes=2-'},session.get.call_args.kwargs['headers'])
        self.assertFalse(dest.with_name('download.part').exists())

    def test_corrupt_download_is_not_promoted_or_executed(self):
        session=Mock();session.get.return_value=Response(b'corrupt')
        dest=self.root/'download'
        with self.assertRaisesRegex(ValueError,'SHA256'):download(self.resource(),dest,session)
        self.assertFalse(dest.exists())
        dest.write_bytes(b'existing')
        with self.assertRaises(ValueError):download(self.resource(),dest,session)
        self.assertEqual(b'existing',dest.read_bytes())

    def test_valid_existing_download_does_not_use_network(self):
        dest=self.root/'download';dest.write_bytes(b'abcd');session=Mock()
        download(self.resource(),dest,session);session.get.assert_not_called()

    def test_zip_traversal_is_rejected_before_extraction(self):
        for name in ('../escape','/absolute','C:/escape',r'..\escape'):
            archive=self.root/'bad.zip'
            with zipfile.ZipFile(archive,'w') as z:z.writestr(name,b'bad')
            with self.assertRaises(ValueError):extract_zip(archive,self.root/'install')
        self.assertFalse((self.root/'escape').exists())

    def test_patch_is_idempotent_and_preserves_unknown_sources(self):
        file=self.root/'app.py';file.write_bytes(b'before')
        patch_data={'before_sha256':hashlib.sha256(b'before').hexdigest(),'after_sha256':hashlib.sha256(b'after').hexdigest(),'old':'before','new':'after'}
        apply_hunyuan_patch(file,patch_data);apply_hunyuan_patch(file,patch_data)
        self.assertEqual(b'after',file.read_bytes())
        file.write_bytes(b'custom')
        with self.assertRaises(SetupPending):apply_hunyuan_patch(file,patch_data)
        self.assertEqual(b'custom',file.read_bytes())

    def test_existing_repository_is_never_reset_to_another_revision(self):
        installer=Installer(self.root)
        repo=next(r for r in installer.manifest['repositories'] if r['name']=='comfyui')
        (self.root/repo['target']).mkdir(parents=True)
        with patch.object(installer,'capture',return_value='other'),patch.object(installer,'run') as process:
            with self.assertRaises(SetupPending):installer.repo('comfyui')
        process.assert_not_called()

    def test_hunyuan_patch_accepts_git_windows_line_endings(self):
        file=self.root/'app.py';file.write_bytes(b'before\r\n')
        patch_data={'before_sha256':hashlib.sha256(b'before\n').hexdigest(),'after_sha256':hashlib.sha256(b'after\n').hexdigest(),'old':'before\n','new':'after\n'}
        apply_hunyuan_patch(file,patch_data)
        self.assertEqual(b'after\n',file.read_bytes())

    def test_check_reports_pending_without_writing_or_installing(self):
        installer=Installer(self.root,check=True)
        with patch.object(installer,'preflight'),patch.object(installer,'check_gates'),patch.object(installer,'app',side_effect=SetupPending('missing')):
            self.assertEqual(1,installer.execute(['app']))
        self.assertFalse((self.root/'tools').exists())

    def test_missing_gate_stops_before_component_installs(self):
        installer=Installer(self.root)
        with patch.object(installer,'preflight'),patch.object(installer,'check_gates',side_effect=SetupPending('access required')),patch.object(installer,'comfyui') as install:
            self.assertEqual(1,installer.execute(['comfyui']))
        install.assert_not_called()
        report=json.loads((self.root/'tools/setup/status.json').read_text())
        self.assertEqual('pending',report['preflight']['status'])

    def test_partial_failure_preserves_results_and_continues_other_steps(self):
        installer=Installer(self.root)
        with patch.object(installer,'preflight'),patch.object(installer,'check_gates'),patch.object(installer,'app'),patch.object(installer,'blender',side_effect=RuntimeError('hf_supersecret')),patch.object(installer,'comfyui') as last:
            self.assertEqual(1,installer.execute(['app','blender','comfyui']))
        last.assert_called_once()
        report=(self.root/'tools/setup/status.json').read_text()
        self.assertNotIn('hf_supersecret',report)
        self.assertEqual('ready',json.loads(report)['components']['app']['status'])

    def test_portable_blender_and_managed_mia_paths_are_configurable(self):
        exe=self.root/'tools/Blender/blender-5.3.0-windows-x64/blender.exe';exe.parent.mkdir(parents=True);exe.touch()
        settings=load_settings(self.root,environ={'ASSETFACTORY_MIA_PYTHON':'/opt/mia/python','ASSETFACTORY_MIA_APP':'/opt/mia/app'})
        self.assertEqual(exe,find_blender(settings));self.assertEqual('/opt/mia/python',settings.data['mia']['python'])

    def test_resume_never_reconciles_an_unmanaged_application_environment(self):
        shutil.copyfile(ROOT/'requirements-windows-py310.lock',self.root/'requirements-windows-py310.lock')
        env=self.root/'environment';env.mkdir()
        with patch('scripts.setup_environment.run') as process:
            with self.assertRaises(ValueError):prepare(self.root,env,resume=True)
        process.assert_not_called()

    def test_external_locks_have_no_machine_specific_file_urls(self):
        for name in ('comfyui-windows.lock','mia-linux.lock'):
            text=(ROOT/'config'/name).read_text()
            self.assertNotIn('file://',text)
            self.assertNotIn('/home/pedro',text)
            self.assertNotIn('C:\\Users',text)

    def test_unsupported_gpu_is_blocked_before_model_downloads(self):
        installer=Installer(self.root,check=True)
        with patch('scripts.setup_all.shutil.which',return_value='tool'),patch.object(installer,'capture',side_effect=['RTX 5090, 32768 MiB, 621.01','12.0']),patch.object(installer,'models') as downloads:
            with self.assertRaises(SetupPending):installer.preflight(['comfyui'])
        downloads.assert_not_called()

    def test_application_setup_creates_empty_folders_without_deleting_assets(self):
        exe=self.root/'.venv/Scripts/python.exe';exe.parent.mkdir(parents=True);exe.touch()
        output=self.root/'output';output.mkdir();(output/'keep.txt').write_text('keep')
        installer=Installer(self.root,desktop=False)
        with patch('scripts.setup_all.download'):installer.app()
        self.assertEqual('keep',(output/'keep.txt').read_text())
        for name in ('input','export','logs'):self.assertTrue((self.root/name).is_dir())

    @unittest.skipUnless(os.name=='nt','Windows setup entry point')
    def test_exact_setup_command_works_under_restricted_powershell_policy(self):
        result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Restricted','-Command','./setup -Plan'],
            cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
        self.assertEqual(0,result.returncode,result.stderr)
        self.assertIn('Nenhum download',result.stdout)

    @unittest.skipUnless(shutil.which('git'),'Git required for checkout test')
    def test_git_clone_preserves_bash_lf_with_windows_autocrlf(self):
        source=self.root/'git-source';source.mkdir()
        shutil.copyfile(ROOT/'.gitattributes',source/'.gitattributes')
        (source/'install.sh').write_bytes(b'#!/usr/bin/env bash\nset -e\necho ok\n')
        subprocess.run(['git','init','-q'],cwd=source,check=True,capture_output=True)
        subprocess.run(['git','add','.'],cwd=source,check=True,capture_output=True)
        subprocess.run(['git','-c','user.name=Setup Test','-c','user.email=setup-test@example.invalid','commit','-qm','Fixture'],cwd=source,check=True,capture_output=True)
        clone=self.root/'git-clone'
        subprocess.run(['git','-c','core.autocrlf=true','clone','--no-hardlinks',str(source),str(clone)],check=True,capture_output=True)
        self.assertNotIn(b'\r\n',(clone/'install.sh').read_bytes())


if __name__=='__main__':unittest.main()
