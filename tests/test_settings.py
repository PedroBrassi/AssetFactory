from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from services.settings import ConfigurationError, DEFAULTS, find_blender, load_settings
from services.server_launch import build_launch
from agents.image_agent import ImageAgent
from agents.mesh_agent import MeshAgent
from services.flux_turnaround import FluxTurnaroundService
from services.dependency_diagnostics import DependencyDiagnostics

ROOT = Path(__file__).resolve().parents[1]


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, relative, text="fixture"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def settings(self, data=None, env=None):
        if data is not None:
            self.write("config/application.json", json.dumps(data))
        return load_settings(self.root, environ=env or {})

    def test_committed_defaults_preserve_existing_generation_behavior(self):
        config = json.loads((ROOT / "config/application.json").read_text(encoding="utf-8"))
        self.assertEqual(DEFAULTS, config)
        settings = self.settings(config)
        self.assertEqual((768, 1024, 25, 6.0), tuple(settings.image[k] for k in ("width", "height", "steps", "cfg")))
        self.assertEqual("http://127.0.0.1:8188", settings.comfy_url)
        self.assertEqual("http://127.0.0.1:8080", settings.hunyuan_url)

    def test_paths_are_relative_to_project_independent_of_working_directory(self):
        settings = self.settings({"comfyui": {"root": "external/comfy"}})
        self.assertEqual(self.root / "external/comfy/ComfyUI", settings.comfy_app)
        self.assertEqual(self.root / "external/comfy/.venv/Scripts/python.exe", settings.comfy_python)

    def test_dotenv_and_environment_precedence_do_not_execute_commands(self):
        self.write(".env", 'ASSETFACTORY_COMFY_PORT=9191\nASSETFACTORY_COMFY_ROOT="external with spaces"\nSECRET=ignored\n')
        settings = self.settings({"comfyui": {"port": 8282}}, {"ASSETFACTORY_COMFY_PORT": "9292"})
        self.assertEqual("http://127.0.0.1:9292", settings.comfy_url)
        self.assertEqual(self.root / "external with spaces/ComfyUI", settings.comfy_app)

    def test_alternate_json_and_wildcard_listener(self):
        path = self.write("local.json", json.dumps({"comfyui": {"host": "0.0.0.0", "port": 9999}}))
        settings = self.settings(env={"ASSETFACTORY_CONFIG": str(path)})
        self.assertEqual("http://127.0.0.1:9999", settings.comfy_url)

    def test_invalid_ports_types_unknown_keys_and_sizes_are_rejected(self):
        cases = [{"comfyui": {"port": True}}, {"comfyui": {"port": 70000}},
                 {"image": {"width": 777}}, {"image": {"steps": 0}},
                 {"comfyui": {"prot": 1}}, {"unknown": {}},
                 {"gpu": {"poll_interval_ms": 10}}]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ConfigurationError):
                self.settings(case)

    def test_invalid_environment_port_and_missing_alternate_file(self):
        for env in ({"ASSETFACTORY_COMFY_PORT": "oops"}, {"ASSETFACTORY_CONFIG": "missing.json"}):
            with self.subTest(env=env), self.assertRaises(ConfigurationError):
                self.settings(env=env)

    def test_legacy_only_imports_settings_that_previously_had_effect(self):
        self.write("config/image_generation.json", json.dumps({"server_url": "http://localhost:9191", "default_width": 1024,
                                                             "default_negative_prompt": "legacy negative"}))
        settings = self.settings()
        self.assertEqual("http://localhost:9191", settings.comfy_url)
        self.assertEqual(768, settings.image["width"])
        self.assertEqual("legacy negative", settings.image["negative_prompt"])
        current = self.settings({"comfyui": {"port": 9292}})
        self.assertEqual("http://127.0.0.1:9292", current.comfy_url)

    def test_loader_is_read_only(self):
        self.write("config/application.json", "{}")
        self.write("models/existing.txt")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.settings()
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_image_client_uses_configured_workflow_without_server(self):
        settings = self.settings({"image": {"width": 512, "height": 768, "steps": 11, "cfg": 4.5, "seed": 42},
                                  "models": {"sdxl_checkpoint": "custom.safetensors"}})
        agent = ImageAgent(settings)
        agent._submit_and_wait = Mock(return_value=("id", {"outputs": {"9": {"images": [{}]}}}))
        agent._download_history_image = lambda info, dest: dest.write_bytes(b"fixture")
        with patch.object(agent, "_output_folder", return_value=self.root):
            agent.generate("fixture", "prompt")
        workflow = agent._submit_and_wait.call_args.args[0]
        self.assertEqual("custom.safetensors", workflow["4"]["inputs"]["ckpt_name"])
        self.assertEqual(512, workflow["5"]["inputs"]["width"])
        self.assertEqual(11, workflow["3"]["inputs"]["steps"])
        self.assertEqual(42, workflow["3"]["inputs"]["seed"])
        self.assertEqual(4.5, workflow["3"]["inputs"]["cfg"])

    def test_flux_models_and_parameters_are_applied_without_altering_template(self):
        original = (ROOT / "workflows/turnaround_edit_api.json").read_text(encoding="utf-8-sig")
        self.write("workflows/custom.json", original)
        settings = self.settings({"workflows": {"turnaround": "workflows/custom.json"},
                                  "models": {"flux_unet": "custom.safetensors"}, "flux": {"steps": 9}})
        service = FluxTurnaroundService(ImageAgent(settings))
        result = service.build_workflow("ref.png", "prompt", 123)
        self.assertEqual("custom.safetensors", result["128:101"]["inputs"]["unet_name"])
        self.assertEqual(9, result["128:107"]["inputs"]["steps"])
        self.assertEqual(original, (self.root / "workflows/custom.json").read_text(encoding="utf-8"))

    def test_mesh_client_default_endpoint_comes_from_settings(self):
        settings = self.settings({"hunyuan": {"host": "localhost", "port": 9090}})
        with patch("agents.mesh_agent.get_settings", return_value=settings):
            self.assertEqual("http://localhost:9090", MeshAgent().url)

    def test_launchers_and_client_urls_share_host_port_and_external_paths(self):
        settings = self.settings({"comfyui": {"root": "thirdparty/comfy", "port": 9191, "low_vram": False},
                                  "hunyuan": {"root": "thirdparty/hunyuan", "port": 9090}})
        for path in (settings.comfy_python, settings.comfy_app / "main.py", settings.hunyuan_python, settings.hunyuan_app):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        settings.hunyuan_rasterizer.mkdir(parents=True)
        command, directory, env = build_launch("comfyui", settings)
        self.assertIn("9191", command)
        self.assertNotIn("--lowvram", command)
        self.assertEqual(settings.comfy_app, directory)
        command, directory, env = build_launch("hunyuan_mv", settings)
        self.assertIn("--mv", command)
        self.assertIn("9090", command)
        self.assertEqual(str(settings.hunyuan_cache), env["HF_HUB_CACHE"])

    def test_blender_explicit_path_is_shared_and_never_silently_falls_back(self):
        settings = self.settings({"blender": {"executable": "external/blender.exe"}})
        with self.assertRaises(FileNotFoundError):
            find_blender(settings)
        self.write("external/blender.exe")
        self.assertEqual(self.root / "external/blender.exe", find_blender(settings))

    def test_diagnostic_uses_configured_paths_endpoints_and_sdxl(self):
        self.settings({"comfyui": {"root": "external/comfy", "port": 9191},
                       "hunyuan": {"port": 9090}, "models": {"sdxl_checkpoint": "custom.safetensors"}})
        self.write("external/comfy/ComfyUI/models/checkpoints/custom.safetensors")
        fetch = Mock(side_effect=OSError("offline"))
        results = {r.name: r for r in DependencyDiagnostics(self.root, fetch=fetch).checks()}
        self.assertEqual("ok", results["Modelo SDXL da prévia"].status)
        self.assertIn("http://127.0.0.1:9191/system_stats", [call.args[0] for call in fetch.call_args_list])
        self.assertIn("http://127.0.0.1:9090/gradio_api/info", [call.args[0] for call in fetch.call_args_list])


if __name__ == "__main__":
    unittest.main(verbosity=2)
