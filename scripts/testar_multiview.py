from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.image_agent import ImageAgent

agent = ImageAgent()
result = agent.generate_multiview("heroi_teste", seed=1234)

print("\n=== RESULTADO MULTIVIEW ===")
for key, value in result.items():
    print(f"{key}: {value}")
