from services.settings import get_settings

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from gradio_client import Client, handle_file


ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"

SUPPORTED_IMAGE_FORMATS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
)

ALLOWED_STEPS = (5, 20, 30, 40)
ALLOWED_RESOLUTIONS = (256, 384)


class MeshAgent:
    def __init__(self, url=None):
        self.url = url or get_settings().hunyuan_url
        self.client = None

    def connect(self):
        """Conecta à API do Hunyuan3D."""

        if self.client is not None:
            return

        print("[MeshAgent] Conectando ao Hunyuan3D...")

        self.client = Client(
            self.url,
            verbose=False,
        )

        print("[MeshAgent] Conectado.")

    def _validate_image_file(
        self,
        path_value,
        label="imagem",
    ):
        """Valida uma imagem de entrada."""

        if path_value is None:
            return None

        path = Path(path_value).resolve()

        if not path.is_file():
            raise FileNotFoundError(
                f"{label.capitalize()} nao encontrada: "
                f"{path}"
            )

        if path.suffix.lower() not in SUPPORTED_IMAGE_FORMATS:
            raise ValueError(
                f"Formato nao suportado em {label}: "
                f"{path.suffix}"
            )

        return path

    def _validate_parameters(
        self,
        name,
        steps,
        octree_resolution,
        guidance_scale,
    ):
        """Valida nome e parâmetros de geração."""

        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]+",
            name,
        ):
            raise ValueError(
                "O nome do personagem deve conter apenas "
                "letras, numeros, hifen ou sublinhado."
            )

        if (
            isinstance(steps, bool)
            or not isinstance(steps, int)
            or steps not in ALLOWED_STEPS
        ):
            raise ValueError(
                "Steps deve ser 5, 20, 30 ou 40."
            )

        if (
            isinstance(octree_resolution, bool)
            or not isinstance(octree_resolution, int)
            or octree_resolution not in ALLOWED_RESOLUTIONS
        ):
            raise ValueError(
                "Octree resolution deve ser 256 ou 384."
            )

        if (
            isinstance(guidance_scale, bool)
            or not isinstance(guidance_scale, (int, float))
            or not 1.0 <= guidance_scale <= 10.0
        ):
            raise ValueError(
                "Guidance scale deve estar entre 1.0 e 10.0."
            )

    def _save_result(self, source, destination):
        """Salva e valida um arquivo GLB retornado."""

        if isinstance(source, dict):
            source = source.get("path")

        if not source:
            return None

        source = Path(source).resolve()
        destination = Path(destination).resolve()

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if not source.is_file():
            raise FileNotFoundError(
                "Arquivo retornado nao encontrado: "
                f"{source}"
            )

        with source.open("rb") as file:
            signature = file.read(4)

        if signature != b"glTF":
            raise ValueError(
                f"Arquivo retornado nao e GLB: {source}"
            )

        if source != destination:
            shutil.copy2(source, destination)

        return str(destination)

    def generate(
        self,
        image_path,
        name="personagem",
        front_path=None,
        back_path=None,
        left_path=None,
        right_path=None,
        steps=20,
        octree_resolution=256,
        guidance_scale=5.0,
    ):
        """
        Executa a reconstrução 3D usando Hunyuan3D-2mv.

        Parâmetros:
            image_path: imagem principal
            name: nome do personagem
            front_path: perspectiva frontal
            back_path: perspectiva traseira
            left_path: perspectiva esquerda
            right_path: perspectiva direita
            steps: 5, 20, 30 ou 40
            octree_resolution: 256 ou 384
            guidance_scale: valor entre 1.0 e 10.0

        Retorna:
            Dicionário contendo os arquivos GLB,
            parâmetros utilizados e relatório.
        """

        # ==================================
        # Validação
        # ==================================

        self._validate_parameters(
            name,
            steps,
            octree_resolution,
            guidance_scale,
        )

        image_path = self._validate_image_file(
            image_path,
            label="imagem principal",
        )

        if image_path is None:
            raise ValueError(
                "A imagem principal e obrigatoria."
            )

        validated_views = {
            "front": self._validate_image_file(
                front_path,
                label="vista frontal",
            ),
            "back": self._validate_image_file(
                back_path,
                label="vista traseira",
            ),
            "left": self._validate_image_file(
                left_path,
                label="vista esquerda",
            ),
            "right": self._validate_image_file(
                right_path,
                label="vista direita",
            ),
        }

        # ==================================
        # Diretório de saída
        # ==================================

        output_dir = OUTPUT_DIR / name

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        # ==================================
        # Informações da geração
        # ==================================

        print("\n=== MESH AGENT ===")

        print(
            "[MeshAgent] Personagem:",
            name,
        )

        print(
            "[MeshAgent] Imagem principal:",
            image_path,
        )

        print(
            "[MeshAgent] Perspectivas utilizadas:"
        )

        for view_name, view_path in validated_views.items():
            print(
                f"  - {view_name}: {view_path}"
            )

        print(
            "[MeshAgent] Steps:",
            steps,
        )

        print(
            "[MeshAgent] Octree resolution:",
            octree_resolution,
        )

        print(
            "[MeshAgent] Guidance scale:",
            guidance_scale,
        )

        # ==================================
        # Conexão com Hunyuan
        # ==================================

        if self.client is None:
            self.connect()

        print(
            "[MeshAgent] Iniciando geracao 3D..."
        )

        # ==================================
        # Reconstrução 3D
        # ==================================

        result = self.client.predict(
            caption=None,
            image=handle_file(str(image_path)),

            mv_image_front=(
                handle_file(
                    str(validated_views["front"])
                )
                if validated_views["front"]
                else None
            ),

            mv_image_back=(
                handle_file(
                    str(validated_views["back"])
                )
                if validated_views["back"]
                else None
            ),

            mv_image_left=(
                handle_file(
                    str(validated_views["left"])
                )
                if validated_views["left"]
                else None
            ),

            mv_image_right=(
                handle_file(
                    str(validated_views["right"])
                )
                if validated_views["right"]
                else None
            ),

            steps=steps,
            guidance_scale=guidance_scale,
            seed=1234,
            octree_resolution=octree_resolution,
            check_box_rembg=True,
            num_chunks=8000,
            randomize_seed=False,
            api_name="/generation_all",
        )

        # ==================================
        # Validação da resposta
        # ==================================

        if (
            not isinstance(result, (list, tuple))
            or len(result) != 5
        ):
            raise RuntimeError(
                "Resposta inesperada da API: "
                f"{repr(result)[:1000]}"
            )

        raw_file, textured_file, html, stats, seed = result

        # ==================================
        # Salvar arquivos GLB
        # ==================================

        raw_path = self._save_result(
            raw_file,
            output_dir / "raw.glb",
        )

        textured_path = self._save_result(
            textured_file,
            output_dir / "textured.glb",
        )

        if not raw_path and not textured_path:
            raise RuntimeError(
                "O Hunyuan nao retornou nenhum GLB."
            )

        # ==================================
        # Relatório
        # ==================================

        report = {
            "name": name,
            "created_at": datetime.now().isoformat(),
            "input": str(image_path),

            "views": {
                key: str(value) if value else None
                for key, value in validated_views.items()
            },

            "parameters": {
                "steps": steps,
                "guidance_scale": guidance_scale,
                "octree_resolution": octree_resolution,
                "num_chunks": 8000,
                "seed_requested": 1234,
                "randomize_seed": False,
                "check_box_rembg": True,
            },

            "raw": raw_path,
            "textured": textured_path,
            "seed": seed,
            "mesh_stats": stats,
            "preview_html": html,
            "status": (
                "PASS"
                if textured_path
                else "PARTIAL"
            ),
        }

        report_path = (
            output_dir / "report.json"
        )

        report_path.write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
                default=str,
            ),
            encoding="utf-8",
        )

        # ==================================
        # Finalização
        # ==================================

        print(
            "\n[MeshAgent] Geracao finalizada."
        )

        print(
            "[MeshAgent] Geometria:",
            raw_path,
        )

        print(
            "[MeshAgent] Texturizado:",
            textured_path,
        )

        print(
            "[MeshAgent] Relatorio:",
            report_path,
        )

        return report
