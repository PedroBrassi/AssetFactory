from pathlib import Path
import shutil

root = Path(__file__).resolve().parent.parent

app = (
    root / "tools" / "Hunyuan3D" /
    "Hunyuan3D2_WinPortable" / "Hunyuan3D-2" /
    "gradio_app.py"
)

backup = app.with_name("gradio_app.py.backup_meshagent")

if not app.is_file():
    raise FileNotFoundError(app)

source = app.read_text(encoding="utf-8")

start = source.index("def generation_all(")
end = source.index("def shape_generation(", start)

before = source[:start]
function = source[start:end]
after = source[end:]

old = (
    "gr.update(value=path),\n"
    "        gr.update(value=path_textured),"
)

new = (
    "path,\n"
    "        path_textured,"
)

if function.count(old) != 1:
    raise RuntimeError(
        "Padrao esperado nao encontrado exatamente uma vez. "
        "Nenhum arquivo foi alterado."
    )

if not backup.exists():
    shutil.copy2(app, backup)

function = function.replace(old, new, 1)

app.write_text(
    before + function + after,
    encoding="utf-8"
)

print("[OK] Backup:", backup)
print("[OK] Retorno de generation_all corrigido.")
print("[OK] Demais funcoes preservadas.")
