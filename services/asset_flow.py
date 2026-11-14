import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from agents.image_agent import ROOT, ImageAgent
from services.turnaround_cli import process_session
from services.turnaround_session import TurnaroundSession
from services.asset_export import AssetExportService


def _choose(question, valid):
    while True:
        answer = input(question).strip().lower()
        if answer in valid:
            return answer
        print("Opcao invalida.")


def _show_image(path):
    path = Path(path).resolve()
    print(f"\nImagem: {path}")

    if os.name == "nt":
        os.startfile(str(path))


def _approval_path(name):
    return ROOT / "output" / name / "images" / "preview_approval.json"


def _save_approval(name, prompt, image_path):
    destination = _approval_path(name)
    destination.parent.mkdir(parents=True, exist_ok=True)

    data = {
        "name": name,
        "prompt": prompt,
        "image": "base.png",
        "approved": True,
        "approved_at": datetime.now(timezone.utc).isoformat(),
    }

    temporary = destination.with_name(
        destination.name + "." + uuid.uuid4().hex + ".tmp"
    )

    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    os.replace(temporary, destination)


def new_preview():
    agent = ImageAgent()

    print("\n=== NOVA GERACAO DE IMAGEM ===")

    name = input("Nome do objeto/personagem: ").strip()
    agent._validate_name(name)

    folder = ROOT / "output" / name / "images"
    base = folder / "base.png"
    approval = _approval_path(name)

    if approval.exists():
        print("\nEste objeto ja possui uma previa aprovada.")
        print(f"Arquivo: {base}")
        print("Utilize a opcao [3] para gerar as perspectivas.")
        return

    if (folder / "turnaround_session.json").exists():
        print("\nJa existe uma sessao multiview para este objeto.")
        print("Nao sera permitido sobrescrever a imagem de referencia.")
        return

    prompt = input("Descreva o objeto/personagem: ").strip()

    if not prompt:
        print("A descricao nao pode estar vazia.")
        return

    use_existing = False

    if base.is_file():
        print("\nJa existe uma imagem-base nao aprovada neste fluxo.")
        _show_image(base)

        answer = _choose(
            "[u] Usar esta imagem / [g] Gerar outra / [n] Cancelar: ",
            {"u", "g", "n"}
        )

        if answer == "n":
            return

        use_existing = answer == "u"

    while True:
        if not use_existing:
            print("\nGerando previa com SDXL...")
            base = agent.generate(
                name=name,
                prompt=prompt,
                seed=agent.settings.image["seed"]
            )

        use_existing = False
        _show_image(base)

        print("\n[a] Aprovar imagem")
        print("[r] Regenerar com mesmo prompt")
        print("[e] Editar prompt e regenerar")
        print("[n] Cancelar")

        option = _choose("Escolha: ", {"a", "r", "e", "n"})

        if option == "a":
            # Exporta antes de registrar a aprovação.
            exporter = AssetExportService()
            exported = exporter.export_reference(name, base)

            _save_approval(name, prompt, base)

            print(f"\n[OK] Imagem aprovada: {base}")
            print(f"[OK] Referencia exportada: {exported}")
            print("[OK] Pronta para a opcao [3] do menu.")
            return

        if option == "n":
            print("\nPrevia nao aprovada. Imagem preservada.")
            return

        if option == "e":
            new_prompt = input("Novo prompt: ").strip()
            if new_prompt:
                prompt = new_prompt
            else:
                print("Prompt vazio. Mantendo o anterior.")


def generate_views():
    agent = ImageAgent()

    print("\n=== GERAR PERSPECTIVAS COM FLUX.3 ===")

    name = input("Nome do objeto/personagem: ").strip()
    agent._validate_name(name)

    approval = _approval_path(name)
    base = ROOT / "output" / name / "images" / "base.png"

    if not approval.is_file() or not base.is_file():
        print("\nImagem-base aprovada nao encontrada.")
        print("Utilize primeiro a opcao [1].")
        return

    metadata = json.loads(approval.read_text(encoding="utf-8-sig"))

    if not metadata.get("approved"):
        print("A imagem-base ainda nao foi aprovada.")
        return

    session = TurnaroundSession(name)

    if session.metadata_path.is_file():
        summary = session.summary()

        if not summary["pending"]:
            print("\nTodas as perspectivas ja foram aprovadas.")
            return

        print("\nSessao existente encontrada.")
        print("Continuando as perspectivas pendentes...")
    else:
        description = metadata.get("prompt", "").strip()

        if not description:
            print("Descricao da imagem-base nao encontrada.")
            return

        session.start(description)
        print("\n[OK] Sessao multiview criada.")

    process_session(session)
