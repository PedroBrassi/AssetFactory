from services.settings import find_blender
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent




class QualityAgent:

    def diagnose(self):
        script = ROOT / "scripts" / "blender_diagnostic.py"

        command = [
            str(find_blender()),
            "--background",
            "--factory-startup",
            "--python",
            str(script)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=120
        )

        if result.returncode != 0:
            raise RuntimeError(
                result.stderr or result.stdout
            )

        for line in result.stdout.splitlines():
            if line.startswith("ASSET_FACTORY_RESULT="):
                return json.loads(
                    line.split("=", 1)[1]
                )

        raise RuntimeError(
            "Blender nao retornou diagnostico valido."
        )
