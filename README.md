# Ascensão Asset Factory

## Instalar a partir de um clone

```powershell
git clone git@github.com:PedroBrassi/AssetFactory.git
cd AssetFactory
.\setup
```

O setup completo prepara a interface e seus agentes, Blender, ComfyUI/SDXL/FLUX, Hunyuan3D e MIA no WSL. Reserve **150 GiB livres**; há cerca de 54 GiB de pesos, além dos ambientes e programas. É necessário Windows x64 com NVIDIA; este perfil cobre RTX 20/30/40 e arquiteturas Turing até Hopper. A instalação pode solicitar UAC/reinício e acesso aos modelos FLUX/Mixamo no Hugging Face. Esses aceites não podem ser feitos automaticamente em seu nome.

Use `.\setup -Plan` para ver o plano sem instalar, `.\setup -Check` para verificar e `.\start` para abrir a interface. [Guia completo, retomada e limites de reprodução](docs/setup.md).

Aplicação local para produzir assets 3D para Godot 4 a partir de imagens, com revisão humana entre as etapas. A interface principal usa PySide6; ComfyUI, Hunyuan3D e Blender executam o processamento externo.

O fluxo principal vai da geração da imagem à exportação de um GLB estático validado no Blender. A página experimental **Animação · MIA / Rigify** permite gerar rig e pesos automaticamente com o MIA local ou ajustar pontos manualmente com Rigify. Os resultados são versionados separadamente. Veja [rig automático com MIA](docs/animation-mia.md). A importação final no Godot precisa ser conferida manualmente.

## Fluxo de trabalho na interface

```text
Gerar imagem (SDXL / ComfyUI)
  → aprovar referência
  → gerar e aprovar perspectivas (FLUX.3 / ComfyUI)
  → preparar e aprovar imagens (rembg / Pillow)
  → reconstruir (Hunyuan3D-2mv)
  → otimizar e aprovar visualmente (Blender)
  → validar e exportar pacote GLB para Godot 4
```

1. **Gerar imagem:** informe um nome de ativo e um prompt. O `ImageAgent` gera `output/<ativo>/images/base.png`. Confira o resultado e aprove a referência; a aprovação fica em `preview_approval.json`, e uma cópia é organizada em `export/<ativo>/referencia/`.
2. **Perspectivas:** inicie ou retome a sessão do ativo. A referência aprovada passa a ser `front.png`; as vistas traseira e laterais são geradas individualmente como candidatas. Revise cada candidata antes de aprovar. A sessão fica em `turnaround_session.json`. Na UI, frente, traseira e esquerda permitem avançar; direita é opcional.
3. **Preparação e revisão:** prepare as vistas aprovadas. A UI remove o fundo com U²-Net em CPU, preserva cores e aplica uma escala comum com limite de largura e linha dos pés. O canvas padrão é 1536 × 1536. Cada execução cria uma pasta independente `image_prepared/prep_<timestamp>_<id>/`, com PNGs transparentes, prévias antes/depois, `comparison.jpg`, prancha `all_prepared.jpg` e `report.json`. Confira cada vista e reconheça os avisos; erros de silhueta vazia ou fundo opaco impedem aprovação. A aprovação verifica SHA-256 das imagens em segundo plano, registra `approval.json` e preenche a reconstrução. A geração 3D continua manual. Se já existir reconstrução, otimização ou exportação, a aprovação cria um ativo `<nome>_prep_02` (ou próximo número livre); os resultados e o estado do ativo anterior são preservados.
4. **Reconstrução 3D:** encerre o ComfyUI antes de iniciar o Hunyuan pelo controle da UI. Confira a imagem principal e as perspectivas, escolha a qualidade e inicie. O `MeshAgent` chama `/generation_all` via `gradio_client`, salvando os GLBs retornados (`raw.glb` e/ou `textured.glb`) e `report.json` em `output/<ativo>/`. O modelo resultante é encaminhado para otimização.
5. **Otimização:** compare o original e o resultado no visualizador GLB. Os perfis conservador, equilibrado e agressivo usam razões de decimação de 0,90, 0,70 e 0,50; a redução real depende da malha. Objetos com menos de 500 triângulos são preservados. O processo cria outro GLB e um relatório em `output/<ativo>/blender/`, mantendo a origem. Aprovar visualmente muda o relatório de `PENDING_VISUAL_APPROVAL` para `APPROVED`.
6. **Exportação Godot 4:** depois da aprovação, use a exportação na página de otimização. O Blender valida o modelo; `FAIL` bloqueia a exportação e `WARNING` permite exportar com avisos. O worker copia o GLB e verifica SHA-256. Cada pacote ganha uma pasta `v001`, `v002`, etc., sem sobrescrever versões anteriores:

   ```text
   output/<ativo>/exports/godot/<ativo>/v001/
   ├── model.glb
   ├── manifest.json
   ├── validation.json
   └── optimization_report.json
   ```

   A exportação prepara arquivos; não abre o Godot nem cria um projeto ou cena. Importe `model.glb` no seu projeto Godot 4 e confira materiais, escala e orientação.

Use nomes com letras ASCII, números, hífen e sublinhado, sem espaços ou acentos. Referências aprovadas e sessões existentes têm proteções contra sobrescrita na UI. Uma nova reconstrução usa os mesmos nomes de saída do ativo e a UI solicita confirmação quando já existem resultados; use outro nome para preservar uma reconstrução anterior.

## Entrada por prancha de referência

Abra **Importar referência** na barra lateral (**Ctrl+9**) ou pelo botão **Importar prancha** na visão geral. Essa entrada aproveita imagens existentes e não exige gerar uma referência com SDXL.

1. Escolha um JPEG, PNG ou WebP e informe um nome novo de ativo. A leitura e a sugestão de recortes ocorrem em segundo plano, sem iniciar servidores.
2. Confira as regiões numeradas sobre a prancha. Clique em uma região ou selecione a linha na tabela. Ajuste suas bordas pelos campos em pixels ou ative **Redesenhar recorte selecionado** e arraste sobre a imagem. É possível adicionar e remover regiões.
3. Atribua **Frente**, **Costas**, **Lateral esquerda/direita**, **Acessório / arma** ou **Ignorar**. As propostas são geométricas, baseadas nos espaços e no fundo; não há identificação semântica de poses nesta primeira etapa. Em uma fileira com quatro regiões, a ordem frente/lateral esquerda/costas/acessório é apenas uma sugestão que precisa de confirmação. Pranchas com ataques, efeitos ou múltiplas linhas exigem classificação manual.
4. Use **Salvar para revisar depois**. O programa cria `output/<ativo>/reference_import/`, com uma cópia idêntica à original, SHA-256, propostas PNG e `import.json`. Um ativo existente não é sobrescrito. Para retomar, selecione o ativo no topo e abra Importar referência. Alterações de rascunho podem ser salvas novamente.
5. Após revisar, clique em **Aprovar recortes e continuar**. É necessário confirmar frente, costas e pelo menos uma lateral, sem duplicar as funções das vistas. Os recortes aprovados ficam em `reference_import/approved/`; apenas as vistas do personagem entram na página Preparar imagens. Armas/acessórios permanecem separados no manifesto e ainda não iniciam uma reconstrução própria.

A imagem de origem não é modificada. A importação não remove fundo, textos ou efeitos automaticamente: mantenha esses elementos fora dos recortes do personagem. A remoção de fundo continua na preparação existente. Aprovar os recortes abre a preparação e inicia o processamento em segundo plano. A reconstrução aguarda a revisão e a aprovação das imagens, além do comando manual de gerar 3D. Selecionar um ativo ou reabrir o aplicativo não dispara preparação. Uma importação aprovada fica protegida contra edição; use outro ativo para uma alternativa.


A seção `preparation` de `config/application.json` centraliza essa etapa: `auto_after_import` desativa/ativa o início após aprovar recortes; `canvas_width`/`canvas_height`, `height_ratio`, `baseline_ratio`, `width_ratio` e `accessory_ratio` controlam o enquadramento. `preserve_uniform_details` protege detalhes contrastantes em fundo uniforme; `apply_enhancement` é desativado por padrão para preservar a imagem. Não há mudança de pose ou correção de anatomia. A altura comum conserva as proporções originais: diferenças entre vistas são sinalizadas para revisão, não corrigidas por deformação.

O modelo **U2-Net** deve existir localmente em `~/.u2net/u2net.onnx` (ou na pasta indicada por `U2NET_HOME`, respeitando também `XDG_DATA_HOME`). Ele não é versionado e a preparação não baixa modelos nem inicia ComfyUI/Hunyuan. Se faltar, a interface informa o caminho esperado e permite tentar novamente após a instalação. Imagens que já possuem transparência utilizam a própria máscara sem carregar U2-Net.

O seletor de versões permite comparar preparações anteriores. Avisos incluem contato com bordas do recorte, ampliação excessiva, partes separadas e possível perda de detalhes. Essas verificações são geométricas e heurísticas: não reconhecem semanticamente cabelo, armas ou efeitos. Em fundo uniforme, a proteção de detalhes também pode preservar textos ou ruídos contrastantes; revise os recortes e a transparência. Original, recortes aprovados, modelos e exportações não são alterados pela preparação. Uma falha mantém a versão anterior disponível. `tests/test_image_preparation.py` cobre preparação, aprovação, preservação e execução assíncrona sem carregar modelos.

Esta é a primeira entrega do fluxo de entrada por imagem. A interpretação visual por IA, a separação semântica de itens e a execução completa sem intervenção ainda serão etapas posteriores. `tests/test_reference_import.py` verifica preservação da original, recortes, rascunhos, aprovação, acessórios separados, integração e responsividade.

## Arquitetura real

| Camada | Responsabilidade |
| --- | --- |
| `ui/main_window.py` | Inicializa a aplicação, mantém o ativo selecionado e conecta os eventos das páginas. |
| `ui/pages/` | Telas de geração, perspectivas, normalização, reconstrução, otimização, visão geral e diagnóstico de dependências. |
| `ui/workers/` | Executa geração, preparação, reconstrução, otimização e exportação fora da thread da interface. |
| `ui/widgets/comfy_control.py`, `hunyuan_control.py`, `server_lifecycle.py` | Início, monitoramento e encerramento dos servidores locais. |
| `ui/widgets/glb_viewer.py`, `ui/widgets/web/` | Visualização com Qt WebEngine, Three.js e servidor HTTP local. |
| `agents/image_agent.py` | Cliente HTTP do ComfyUI; constrói o workflow SDXL da prévia e contém uma rota adicional de multiview com IP-Adapter. |
| `services/flux_turnaround.py`, `turnaround_session.py` | Workflow FLUX.3, candidatas, aprovação e retomada das perspectivas. |
| `services/image_preparation.py`, `preparation_review.py` | Preparação versionada, verificações e aprovação usadas pela UI; `image_normalizer.py` atende também o fluxo de terminal. |
| `agents/mesh_agent.py` | Valida entradas, chama a API Gradio do Hunyuan e salva GLBs e relatório. |
| `services/pipeline_manager.py` | Persiste o estado em `output/<ativo>/pipeline_state.json`; não executa IA nem Blender. |
| `services/dependency_diagnostics.py`, `ui/workers/diagnostics_worker.py` | Verificações de dependências somente de leitura, executadas em segundo plano pela página Diagnóstico. |
| `scripts/blender_optimize_mesh.py`, `blender_validate_asset.py` | Decimação e validação executadas no Python do Blender. Os workers localizam e chamam o executável. |
| `services/asset_export.py` | Organiza cópias de imagens em `export/`; o pacote Godot versionado é produzido separadamente por `GodotExportWorker`. |

O estado persistente contém as etapas `image`, `perspectives`, `preparation`, `reconstruction`, `optimization` e `export`, com caminhos e estados como `pending`, `running`, `awaiting_approval`, `completed`, `rejected` e `failed`. A UI permite selecionar ativos registrados e recuperar resultados existentes; mantenha também os arquivos apontados pelos relatórios.

## Requisitos e dependências

O ambiente local inspecionado é Windows com Python **3.10.11** em `.venv/`. O código usa sintaxe de Python 3.10. Os controles de processos, os caminhos dos inicializadores e parte dos testes são específicos de Windows; outros sistemas ainda exigem adaptação.

O setup completo usa `scripts/setup_environment.py` para reproduzir o ambiente da interface com versões e hashes SHA-256 em `requirements-windows-py310.lock`, e depois prepara as ferramentas externas conforme `config/setup-manifest.json`. O lock da interface foi instalado e testado em um ambiente novo de Windows x64 / CPython 3.10. A tabela abaixo resume as dependências diretas e as ferramentas externas.

| Componente | Uso |
| --- | --- |
| PySide6 com Qt WebEngine | Interface, workers e visualização de GLB. |
| Pillow | Leitura, preparação, análise e pranchas de imagens. |
| rembg e ONNX Runtime com `CPUExecutionProvider` | Remoção de fundo U²-Net na preparação. Os pesos precisam estar disponíveis; a primeira utilização pode exigir download. |
| `gradio_client` | Comunicação com a API do Hunyuan. |
| `requests` | Importado pelo fluxo de terminal. |
| ComfyUI e seus modelos/nós | Prévia SDXL e perspectivas FLUX.3, em ambiente Python próprio. |
| Hunyuan3D2_WinPortable e seus modelos | Reconstrução e texturização, com Python standalone próprio. |
| Blender | Otimização, validação e scripts de auditoria; `bpy`, `bmesh` e `mathutils` são executados dentro dele. |
| Godot 4 | Destino da importação manual do GLB. O exportador não exige executável do Godot. |

Os ambientes externos de IA precisam de suas próprias dependências, incluindo PyTorch/CUDA e extensões compatíveis com a instalação escolhida. O projeto não define um mínimo verificado de VRAM/RAM. Seus inicializadores usam `--lowvram` no ComfyUI e `--profile 5` no Hunyuan multiview.

## Instalação reproduzível da aplicação

Use **Windows x64 e Python 3.10** (a referência inspecionada usa 3.10.11). Na raiz de um clone novo, com o Python 3.10 já instalado:

```powershell
py -3.10 -B -m scripts.setup_environment
```

O comando cria `.venv`, instala somente wheels com versões e hashes fixos e verifica as importações, a configuração e `pip check`. Ele **recusa um destino existente**, preservando ambientes já preparados. Não instala ComfyUI, Hunyuan3D, Blender, CUDA, nós externos ou pesos.

Para conferir a instalação atual sem atualizar ou reinstalar pacotes:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.setup_environment --check
```

Para preparar outro ambiente, use `--venv C:/ambientes/assetfactory`. Nesse caso, configure `ASSETFACTORY_APP_PYTHON` no `.env` para o `Scripts/python.exe` correspondente, de modo que os controles da UI usem o mesmo ambiente.

`requirements.in` identifica as dependências diretas; `requirements-windows-py310.lock` fixa também as transitivas e as ferramentas pip/setuptools. `requirements.txt` aponta para esse lock. Mudanças de versão exigem revisar o lock e os hashes, instalar em outro ambiente vazio e executar a suíte; o instalador não faz upgrades automáticos. Esse lock não promete compatibilidade com outro sistema ou outra versão minor do Python.

Para instalação sem rede, baixe as wheels antes, em uma máquina Windows x64 com Python 3.10:

```powershell
py -3.10 -m pip download --only-binary=:all: --require-hashes -r requirements-windows-py310.lock --dest tools/wheelhouse
py -3.10 -B -m scripts.setup_environment --wheelhouse tools/wheelhouse
```

## Configuração centralizada

`config/application.json` define os caminhos das ferramentas, hosts/portas, modelos SDXL/FLUX, parâmetros de geração, workflows, Blender e monitoramento de GPU. Clientes, inicializadores, diagnóstico, visão geral e controles leem a mesma configuração por `services/settings.py`. As configurações são validadas; portas inválidas, campos desconhecidos e tipos incorretos geram erro. Caminhos relativos são resolvidos pela raiz do projeto, independentemente do diretório atual.

Para ajustes pessoais, copie `.env.example` para `.env` **somente se ainda não houver um `.env`**, e edite as linhas necessárias. Esse arquivo já é ignorado pelo Git. Exemplos:

```dotenv
ASSETFACTORY_COMFY_ROOT=D:/IA/ComfyUI
ASSETFACTORY_COMFY_PORT=8188
ASSETFACTORY_HUNYUAN_ROOT=D:/IA/Hunyuan3D2_WinPortable
ASSETFACTORY_BLENDER=C:/Program Files/Blender Foundation/Blender 5.2/blender.exe
```

Precedência: variáveis do processo > `.env` > JSON selecionado > padrões. `ASSETFACTORY_CONFIG` permite selecionar um JSON alternativo, completo ou parcial, sem versionar caminhos locais; os campos omitidos usam os padrões. `.env` aceita pares simples `CHAVE=valor` e aspas ao redor do valor, sem executar comandos ou expandir expressões de shell. Apenas as chaves documentadas em `.env.example` são usadas. Reinicie a aplicação após alterar a configuração.

```powershell
py -3.10 -B -m services.settings
```

Esse comando valida a configuração sem exigir os pacotes da interface, carregar modelos ou iniciar servidores. `config/image_generation.json` foi preservado como compatibilidade: só é consultado se `config/application.json` estiver ausente, importando URL e prompt negativo que já tinham efeito. Seus antigos padrões de amostragem ignorados não passam a alterar o pipeline silenciosamente.

Os padrões centrais mantêm a geração usada pela UI: 768 × 1024, 25 passos, CFG 6 e seed `-1` para sorteio. Um seed não negativo fixa a geração. Argumentos explícitos nos utilitários ainda podem substituir o seed ou a URL de um cliente. As pastas `input/`, `output/` e `export/` continuam na raiz; não houve migração de ativos ou resultados.

## Instalação externa e configuração local

O clone contém o código da aplicação, não os modelos nem as ferramentas. Prepare as instalações externas antes de executar as etapas de IA. Os caminhos esperados pelos inicializadores são relativos à raiz do projeto:

```text
.venv/Scripts/python.exe
tools/
├── ComfyUI/
│   ├── .venv/Scripts/python.exe
│   └── ComfyUI/
│       ├── main.py
│       ├── input/
│       ├── models/
│       └── custom_nodes/
└── Hunyuan3D/Hunyuan3D2_WinPortable/
    ├── python_standalone/python.exe
    ├── Hunyuan3D-2/gradio_app.py
    ├── Hunyuan3D-2/hy3dgen/texgen/custom_rasterizer/
    └── HuggingFaceHub/
```

### ComfyUI

- `scripts/iniciar_comfyui.py` usa os caminhos e host/porta de `comfyui` na configuração central. O padrão é `127.0.0.1:8188`, sem abrir o navegador e com `--lowvram`.
- As seções `image` e `models` de `config/application.json` controlam os parâmetros e o checkpoint usados por `ImageAgent`; os ajustes agora são efetivamente aplicados na geração.
- A prévia constrói seu workflow em `ImageAgent.generate()`: checkpoint `juggernautXL_v8Rundiffusion.safetensors`, resolução 768 × 1024, 25 passos, CFG 6, sampler `dpmpp_2m`, scheduler `karras`. Esses são os padrões centrais e podem ser alterados na configuração. O checkpoint deve estar disponível no ComfyUI, normalmente em `models/checkpoints/`. `workflows/preview_api.json` existe, mas não é carregado por esse método.
- As perspectivas da UI usam `workflows/turnaround_edit_api.json`. Esse arquivo referencia `flux3-image-klein-int8-convrot.safetensors`, `qwen3vl_4b_int8_convrot.safetensors`, `flux2-vae.safetensors` e `qwen3.5_9b_flux3_prompt_upsampler_int8_convrot.safetensors` (ramo de upsampler desativado no JSON atual). Disponibilize os pesos nos diretórios reconhecidos pelos respectivos loaders do ComfyUI: difusão, text encoder e VAE.
- O workflow exige os tipos de nós presentes no JSON, incluindo `ReferenceMultiLatent`, `Flux3LayoutPrompt`, `ResolutionSelector` e `TextGenerate`. A compatibilidade depende da instalação externa; o instalador da aplicação não instala esses nós; use o inventário de referência e confira a compatibilidade da ferramenta. Confira se o ComfyUI consegue carregar o workflow antes de gerar vistas.
- `ImageAgent.generate_multiview()` é uma rota adicional com IP-Adapter SDXL, distinta das perspectivas FLUX.3 da UI. Ela referencia `ip-adapter-plus_sdxl_vit-h.safetensors` e `CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors`; esses modelos e os nós correspondentes devem estar disponíveis na instalação externa.

Hosts e portas são compartilhados entre clientes, inicializadores e controles. A referência continua sendo copiada para `comfyui.app_dir/input/`; um servidor remoto exige que essa pasta seja acessível à aplicação. Configurar um host remoto não instala nem inicia uma ferramenta naquela máquina. Os modelos do workflow FLUX são substituídos em memória pelos nomes de `models`, sem modificar o JSON original.

### Hunyuan3D-2mv

`scripts/iniciar_hunyuan_mv.py` chama o `gradio_app.py` da distribuição portátil com `--profile 5 --mv --host 127.0.0.1 --port 8080`. Ele define `HF_HUB_CACHE` e `HY3DGEN_MODELS` para a pasta local `HuggingFaceHub`, configura o cache de bytecode e adiciona o rasterizador ao `PYTHONPATH`.

O cliente espera a API `/generation_all` com os argumentos multiview e uma resposta de cinco elementos. Não basta ter qualquer servidor Gradio na porta 8080: a distribuição precisa ser compatível com esse contrato. O controle da UI consulta `/gradio_api/info` e impede iniciar o Hunyuan enquanto detecta ComfyUI ativo.

Os pesos do Hunyuan e as extensões de texturização/rasterização pertencem à instalação externa.

### Blender e arquivos locais

Os workers de otimização e exportação procuram a instalação mais recente em `C:\Program Files\Blender Foundation\Blender *\blender.exe`, com alternativa pelo comando `blender` no `PATH`. O diagnóstico de terminal e a visão geral usam agora o mesmo localizador. `blender.executable` (ou `ASSETFACTORY_BLENDER`) tem prioridade; um caminho explícito inválido gera erro em vez de selecionar outra instalação silenciosamente.

Os caminhos alternativos de ComfyUI e Hunyuan são derivados dos respectivos `root`, com opções específicas para Python, aplicação, cache e rasterizador. O script auxiliar de compilação do rasterizador mantém seus presets manuais de compilador/CUDA e não é executado pelo instalador.

O `.gitignore` já exclui `.venv/`, `models/`, `tools/`, `input/`, `output/`, `export/`, `logs/`, arquivos `.env`, caches e relatórios locais de inspeção. Mantenha ferramentas, pesos e resultados nessas áreas locais. Versione código, workflows e configuração sem segredos; não adicione modelos ou saídas à força ao Git.

### Referência das ferramentas externas

`config/external-tools.reference.json` registra versões dos pacotes nos dois ambientes externos e SHA-256 de arquivos importantes, incluindo `gradio_app.py`. A referência local usa Python 3.10.11 no ComfyUI e Python 3.12.11 no Hunyuan. Esses ambientes permanecem separados do Python da aplicação.

Para comparar uma instalação ou gerar um inventário atualizado, sem carregar modelos:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.external_inventory
```

Esse inventário não inclui pesos nem distribuições portáteis e não constitui um instalador dessas ferramentas. Uma cópia upstream pode diferir dos arquivos locais registrados; reproduzir toda a geração exige também a distribuição correspondente, os nós, os pesos e extensões compatíveis. Nenhum arquivo externo foi corrigido ou reinstalado por esta preparação.

## Como iniciar

### Acesso pela Área de Trabalho

`AssetFactory.exe` é um lançador leve do aplicativo local. Ele abre a interface sem janela de terminal, usa o Python configurado e registra a sessão em `logs/desktop_<data>.log`. Ao abrir novamente pelo mesmo lançador, ele informa que a instância já está em execução. Modelos e ferramentas externas continuam nas instalações existentes.

Para criar ou recriar o executável na Área de Trabalho, execute na raiz do projeto:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/create_desktop_app.ps1
```

O script usa o compilador .NET Framework disponível no Windows, gera o ícone e o executável em `tools/desktop/` e copia `AssetFactory.exe` para a Área de Trabalho. Ele não substitui outro executável de mesmo nome que não seja esse lançador. Não exige PyInstaller nem altera as dependências Python. O código-fonte do lançador é versionável; os binários gerados ficam em `tools/`, já ignorado pelo Git.

O lançador depende da pasta do projeto e do ambiente configurado. Se mover o projeto ou trocar o Python, recrie o executável. Para conferir a ligação com a instalação sem abrir a interface, use `AssetFactory.exe --check`; o resultado detalhado fica no log da sessão.

### Acesso pelo terminal

No PowerShell, a partir do projeto local com os ambientes já preparados:

```powershell
Set-Location C:\Users\pedro\Desktop\development\AssetFactory
.\.venv\Scripts\python.exe -m ui.main_window
```

Isso abre a UI sem precisar ativar o ambiente virtual. Os controles usam `application.python` (padrão `.venv/Scripts/python.exe`) para chamar os inicializadores; estes usam os Pythons próprios das ferramentas, conforme a configuração central.

Para iniciar cada serviço manualmente, em um terminal separado:

```powershell
# Etapas de imagem e perspectivas
.\.venv\Scripts\python.exe -m scripts.iniciar_comfyui

# Depois de encerrar o ComfyUI, etapa de reconstrução
.\.venv\Scripts\python.exe -m scripts.iniciar_hunyuan_mv
```

O menu de terminal continua disponível:

```powershell
.\.venv\Scripts\python.exe main.py
```

Esse menu oferece geração/aprovação de imagem, sessões de perspectivas, reconstrução a partir de uma imagem e diagnóstico de dependências. A reconstrução chama `MeshAgent` e depende da API do servidor Hunyuan. Para revisar múltiplas vistas, otimizar e exportar com Blender ou gerar animações, use a interface gráfica.

## Testes e diagnóstico

A suíte automatizada existente usa `unittest`, Qt em modo offscreen e processos locais de teste, sem carregar modelos de IA. Execute no Windows, na raiz do projeto:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_*.py" -v
```

`tests/test_ui_lifecycle.py` cobre temporizador da reconstrução, bloqueios durante processamento, reinício/encerramento de processos pertencentes à UI, preservação de servidores externos e fechamento da janela. Ela não valida qualidade de imagem, reconstrução, Blender ou importação no Godot.

Para conferir o ambiente sem gerar arquivos, use **Diagnóstico** na interface ou **Diagnosticar ambiente** no menu `main.py`. Os testes Blender do Rigify estão em `tests/blender/` e devem usar modelos de teste próprios.

### Página Diagnóstico

Abra **Diagnóstico** na barra lateral. A primeira verificação começa automaticamente ao abrir a página; **Verificar novamente** atualiza os resultados. As verificações rodam em uma thread separada, com resultados progressivos e opção de cancelamento. Ao fechar a janela durante uma verificação, ela solicita o cancelamento; aguarde a conclusão e feche novamente.

A página confere Python, pacotes da aplicação (incluindo PySide6/WebEngine), arquivos das instalações ComfyUI/Hunyuan, executável do Blender, checkpoint local Hunyuan multiview, modelos SDXL/FLUX referenciados e estrutura dos workflows API. Também lê `extra_model_paths.yaml` do ComfyUI quando PyYAML está disponível no ambiente da aplicação, respeitando caminhos adicionais e `base_path`. Quando os servidores já estão ativos, consulta as APIs por HTTP GET para validar o catálogo de nós/modelos do ComfyUI e o contrato multiview `/generation_all` do Hunyuan. Cada requisição usa timeout de 1,5 segundo e resposta limitada a 4 MiB. Servidores parados geram **Aviso**; arquivos obrigatórios ausentes, workflows inválidos e contratos incompatíveis geram **Erro**.

Nenhum servidor ou executável externo é iniciado, nenhum modelo é carregado e nenhum download ou alteração de arquivos é realizado. Caminhos não presentes na configuração local só são confirmados pelo catálogo da API ativa. A presença dos pesos não comprova integridade, compatibilidade CUDA ou funcionamento da texturização. O diagnóstico não substitui um teste real de geração.

`tests/test_dependency_diagnostics.py` cobre arquivos ausentes/vazios, serviços indisponíveis ou incompatíveis, modelos, workflows, operação somente de leitura, cancelamento e responsividade da interface. Usa arquivos temporários e respostas HTTP simuladas; a suíte não inicia os servidores de IA.

### Monitoramento de GPU e VRAM

Abra **GPU e VRAM** na barra lateral (ou **Ctrl+8**). O resumo no rodapé permanece visível nas outras telas e também abre o monitor. A leitura atualiza automaticamente a cada 5 segundos por padrão (`gpu.poll_interval_ms`), em segundo plano, sem consultas sobrepostas; **Atualizar agora** solicita outra leitura quando a anterior já terminou.

O painel mostra VRAM usada, total e livre, utilização da GPU e processos informados pelo driver, com seleção de placa quando há mais de uma GPU. Usa `nvidia-smi -q -x` do driver NVIDIA e, no Windows, uma consulta somente de leitura a `Win32_Process` para identificar ComfyUI e Hunyuan3D pelos caminhos dos processos. Não instala dependências, importa PyTorch, carrega modelos ou inicia/encerra servidores. Cada consulta externa tem timeout de 3 segundos. Se houver uma consulta em andamento ao fechar a janela, o aplicativo solicita seu cancelamento; aguarde a leitura terminar e feche novamente.

Alertas aparecem quando ComfyUI e Hunyuan3D são detectados simultaneamente, quando os processos de ambos são atribuídos à mesma GPU ou quando uma placa atinge 90% de VRAM usada ou fica com menos de 1 GiB livre. Esses limites são orientativos e não estimam a memória necessária para cada geração. Os botões de controle apenas navegam para as telas dos servidores; o usuário decide qual encerrar.

No Windows/WDDM, o driver pode omitir processos ou a memória usada por processo. O painel exibe **Não informado** em vez de zero, e distingue servidores locais sem atribuição de GPU. Uma lista vazia não comprova que a placa está ociosa. Falta de `nvidia-smi`, driver indisponível ou hardware não NVIDIA deixam as métricas indisponíveis, sem bloquear o pipeline. Uma leitura que falhou limpa os valores anteriores para evitar exibir memória livre desatualizada.

`services/gpu_telemetry.py` concentra leitura, identificação e alertas; `ui/workers/gpu_monitor.py` mantém uma única consulta em andamento; `ui/pages/gpu.py` apresenta os resultados. Os testes em `tests/test_gpu_monitor.py` usam respostas simuladas e verificam interpretação dos dados, conflitos, valores indisponíveis, atualização assíncrona, cancelamento e fechamento seguro da janela.

## Estrutura do projeto

```text
agents/       Clientes de geração e análise de imagem/malha
config/       Configuração central e referência dos ambientes externos
services/     Sessões, preparação, cópias de imagens e estado do pipeline
ui/           Janela principal, páginas, widgets, viewer web e workers
scripts/      Inicializadores, instalação, lançador desktop e backends Blender/MIA
tests/        Regressões da UI, GPU, configuração e preparação do ambiente
workflows/    Workflows ComfyUI em formato API
main.py       Menu de terminal
README.md     Documentação do projeto
requirements* Dependências diretas e lock Windows/Python 3.10 com hashes
.env.example  Exemplos de ajustes locais ignorados pelo Git

# Diretórios locais ignorados pelo Git
.venv/        Ambiente Python da aplicação
tools/        Instalações externas e seus ambientes/modelos
models/       Pesos locais adicionais
input/        Entradas locais, inclusive para o menu de terminal
output/       Ativos, imagens, GLBs, relatórios e pacotes Godot versionados
export/       Cópias organizadas de imagens pelo AssetExportService
logs/         Logs locais
```

## Limitações atuais

- O instalador reproduz o ambiente Python da aplicação em Windows x64 / Python 3.10. Instalações externas de IA, seus modelos, extensões compiladas e modificações locais ainda precisam ser fornecidos separadamente.
- As integrações dependem dos workflows, modelos, nós e contrato de API da instalação externa.
- A otimização integrada aplica decimação e confere contagens de UVs/materiais; reparos de topologia adicionais precisam de revisão no Blender.
- O otimizador recusa malhas com armature ou shape keys. Gere o rig depois da otimização, na página Animação. A validação funcional final no Godot continua manual.
- Aprovação visual continua necessária: uma validação técnica bem-sucedida não garante a qualidade artística ou a adequação do asset ao jogo.


## Animação gratuita com pontos salvos

Abra **Animação · MIA / Rigify** (**Ctrl+0**) para preparar um guia humanoide no Blender. Ajuste as pontas dos ossos, confirme os pontos e gere um rig e uma prévia em GLB. O fluxo usa Blender/Rigify local, sem AccuRIG ou serviço pago; os pontos e resultados são versionados por modelo. É experimental: a prévia não garante caminhada correta, contato dos pés ou colisão da roupa. Veja o [guia de uso, persistência e limites](docs/animation-rigify.md).

## Armazenamento local

O aplicativo mantém seus ativos e resultados em `output/`. Não há cópia automática para Google Drive ou pastas externas. Cópias já produzidas anteriormente permanecem preservadas. Os arquivos originais de referência também são mantidos pelo fluxo de importação.

## Projeto sem dados de exemplo

`input/`, `output/`, `export/` e `logs/` podem começar vazios. Importe uma referência ou gere uma imagem para criar um ativo. A limpeza removeu experimentos específicos de personagens, utilitários sem ligação com o fluxo atual e relatórios locais antigos. Modelos de IA, `.venv/`, ferramentas externas, configurações e testes dos fluxos atuais foram preservados. Os arquivos de produção são recriados conforme o uso.
