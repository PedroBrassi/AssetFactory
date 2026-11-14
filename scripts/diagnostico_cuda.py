import sys

print("=== PYTHON ===")
print(sys.version)

try:
    import torch

    print("\n=== PYTORCH ===")
    print("Versao:", torch.__version__)
    print("CUDA do PyTorch:", torch.version.cuda)

    available = torch.cuda.is_available()
    print("GPU disponivel:", available)

    if available:
        props = torch.cuda.get_device_properties(0)

        print("GPU:", props.name)
        print("VRAM GB:", round(props.total_memory / (1024**3), 2))

        print("\n=== TESTE CUDA ===")

        tensor = torch.tensor(
            [1.0, 2.0, 3.0],
            device="cuda"
        )

        print("Tensor:", tensor.cpu().tolist())
        print("STATUS: PASS")

    else:
        print("STATUS: GPU INDISPONIVEL")

except Exception as error:
    print("STATUS: FALHA")
    print("ERRO:", repr(error))
    sys.exit(1)
