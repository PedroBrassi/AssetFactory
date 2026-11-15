"""Persistence, approval gates and async UI checks without Blender or models."""
import ast
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from services.animation_workspace import create_workspace,load_project,load_landmarks,validate_landmarks,write_json,digest,backend_command
from services.pipeline_manager import PipelineManager
from ui.pages.animation import AnimationPage
from ui.workers.animation_worker import AnimationWorker

APP=QApplication.instance() or QApplication([])
ROOT=Path(__file__).resolve().parents[1]


def pump(condition,timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        APP.processEvents()
        if condition(): return True
        time.sleep(.01)
    return False


class WorkspaceFixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.source=self.root/"model with spaces.glb"; self.source.write_bytes(b"fixture")
        self.output=self.root/"output"
    def workspace(self):
        folder=create_workspace(self.source,"hero",self.output)
        marks={"schema_version":1,"model_sha256":digest(self.source),"space":"BLENDER_WORLD","approved":False,"revision":"fixture",
               "bones":{"spine":{"head":[0,0,0],"tail":[0,0,1]}}}
        write_json(folder/"landmarks.json",marks); (folder/"editor.blend").write_bytes(b"editor")
        return folder,marks


class WorkspaceTests(WorkspaceFixture):
    def test_model_is_copied_and_projects_are_versioned(self):
        original=self.source.read_bytes()
        a,_=self.workspace(); b,_=self.workspace()
        self.assertNotEqual(a,b)
        self.assertEqual(original,self.source.read_bytes())
        self.assertEqual(original,(a/"model.glb").read_bytes())
        self.assertEqual("blender_rigify",load_project(a)["backend"])
    def test_confirmation_required_and_reopens_from_disk(self):
        folder,marks=self.workspace()
        with self.assertRaisesRegex(ValueError,"confirme"): load_landmarks(folder)
        marks["approved"]=True; write_json(folder/"landmarks.json",marks)
        self.assertEqual(marks,load_landmarks(folder))
    def test_model_tampering_and_cross_model_points_are_rejected(self):
        folder,marks=self.workspace()
        with self.assertRaisesRegex(ValueError,"pertencem"): validate_landmarks(marks,"another",False)
        (folder/"model.glb").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"mudou"): load_project(folder)
    def test_invalid_coordinates_and_zero_length_are_rejected(self):
        _,marks=self.workspace()
        for value in ([0,0,float("nan")],[True,0,1],[0,1],[0,0,0]):
            invalid=deepcopy(marks); invalid["bones"]["spine"]["tail"]=value
            with self.assertRaises(ValueError): validate_landmarks(invalid,marks["model_sha256"],False)
    def test_invalid_asset_names_and_missing_files_do_not_create_projects(self):
        for name in ("../escape","a/b","", "nome com espaços"):
            with self.assertRaises(ValueError): create_workspace(self.source,name,self.output)
        with self.assertRaises(ValueError): create_workspace(self.root/"missing.glb","hero",self.output)
        self.assertFalse(self.output.exists())
    def test_commands_are_argument_lists_with_explicit_interactive_modes(self):
        folder,_=self.workspace()
        command=backend_command("C:/path with spaces/blender.exe","generate",folder)
        self.assertEqual("C:/path with spaces/blender.exe",command[0]); self.assertIn("--background",command)
        self.assertEqual(str(folder),command[-1])
        self.assertNotIn("--background",backend_command("blender","edit",folder))
        self.assertNotIn("--background",backend_command("blender","view",folder))
        with self.assertRaises(ValueError): backend_command("blender","arbitrary",folder)
    def test_worker_does_not_start_generation_without_confirmed_points(self):
        folder,_=self.workspace(); errors=[]
        worker=AnimationWorker("generate",folder=folder); worker.failed.connect(errors.append)
        with patch("ui.workers.animation_worker.find_blender",return_value=Path("blender.exe")),patch("ui.workers.animation_worker.subprocess.run") as run:
            worker.run(); run.assert_not_called()
        self.assertTrue(errors)


class AnimationUiTests(WorkspaceFixture):
    def setUp(self):
        super().setUp()
        manager=PipelineManager(self.output); manager.create_asset("hero"); manager.update_stage("hero","export","completed",{"model":self.source})
        self.page=AnimationPage(output_root=self.output)
    def tearDown(self):
        if self.page.worker:
            self.page.worker.wait(5000); pump(lambda:not self.page.is_busy())
        self.page.deleteLater(); APP.processEvents()
    def test_reopening_does_not_generate_or_launch_editors(self):
        self.workspace()
        with patch("ui.pages.animation.AnimationWorker") as worker,patch("ui.pages.animation.subprocess.Popen") as process:
            self.page.set_asset("hero"); worker.assert_not_called(); process.assert_not_called()
        self.assertEqual(1,self.page.workspaces.count()); self.assertFalse(self.page.generate_button.isEnabled())
    def test_saved_confirmation_enables_generation_and_invalid_model_blocks_it(self):
        folder,marks=self.workspace(); self.page.set_asset("hero")
        marks["approved"]=True; write_json(folder/"landmarks.json",marks); self.page.refresh_status()
        self.assertTrue(self.page.generate_button.isEnabled())
        (folder/"model.glb").write_bytes(b"modified"); self.page.refresh_status()
        self.assertFalse(self.page.generate_button.isEnabled())
    def test_background_work_keeps_timer_and_blocks_duplicate_or_asset_change(self):
        ticks=[]; timer=QTimer(); timer.timeout.connect(lambda:ticks.append(1)); timer.start(10)
        self.page.set_asset("hero")
        def fake_run(command,**kwargs):
            time.sleep(.25); (Path(command[-1])/"editor.blend").write_bytes(b"editor")
            return SimpleNamespace(returncode=0)
        with patch("ui.workers.animation_worker.find_blender",return_value=Path("blender.exe")),patch("ui.workers.animation_worker.subprocess.run",side_effect=fake_run) as run:
            self.page.create(); self.assertFalse(self.page.set_asset("other")); self.page.create()
            self.assertTrue(pump(lambda:not self.page.is_busy())); self.assertEqual(1,run.call_count)
        timer.stop(); self.assertGreater(len(ticks),5)
    def test_failed_job_keeps_previous_project(self):
        folder,_=self.workspace(); self.page.set_asset("hero")
        with patch("ui.workers.animation_worker.find_blender",side_effect=FileNotFoundError("missing blender")):
            self.page.create(); self.assertTrue(pump(lambda:not self.page.is_busy()))
        self.assertEqual(folder,self.page.folder()); self.assertIn("missing blender",self.page.status.text())
    def test_changed_points_mark_the_previous_result_as_stale(self):
        folder,marks=self.workspace(); marks["approved"]=True; write_json(folder/"landmarks.json",marks)
        result=folder/"result.blend"; result.write_bytes(b"previous")
        write_json(folder/"report.json",{"status":"READY_FOR_VISUAL_REVIEW","points_revision":"old","blend":str(result),"glb":str(self.source)})
        write_json(folder/"latest_run.json",{"report":str(folder/"report.json")})
        self.page.set_asset("hero")
        self.assertIn("mudaram",self.page.status.text()); self.assertTrue(self.page.generate_button.isEnabled())
    def test_close_guard_blocks_before_server_shutdown(self):
        tree=ast.parse((ROOT/"ui/main_window.py").read_text(encoding="utf-8-sig"))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="MainWindow")
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="closeEvent")
        namespace={"QMessageBox":SimpleNamespace(warning=Mock())}
        exec(compile(ast.Module(body=[method],type_ignores=[]),"close","exec"),namespace)
        event=SimpleNamespace(ignore=Mock())
        namespace["closeEvent"](SimpleNamespace(animation_page=SimpleNamespace(is_busy=lambda:True)),event)
        event.ignore.assert_called_once()


if __name__=="__main__": unittest.main()
