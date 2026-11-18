"""Reproduce the Windows/Python 3.10 app environment without touching AI tools."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
LOCK_NAME = "requirements-windows-py310.lock"


def locked_versions(lock):
    pins = {}
    for line in lock.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(r"([\w.-]+)==([\w.+-]+) --hash=sha256:([a-f0-9]{64})", line)
        if not match:
            raise ValueError("Lock inválido: todas as dependências devem ter versão exata e SHA-256")
        pins[match[1]] = match[2]
    if not pins:
        raise ValueError("Lock de dependências vazio")
    return pins


def validate_platform():
    if os.name != "nt" or sys.version_info[:2] != (3, 10) or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("Este lock foi validado para Windows x64 com Python 3.10. Use esse Python para executar a preparação.")


def run(command, root):
    subprocess.run(command, cwd=str(root), check=True)


def check_environment(python, root, pins):
    code = '''import json,sys
from importlib.metadata import version
expected=json.loads(sys.argv[1])
mismatches=[f"{name}: esperado {wanted}, encontrado {version(name)}" for name,wanted in expected.items() if version(name)!=wanted]
if sys.version_info[:2]!=(3,10): mismatches.append("Python deve ser 3.10")
if mismatches: raise SystemExit("\\n".join(mismatches))
import PySide6.QtWebEngineWidgets, PIL, rembg, gradio_client, requests, yaml
from services.settings import get_settings
get_settings()
print("Versões e importações verificadas; nenhum modelo carregado.")
'''
    run([str(python), "-B", "-c", code, json.dumps(pins)], root)
    run([str(python), "-B", "-m", "pip", "check"], root)


def prepare(root, target, check=False, wheelhouse=None, resume=False):
    validate_platform()
    root, target = Path(root).resolve(), Path(target).resolve()
    pins = locked_versions(root / LOCK_NAME)
    python = target / "Scripts/python.exe"
    marker = target / ".assetfactory-managed"
    lock_hash = hashlib.sha256((root / LOCK_NAME).read_bytes()).hexdigest()
    if check:
        if not python.is_file():
            raise FileNotFoundError(f"Ambiente não encontrado: {target}")
        check_environment(python, root, pins)
        return
    if target.exists() and resume:
        if not marker.is_file() or marker.read_text().strip() != lock_hash:
            raise ValueError("Ambiente sem identificação do setup ou lock diferente; preservado.")
        command = [str(python), "-B", "-m", "pip", "install", "--disable-pip-version-check",
                   "--only-binary=:all:", "--require-hashes", "-r", str(root / LOCK_NAME)]
        run(command, root)
        check_environment(python, root, pins)
        return
    if target.exists():
        raise FileExistsError(f"O destino já existe: {target}. Ele foi preservado. Use --check ou escolha outro --venv.")
    for directory in (root, *(root / name for name in ("tools", "models", "input", "output", "export"))):
        if target == directory or directory != root and directory in target.parents:
            raise ValueError("O ambiente deve ficar fora das pastas de ferramentas, modelos e resultados")
    if target in root.parents:
        raise ValueError("O ambiente não pode ser uma pasta que contém o projeto")
    if wheelhouse is not None and not Path(wheelhouse).is_dir():
        raise FileNotFoundError("Diretório de wheels não encontrado")
    venv.EnvBuilder(with_pip=True).create(str(target))
    if python.is_file():
        marker.write_text(lock_hash, encoding="utf-8")
    command = [str(python), "-B", "-m", "pip", "install", "--disable-pip-version-check",
               "--only-binary=:all:", "--require-hashes", "-r", str(root / LOCK_NAME)]
    if wheelhouse is not None:
        command.extend(["--no-index", "--find-links", str(Path(wheelhouse).resolve())])
    run(command, root)
    check_environment(python, root, pins)
    print(f"Ambiente pronto: {target}")
    print("Ambiente da interface concluído. Para preparar também as ferramentas e modelos, execute .\\setup.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", default=".venv", help="Novo diretório do ambiente, relativo à raiz ou absoluto")
    parser.add_argument("--check", action="store_true", help="Conferir um ambiente existente sem instalar ou atualizar pacotes")
    parser.add_argument("--resume", action="store_true", help="Retomar somente um ambiente criado por este setup e com o mesmo lock")
    parser.add_argument("--wheelhouse", help="Instalar sem rede a partir de wheels previamente baixadas")
    args = parser.parse_args()
    target = Path(args.venv)
    if not target.is_absolute():
        target = ROOT / target
    try:
        prepare(ROOT, target, args.check, args.wheelhouse, args.resume)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Preparação interrompida: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
