"""Windowless desktop entry point with logs and clear startup errors."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
from pathlib import Path
import runpy
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]


def show_message(text, error=False):
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, "AssetFactory", 0x10 if error else 0x40)


class DesktopInstance:
    def __init__(self, root):
        self.root = root
        self.handle = None
        self.kernel = None

    def acquire(self):
        if sys.platform != "win32":
            return True
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        name = hashlib.sha256(str(self.root).casefold().encode("utf-8")).hexdigest()[:24]
        ctypes.set_last_error(0)
        self.handle = self.kernel.CreateMutexW(None, False, "Local\\AssetFactory_" + name)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "Não foi possível verificar a instância do aplicativo")
        if ctypes.get_last_error() == 183:
            self.close()
            return False
        return True

    def close(self):
        if self.handle is not None:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def start(check=False, root=ROOT):
    root = Path(root).resolve()
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / ("desktop_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".log")
    original_stdout, original_stderr = sys.stdout, sys.stderr
    instance = DesktopInstance(root)
    try:
        with log_path.open("w", encoding="utf-8", buffering=1) as log:
            sys.stdout = sys.stderr = log
            try:
                from services.settings import get_settings
                settings = get_settings()
                if settings.root != root:
                    raise RuntimeError("O lançador está apontando para outra pasta de projeto.")
                if check:
                    from ui.main_window import MainWindow
                    print("AssetFactory: configuração e importação da interface verificadas.")
                    return 0
                if not instance.acquire():
                    show_message("O AssetFactory já está aberto por este lançador. Procure a janela na barra de tarefas.")
                    return 0
                if sys.platform == "win32":
                    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AssetFactory.Desktop")
                print("AssetFactory: abrindo interface.")
                runpy.run_module("ui.main_window", run_name="__main__")
                return 0
            except SystemExit as result:
                return result.code if isinstance(result.code, int) else 0 if result.code is None else 1
            except Exception:
                traceback.print_exc()
                log.flush()
                if not check:
                    show_message(f"Não foi possível abrir o AssetFactory.\n\nDetalhes em:\n{log_path}", error=True)
                return 1
            finally:
                instance.close()
    finally:
        sys.stdout, sys.stderr = original_stdout, original_stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Conferir configuração e importações sem abrir a janela")
    args = parser.parse_args()
    try:
        return start(check=args.check)
    except OSError:
        if not args.check:
            show_message("Não foi possível gravar o registro de inicialização na pasta logs do projeto.", error=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
