import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from services.animation_workspace import digest, write_json
from services.mia_animation import create_run, load_result, wsl_path, bridge_command
from services.settings import ROOT, ConfigurationError, load_settings
from services.pipeline_manager import PipelineManager
from ui.pages.animation import AnimationPage
from ui.workers.mia_worker import MiaWorker

APP = QApplication.instance() or QApplication([])


class MiaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root/"model with spaces.glb"; self.source.write_bytes(b"source")
        self.output = self.root/"output"

    def create(self):
        return create_run(self.source,"hero",self.output,"A-pose",True,"run")

    def ready(self):
        folder = self.create()
        report = json.loads((folder/"report.json").read_text())
        report.update(status="READY_FOR_VISUAL_REVIEW",bones=22)
        for key,name in (("glb","model.glb"),("fbx","model.fbx"),("blend","review.blend")):
            (folder/name).write_bytes(b"result"); report[key]=str(folder/name)
        write_json(folder/"report.json",report)
        return folder

    def test_versioned_copies_preserve_original_and_reject_bad_options(self):
        a,b=self.create(),self.create()
        self.assertNotEqual(a,b); self.assertEqual(b"source",self.source.read_bytes())
        self.assertEqual(digest(self.source),digest(a/"input.glb"))
        for name,pose,motion in (("../escape","A-pose","run"),("hero","bad","none"),("hero","No","bad")):
            with self.assertRaises(ValueError): create_run(self.source,name,self.output,pose,True,motion)

    def test_incomplete_failed_and_modified_results_are_rejected(self):
        with self.assertRaises(ValueError): load_result(self.create())
        folder=self.ready(); self.assertEqual(22,load_result(folder)["bones"])
        (folder/"input.glb").write_bytes(b"changed")
        with self.assertRaises(ValueError): load_result(folder)
        folder=self.ready(); (folder/"review.blend").unlink()
        with self.assertRaises(ValueError): load_result(folder)

    def test_paths_with_spaces_and_metacharacters_are_positional(self):
        self.assertEqual('/mnt/c/My Folder/a;$.glb',wsl_path(r'C:\My Folder\a;$.glb'))
        for value in ('relative.glb',r'\\server\share\a.glb'):
            with self.assertRaises(ValueError): wsl_path(value)
        cfg=load_settings(self.root,environ={})
        cmd=bridge_command(cfg,"generate",Path(r'C:\My Folder\request.json'))
        self.assertEqual('wsl.exe',cmd[0]); self.assertEqual('/mnt/c/My Folder/request.json',cmd[-1])
        self.assertNotIn('My Folder',cmd[7])

    def test_settings_validate_environment_and_timeout(self):
        (self.root/'config').mkdir()
        for section in ({'environment':'x; echo bad'},{'timeout_seconds':0},{'port':70000}):
            write_json(self.root/'config/application.json',{'mia':section})
            with self.assertRaises(ConfigurationError): load_settings(self.root,environ={})

    def test_worker_failure_records_attempt_without_changing_source(self):
        previous=self.ready(); errors=[]
        worker=MiaWorker('generate',str(self.source),'hero',self.output,animation='run')
        worker.failed.connect(errors.append)
        with patch('ui.workers.mia_worker.MiaWorker.execute',side_effect=RuntimeError('service offline')):
            worker.run()
        self.assertTrue(errors); self.assertIn('offline',errors[0])
        self.assertEqual(b'source',self.source.read_bytes()); load_result(previous)
        reports=[json.loads(p.read_text()) for p in self.output.glob('hero/animation/mia_*/report.json')]
        self.assertEqual(1,sum(r['status']=='FAILED' for r in reports))

    def test_service_check_does_not_create_an_asset_or_launch_blender(self):
        answers=[]; worker=MiaWorker('check',output_root=self.output); worker.completed.connect(answers.append)
        def execute(command,log,timeout):
            write_json(Path(log).parent/'bridge_result.json',{'ok':True,'message':'available'})
        with patch.object(worker,'execute',side_effect=execute) as run:
            worker.run()
        self.assertEqual(['available'],answers); self.assertEqual(1,run.call_count)
        self.assertFalse(self.output.exists())

    def test_bridge_keeps_intermediate_generator_outputs(self):
        spec=importlib.util.spec_from_file_location('mia_bridge_fixture',ROOT/'scripts/mia_bridge.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        fields=[{'type':'model3d','props':{'label':'Input 3D Model'}},]
        labels=['No Fingers','Input Rest Pose','Input Rest Parts','Input is GS','Opacity Threshold',
                'Restore Global Transform','Use Normal','Weight Post-Processing','Bone Name of Weight Visualization',
                'Reset to Rest','Animation File','Retarget Animation to Character','In Place']
        fields += [{'type':'checkbox','props':{'label':label}} for label in labels]
        downloads=self.root/'downloads'; downloads.mkdir()
        for ext in ('.glb','.fbx'): (downloads/('input'+ext)).write_bytes(b'export')
        request=self.root/'request.json'
        write_json(request,{'url':'http://127.0.0.1:7860','input':str(self.root/'input.glb'),
            'pose':'A-pose','animation':'none','no_fingers':True,'timeout':30})
        job=SimpleNamespace(result=lambda **kw:({'__type__':'update'},),outputs=lambda:[(str(downloads/'input.glb'),str(downloads/'input.fbx'))])
        client=SimpleNamespace(submit=lambda *a,**kw:job)
        with patch.object(module,'config_inputs',return_value=fields),patch('gradio_client.Client',return_value=client),patch('gradio_client.handle_file',side_effect=lambda p:p):
            module.run('generate',str(request))
        self.assertEqual(b'export',(self.root/'model.glb').read_bytes())
        self.assertEqual(b'export',(self.root/'model.fbx').read_bytes())

    def test_mia_success_shows_automatic_result_instead_of_manual_instructions(self):
        previous=self.ready()
        pm=PipelineManager(self.output); pm.create_asset('hero');pm.update_stage('hero','export','completed',{'model':self.source})
        page=AnimationPage(output_root=self.output);self.addCleanup(page.deleteLater);page.set_asset('hero')
        page._operation='mia_generate';page._pending=('ok',str(previous));page.finished()
        self.assertIn('Rig automático salvo',page.status.text())
        self.assertEqual(str(previous),page.mia_results.currentData())

    def test_ui_responsive_blocks_duplicates_and_preserves_prior_result(self):
        previous=self.ready()
        pm=PipelineManager(self.output); pm.create_asset('hero');pm.update_stage('hero','export','completed',{'model':self.source})
        page=AnimationPage(output_root=self.output);self.addCleanup(page.deleteLater);page.set_asset('hero')
        self.assertEqual(1,page.mia_results.count());self.assertTrue(page.mia_view.isEnabled())
        ticks=[];timer=QTimer();timer.timeout.connect(lambda:ticks.append(1));timer.start(10)
        def work(worker):
            time.sleep(.25);worker.failed.emit('offline')
        with patch.object(MiaWorker,'run',work):
            page.start_mia('generate');worker=page.worker;page.start_mia('generate')
            self.assertIs(worker,page.worker);self.assertFalse(page.set_asset('other'))
            self.assertFalse(page.mia_generate.isEnabled())
            end=time.monotonic()+3
            while page.is_busy() and time.monotonic()<end: APP.processEvents();time.sleep(.01)
        timer.stop();self.assertFalse(page.is_busy());self.assertGreater(len(ticks),5)
        self.assertIn('offline',page.status.text());self.assertEqual(str(previous),page.mia_results.currentData())


if __name__=='__main__': unittest.main()
