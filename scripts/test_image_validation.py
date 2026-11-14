
import json
import sys

from agents.image_validation_agent import (
    ImageValidationAgent,
)


def main():
    if len(sys.argv) != 3:
        print(
            "Uso: python -m scripts.test_image_validation "
            "<imagem> <nome_do_ativo>"
        )
        return 1

    image_path = sys.argv[1]
    asset_name = sys.argv[2]

    agent = ImageValidationAgent()

    report, report_path = agent.analyze_and_save(
        image_path,
        asset_name,
    )

    print(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        )
    )

    print(
        f"\n[OK] Relatório salvo em: {report_path}"
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
