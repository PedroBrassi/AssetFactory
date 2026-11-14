import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.settings import get_settings
from pathlib import Path
import shutil

root = Path(__file__).resolve().parent.parent

app = get_settings().hunyuan_app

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
