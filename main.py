from pathlib import Path

from agents.mesh_agent import MeshAgent
from services.dependency_diagnostics import DependencyDiagnostics

from services.asset_flow import new_preview, generate_views
from services.turnaround_cli import resume_session


ROOT = Path(__file__).resolve().parent


def diagnosticar():
    print("\n=== DIAGNOSTICO DO AMBIENTE ===")
    DependencyDiagnostics().run(
        lambda result: print(f"[{result.status}] {result.name}: {result.detail}")
    )


def reconstruir_modelo():
    print("\n=== RECONSTRUCAO 3D ===")
    name = input("Nome do objeto/personagem: ").strip()

    if not name:
        print("Nome obrigatorio.")
        return

    if not all(
        c.isascii() and (c.isalnum() or c in "-_")
        for c in name
    ):
        print("Use apenas letras, numeros, - e _ no nome.")
        return

    print("\nInforme o nome de uma imagem dentro de input/")
    image_name = input("Imagem: ").strip().strip('"')

    if not image_name:
        print("Imagem obrigatoria.")
        return

    image_path = ROOT / "input" / image_name

    if not image_path.is_file():
        print(f"Imagem nao encontrada: {image_path}")
        return

    result = MeshAgent().generate(image_path, name)
    print("\nRESULTADO:", result["status"])


def main():
    while True:
        print("\n=== ASSET FACTORY ===\n")
        print("[1] Nova geracao de imagem")
        print("[2] Retomar sessao de geracao")
        print("[3] Gerar vistas adicionais com FLUX.3")
        print("[4] Reconstruir objeto 3D a partir de imagem")
        print("[6] Diagnosticar ambiente")
        print("[0] Sair")

        choice = input("\nEscolha: ").strip()

        if choice == "0":
            print("Encerrando.")
            break

        actions = {
            "1": new_preview,
            "2": resume_session,
            "3": generate_views,
            "4": reconstruir_modelo,
            "6": diagnosticar,
        }

        action = actions.get(choice)

        if action is None:
            print("Opcao invalida.")
            continue

        try:
            action()
        except KeyboardInterrupt:
            print("\nOperacao interrompida.")
        except Exception as error:
            print(f"\nERRO: {error}")


if __name__ == "__main__":
    main()
