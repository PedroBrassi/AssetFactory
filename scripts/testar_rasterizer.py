import sys
from pathlib import Path

source = Path(sys.argv[1])

# Tornar o pacote compilado acessivel
sys.path.insert(0, str(source))
sys.path.insert(0, str(source.parent))

print("=== TESTE DO RASTERIZER ===")

try:
    import torch
    import custom_rasterizer_kernel

    print("CUDA:", torch.cuda.is_available())
    print("Kernel compilado: PASS")

    import custom_rasterizer

    print("Pacote custom_rasterizer: PASS")
    print("RESULTADO: PASS")

except Exception as error:
    print("RESULTADO: FALHA")
    print("ERRO:", repr(error))
    raise
