
import argparse

from pathlib import Path

from agents.image_enhancement_agent import (
    ImageEnhancementAgent,
)


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--asset",
        default="afrodite",
    )

    parser.add_argument(
        "--images",
        nargs="+",
        default=["front", "weapon"],
    )

    args = parser.parse_args()

    base = (
        ROOT
        / "output"
        / args.asset
        / "image_preparation"
    )

    sources = {
        name: base / f"{name}.png"
        for name in args.images
    }

    agent = ImageEnhancementAgent()

    print("=== ASSETFACTORY IMAGE ENHANCEMENT ===")

    output_dir, report = agent.enhance_batch(
        args.asset,
        sources,
    )

    print("\n=== RESULTADO ===")
    print("Pasta:", output_dir)
    print("Relatório:", report)


if __name__ == "__main__":
    main()
