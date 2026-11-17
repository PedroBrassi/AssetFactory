"""Regression checks for local-only persistence and the supported CLI routes."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import main as cli
from services.settings import load_settings
from services.pipeline_manager import PipelineManager


class LocalWorkflowTests(unittest.TestCase):
    def test_obsolete_storage_environment_does_not_publish_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); external=root/'external'; output=root/'output'
            settings=load_settings(root,environ={'ASSETFACTORY_DRIVE_ROOT':str(external)})
            self.assertNotIn('storage',settings.data)
            image=root/'image.png';image.write_bytes(b'fixture')
            manager=PipelineManager(output);manager.create_asset('hero')
            manager.update_stage('hero','image','awaiting_approval',{'image':image})
            self.assertFalse(external.exists())
            self.assertEqual(str(image),manager.load_asset('hero')['stages']['image']['files']['image'])

    def test_cli_diagnostic_uses_existing_dependency_checks(self):
        def results(emit):
            emit(SimpleNamespace(status='ok',name='Blender',detail='found'))
        text=io.StringIO()
        with patch.object(cli,'DependencyDiagnostics') as diagnostic,redirect_stdout(text):
            diagnostic.return_value.run.side_effect=results
            cli.diagnosticar()
        self.assertIn('[ok] Blender: found',text.getvalue())

    def test_old_optimization_menu_entry_cannot_run_a_placeholder(self):
        text=io.StringIO()
        with patch('builtins.input',side_effect=['5','0']),redirect_stdout(text): cli.main()
        self.assertIn('Opcao invalida',text.getvalue())
        self.assertNotIn('[5]',text.getvalue())

    def test_cli_reconstruction_calls_the_working_agent_directly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'input').mkdir();image=root/'input/hero.png';image.write_bytes(b'fixture')
            with patch.object(cli,'ROOT',root),patch('builtins.input',side_effect=['hero','hero.png']),patch.object(cli,'MeshAgent') as agent,redirect_stdout(io.StringIO()):
                agent.return_value.generate.return_value={'status':'completed'}
                cli.reconstruir_modelo()
                agent.return_value.generate.assert_called_once_with(image,'hero')


if __name__=='__main__': unittest.main()
