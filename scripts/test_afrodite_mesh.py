from pathlib import Path
from agents.mesh_agent import MeshAgent


def main():
    root = Path(__file__).resolve().parent.parent

    front = root / "output" / "afrodite" / "image_final" / "final_20261112_194045_458858" / "front_final.png"
    side = root / "output" / "afrodite" / "image_final" / "final_20261112_194430_779310" / "side_final.png"
    back = root / "output" / "afrodite" / "image_final" / "final_20261112_194430_779310" / "back_final.png"

    for label, path in {
        "front": front,
        "side": side,
        "back": back,
    }.items():
        if not path.is_file():
            raise FileNotFoundError(f"Imagem '{label}' não encontrada: {path}")

    print("\n=== MESH AGENT ===")
    print("[MeshAgent] Personagem: afrodite_teste02")
    print(f"[MeshAgent] Imagem principal: {front}")
    print("[MeshAgent] Perspectivas utilizadas:")
    print(f"  - front: {front}")
    print(f"  - back: {back}")
    print(f"  - left: {side}")
    print(f"  - right: None")
    print("[MeshAgent] Steps: 20")
    print("[MeshAgent] Octree resolution: 256")
    print("[MeshAgent] Guidance scale: 5.0")

    agent = MeshAgent(url="http://127.0.0.1:8080")

    report = agent.generate(
        image_path=str(front),
        name="afrodite_teste02",
        front_path=str(front),
        back_path=str(back),
        left_path=str(side),
        right_path=None,
        steps=20,
        octree_resolution=256,
        guidance_scale=5.0,
    )

    print("\n=== RESULTADO ===")
    print("Status:", report.get("status"))
    print("Raw:", report.get("raw"))
    print("Textured:", report.get("textured"))
    print("Report:", report)


if __name__ == "__main__":
    main()