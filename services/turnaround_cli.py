import os
from pathlib import Path

from requests import session

from agents.image_agent import ImageAgent, ROOT
from services.turnaround_session import TurnaroundSession
from services.asset_export import AssetExportService
from services.image_normalizer import ImageNormalizer


def show_image(path):
    path = Path(path).resolve()
    print(f"\nImagem: {path}")

    if os.name == "nt":
        os.startfile(str(path))


def choose(prompt, options):
    while True:
        answer = input(prompt).strip().lower()
        if answer in options:
            return answer
        print("Opcao invalida.")


def process_session(session):
    data = session.load()
    print(f"\nSessao: {session.name}")

    for view in session.pending_views():
        while True:
            data = session.load()
            info = data["views"][view]

            candidate = (
                session.folder / "candidates" /
                f"{view}_candidate.png"
            )

            candidate_info = info.get("candidate")
            expected_candidate = str(
                Path("candidates") / f"{view}_candidate.png"
            )

            if (
                not candidate.is_file()
                or candidate_info != expected_candidate
            ):
                print(f"\nGerando perspectiva {view.upper()}...")
                result = session.generate_candidate(view)
                candidate = result["image_path"]

            show_image(candidate)

            print(f"\n=== APROVACAO: {view.upper()} ===")
            print("[a] Aprovar")
            print("[r] Regenerar")
            print("[e] Editar prompt e regenerar")
            print("[n] Interromper e preservar progresso")

            choice = choose("Escolha: ", {"a", "r", "e", "n"})

            if choice == "a":
                destination = session.approve(view)
                print(f"[OK] Vista aprovada: {destination}")
                break

            if choice == "n":
                data["status"] = "interrupted"
                session.save(data)
                print("[OK] Progresso preservado.")
                return

            if choice == "e":
                new_prompt = input(
                    "Novo prompt para esta perspectiva: "
                ).strip()

                if not new_prompt:
                    print("Prompt vazio. Nenhuma alteracao.")
                    continue

                session.generate_candidate(view, prompt=new_prompt)
                continue

            if choice == "r":
                session.generate_candidate(view)
                continue

    summary = session.summary()

    print("\n=== RESULTADO DAS PERSPECTIVAS ===")
    for view, approved in summary["approved"].items():
        print(f"{view}: {'OK' if approved else 'PENDENTE'}")

    if summary["pending"]:
        print("\nExportacao pendente: existem vistas nao aprovadas.")
        return

    multiview_folder = session.folder / "multiview"

    sources = {
        view: multiview_folder / f"{view}.png"
        for view in ("front", "back", "left", "right")
    }

    for view, path in sources.items():
        if not path.is_file():
            raise FileNotFoundError(
                f"Vista nao encontrada para exportacao: {path}"
            )

    exporter = AssetExportService()

    reference_path = session.folder / "base.png"
    if reference_path.is_file():
        exported_reference = exporter.export_reference(
            session.name,
            reference_path
        )
        print(f"\n[OK] Referencia exportada: {exported_reference}")

    exported = exporter.export_multiview(session.name, sources)

    print("\n[OK] Perspectivas exportadas:")
    for view, path in exported.items():
        print(f"{view}: {path}")

        print("\n=== NORMALIZACAO AUTOMATICA ===")

    normalizer = ImageNormalizer()
    result = normalizer.normalize_asset(
        object_name=session.name,
        export_root=exporter.export_root,
    )

    print("\n[OK] Normalizacao concluida:")
    print(f"front: {result.front}")
    print(f"back: {result.back}")
    print(f"left: {result.left}")
    print(f"right: {result.right}")
    print(f"all_poses: {result.all_poses}")


def new_session():
    agent = ImageAgent()

    name = input("\nNome do objeto/personagem: ").strip()
    agent._validate_name(name)

    session = TurnaroundSession(name)

    if session.metadata_path.exists():
        print("Ja existe uma sessao com esse nome.")
        print("Utilize a opcao de retomar.")
        return

    base = session.folder / "base.png"
    front = session.folder / "front.png"

    description = input("Descreva o objeto/personagem: ").strip()
    if not description:
        print("Descricao obrigatoria.")
        return

    if base.is_file():
        print(f"\nJa existe uma imagem base: {base}")
        answer = choose(
            "[u] Usar existente / [c] Cancelar: ",
            {"u", "c"},
        )
        if answer == "c":
            return

        if front.exists() and front.read_bytes() != base.read_bytes():
            print(
                "A imagem front.png existente e diferente da base.png. "
                "Use outro nome para preservar as imagens anteriores."
            )
            return
    else:
        while True:
            print("\nGerando previa com SDXL...")
            base = agent.generate(name, description)
            show_image(base)

            print("\n[a] Aprovar  [r] Regenerar")
            print("[e] Editar prompt  [n] Cancelar")
            answer = choose("Escolha: ", {"a", "r", "e", "n"})

            if answer == "a":
                break
            if answer == "n":
                print("Geracao cancelada.")
                return
            if answer == "e":
                updated = input("Novo prompt: ").strip()
                if updated:
                    description = updated

    show_image(base)
    confirmation = choose(
        "\nConfirma esta imagem como referencia? (s/n): ",
        {"s", "n"},
    )
    if confirmation != "s":
        return

    session.start(description)
    process_session(session)


def resume_session():
    sessions = []

    for path in (ROOT / "output").glob(
        "*/images/turnaround_session.json"
    ):
        try:
            session = TurnaroundSession(path.parent.parent.name)
            if session.pending_views():
                sessions.append(session)
        except (OSError, ValueError, KeyError):
            continue

    if not sessions:
        print("\nNenhuma sessao pendente encontrada.")
        return

    print("\n=== SESSOES PENDENTES ===")
    for index, session in enumerate(sessions, 1):
        print(f"[{index}] {session.name}")

    value = input("Numero da sessao (0 para cancelar): ").strip()

    if value == "0":
        return

    if not value.isdigit() or not (1 <= int(value) <= len(sessions)):
        print("Sessao invalida.")
        return

    process_session(sessions[int(value) - 1])

