
import argparse
import json
import struct
from pathlib import Path


def extract_texture(source, destination):
    source = Path(source).resolve()
    destination = Path(destination).resolve()

    with source.open("rb") as file:
        magic, version, total_length = struct.unpack(
            "<4sII", file.read(12)
        )

        if magic != b"glTF":
            raise ValueError("Arquivo GLB inválido.")

        if version != 2:
            raise ValueError("Versão GLB não suportada.")

        json_data = None
        binary_data = None

        while file.tell() < total_length:
            header = file.read(8)

            if len(header) != 8:
                raise ValueError(
                    "Cabeçalho de chunk incompleto."
                )

            length, chunk_type = struct.unpack(
                "<I4s", header
            )

            content = file.read(length)

            if len(content) != length:
                raise ValueError(
                    "Chunk incompleto."
                )

            if chunk_type == b"JSON":
                json_data = json.loads(content)

            elif chunk_type == b"BIN\x00":
                binary_data = content

    if json_data is None or binary_data is None:
        raise ValueError(
            "GLB sem JSON ou BIN."
        )

    images = json_data.get("images", [])

    if not images:
        raise ValueError(
            "Nenhuma imagem encontrada."
        )

    image_info = images[0]

    if "bufferView" not in image_info:
        raise ValueError(
            "Imagem não incorporada em bufferView."
        )

    view_index = image_info["bufferView"]
    view = json_data["bufferViews"][view_index]

    buffer_index = view.get("buffer", 0)

    if buffer_index != 0:
        raise ValueError(
            "Buffer externo não suportado."
        )

    offset = view.get("byteOffset", 0)
    size = view["byteLength"]

    image_bytes = binary_data[
        offset:offset + size
    ]

    if len(image_bytes) != size:
        raise ValueError(
            "Dados da imagem incompletos."
        )

    mime = image_info.get("mimeType")

    if mime != "image/png":
        raise ValueError(
            f"Esperado PNG, recebido: {mime}"
        )

    if not image_bytes.startswith(
        b"\x89PNG\r\n\x1a\n"
    ):
        raise ValueError(
            "Assinatura PNG inválida."
        )

    if destination.exists():
        raise FileExistsError(
            f"Arquivo já existe: {destination}"
        )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination.write_bytes(image_bytes)

    print("[OK] Textura extraída")
    print("Origem:", source)
    print("Destino:", destination)
    print("Tamanho:", len(image_bytes), "bytes")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        required=True,
    )

    parser.add_argument(
        "--output",
        required=True,
    )

    args = parser.parse_args()

    extract_texture(
        args.source,
        args.output,
    )


if __name__ == "__main__":
    main()
