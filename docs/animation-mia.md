# Rig automático com MIA v2

Na página **Animação**, selecione o ativo e seu GLB estático. Use **Verificar MIA local**, escolha a pose de entrada e **Somente rig** ou **Corrida de teste**, e clique em **Gerar rig automático**. A opção **Sem dedos separados** desativa a geração dos dedos individuais. **Abrir resultado MIA no Blender** abre o `.blend`; **Abrir pasta do resultado** permite acessar GLB, FBX e logs.

O MIA deve estar instalado separadamente no Ubuntu/WSL, em Miniforge, e seu serviço deve estar iniciado. A aplicação não instala modelos, altera o ambiente CUDA ou inicia servidores automaticamente. Ela acessa o Gradio local usando o Python do ambiente WSL, mantendo o Python do AssetFactory independente. Para iniciar a instalação já testada, no Ubuntu:

```bash
source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda activate assetfactory-mia
cd "$HOME/Make-It-Animatable"
python app_v2.py
```

A seção `mia` de `config/application.json` define `distribution` (Ubuntu-24.04), `environment` (assetfactory-mia), `host`, `port` (7860) e `timeout_seconds` (1200). O ambiente deve estar em `$HOME/miniforge3/envs/<environment>`. Use unidades locais do Windows, acessíveis via `/mnt/<unidade>` no WSL. A corrida usa o arquivo padrão do campo **Animation File** do servidor; se ele não existir, selecione somente rig.

Cada execução cria `output/<ativo>/animation/mia_<data>_<id>/`, com `input.glb` (cópia da entrada e SHA256), `model.glb`, `model.fbx`, `review.blend`, `report.json`, `request.json`, `bridge_result.json`, `mia.log` e `blender.log`.

A consulta e a geração rodam em uma thread de trabalho. Durante a execução, a aplicação bloqueia troca de ativo e fechamento, como no Rigify. Falhas preservam as versões anteriores e ficam registradas na pasta da tentativa. Se ocorrer timeout, confira o terminal: o servidor pode ainda estar terminando o processamento.

Não há mudança automática no estado das etapas de imagem, reconstrução, otimização ou exportação Godot. O GLB original, pontos Rigify e exportações existentes não são substituídos. Nenhum modelo de IA é incluído no repositório. Feche ComfyUI/Hunyuan para liberar VRAM; a aplicação não encerra esses processos.

O resultado recebe **READY_FOR_VISUAL_REVIEW**, não aprovação para produção. O Blender verifica esqueleto, malha vinculada, cobertura e normalização dos pesos e, quando solicitada, animação que deforma os vértices. Saia, cabelo, acessórios, fragmentos e contato dos pés exigem revisão visual. O rig e os pesos salvos podem ser ajustados no Blender; não substituem os pontos manuais do Rigify.

Fontes: [MIA v2](https://github.com/jasongzy/Make-It-Animatable/tree/v2), [demonstração](https://huggingface.co/spaces/jasongzy/Make-It-Animatable-v2). O código MIA tem licença MIT; modelos Hunyuan, dados/animações Mixamo e dependências têm seus próprios termos.

Validação sem modelos: `python -B -m unittest discover -s tests -p "test_*.py" -v`. Os testes MIA simulam os serviços e usam pastas temporárias. O teste real com GPU é separado e usa uma cópia de um ativo.
