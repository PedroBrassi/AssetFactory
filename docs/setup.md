# Instalação completa a partir de um clone

Plataforma: **Windows x64, NVIDIA e internet**. Este perfil cobre Turing/Ampere/Ada/Hopper, incluindo RTX 20/30/40; RTX 50, GPUs anteriores e AMD exigem outro conjunto CUDA e são recusados antes dos downloads grandes. Recomenda-se GPU com 8 GB de VRAM, pelo menos 24 GB de RAM e **150 GiB livres**. O driver NVIDIA compatível precisa estar instalado no Windows. macOS e Linux nativo não são cobertos pelo lock da interface. WSL2 exige virtualização habilitada e pode exigir UAC/reinício; nenhuma ferramenta consegue habilitar uma opção de BIOS pelo instalador.

```powershell
git clone git@github.com:PedroBrassi/AssetFactory.git
cd AssetFactory
.\setup
```

`setup.cmd` chama o PowerShell incluído no Windows. O bootstrap encontra Python 3.10 ou instala a versão 3.10.11 a partir do python.org dentro de `tools/python310`. Ele verifica o SHA256 antes de executar o instalador. Depois prepara `.venv` com o lock existente (versões e hashes), e chama o instalador completo. A instalação de programas e modelos exige leitura dos termos apresentados. Para automação, `-AcceptLicenses` registra sua escolha na invocação, sem aceitar formulários de terceiros em seu nome.

O runtime Microsoft C++ também é instalado, se ausente, com URL e SHA256 fixados no manifesto. Ele pode solicitar UAC. Prefira um caminho curto para o clone, como `C:\AI\AssetFactory`, por causa dos caminhos longos das ferramentas CUDA/Hunyuan.

## O que é preparado

| Componente | Instalação |
| --- | --- |
| Interface e agentes | `.venv`, dependências do lock Windows/Python 3.10 e o modelo U2NET de remoção de fundo em `~/.u2net`. Os agentes Python fazem parte do próprio clone. |
| Blender | ZIP portátil 5.3.0 em `tools/Blender`, incluindo verificação de Rigify. |
| ComfyUI | Código e IP-Adapter em commits fixos, ambiente próprio e lock de versões; SDXL, FLUX.3, encoder, VAE, upsampler, IP-Adapter e CLIP Vision com revisões e SHA256 fixos. |
| Hunyuan3D | Pacote portátil v4-cu126, fonte 2mv em commit fixo, correção dos retornos da API, compilação das duas extensões de textura, pesos multiview e de pintura. Instala MSVC/CUDA via winget se necessário. |
| MIA v2 | Ubuntu-24.04/WSL2, Miniforge fixo, ambiente Python 3.11, fonte e submódulos, lock de versões, checkpoints, ShapeVAE, esqueletos Mixamo e animação de exemplo. |
| Acesso | Lançador na Área de Trabalho e `start.cmd` na raiz. |

Há aproximadamente **54 GiB de pesos** no manifesto atual, além de programas, ambientes, compiladores e caches temporários. Não é necessário baixar as milhares de animações Mixamo para fazer o primeiro teste. O setup não gera ativos e não inicia os servidores de IA.

## Acesso aos modelos

Dois repositórios são restritos. Antes do download, entre na mesma conta Hugging Face que será usada pelo token e revise/libere o acesso:

- [FLUX.3 Klein Comfy](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy).
- [Mixamo usado pelo MIA](https://huggingface.co/datasets/jasongzy/Mixamo), incluindo as condições sobre informações da conta.

O instalador solicita autenticação pelo cliente oficial quando está em um terminal interativo. Para execução não interativa, forneça `HF_TOKEN` como variável de ambiente. Nunca coloque o token no Git ou como argumento de linha de comando. Aceitar um repositório não libera automaticamente outro. Se houver solicitação pendente de aprovação, o setup encerra com pendência; ele não contorna essa restrição.

## Retomada e verificação

```powershell
.\setup -Plan
.\setup -Check
.\setup -AcceptLicenses
.\setup -Components app -AcceptLicenses -NoDesktop
.\setup -NoSystemInstall
```

`-Plan` apenas mostra o plano: não precisa de Python, não consulta a rede e não instala. `-Check` confere os componentes sem instalar ou baixar. `-Components` aceita `app,blender,comfyui,hunyuan,mia` ou `all` (padrão). Selecionar apenas `app` deixa pronta a interface e seus agentes, não os servidores de IA. `-NoSystemInstall` impede preparar WSL, MSVC, CUDA e pacotes de sistema Linux que estejam ausentes.

Repita o mesmo comando após liberar acesso, resolver uma falha de rede ou reiniciar o Windows. Downloads comuns usam `.part`, retomada HTTP e SHA256; os modelos usam o cache retomável do Hugging Face, um arquivo por vez. O ambiente da aplicação só pode ser retomado automaticamente quando tem o identificador criado pelo setup e o mesmo lock. Ambientes/fontes pré-existentes com versões diferentes são preservados e geram uma pendência em vez de serem sobrescritos.

O resultado fica em `tools/setup/status.json`. Qualquer pendência retorna código diferente de zero. Nenhum resultado parcial deve ser interpretado como instalação completa. Uma consulta bem-sucedida de importações/CUDA não garante memória suficiente ou qualidade artística em toda geração; isso precisa ser testado com o ativo real.

## MIA gerenciado e configuração local

O novo setup instala MIA em `/opt/assetfactory-mia` no Ubuntu, separado de ambientes pessoais existentes em `/home/...`. Os modelos Linux são verificados após a cópia e o cache ShapeVAE fica em `/opt/assetfactory-mia/hf`. Ele adiciona à `.env` apenas as opções MIA ainda ausentes: `ASSETFACTORY_MIA_PYTHON`, `ASSETFACTORY_MIA_APP` e `ASSETFACTORY_MIA_HF_HOME`. Configurações, tokens e valores existentes são preservados. A integração anterior com o ambiente pessoal `assetfactory-mia` continua válida quando esses valores não são definidos.

Após instalar:

```powershell
.\start
# Inicie explicitamente as ferramentas quando for usá-las:
.\.venv\Scripts\python.exe -B -m scripts.iniciar_comfyui
.\.venv\Scripts\python.exe -B -m scripts.iniciar_hunyuan_mv
.\.venv\Scripts\python.exe -B -m scripts.iniciar_mia
```

Use um serviço pesado por vez para reduzir conflitos de VRAM. O lançador desktop abre a interface; os controles de ComfyUI/Hunyuan continuam disponíveis no aplicativo. A página Animação verifica/conversa com o MIA já iniciado.

## Integridade e limites da reprodução

`config/setup-manifest.json` fixa fontes, commits, revisões, artefatos e SHA256. Os locks externos registram as versões dos ambientes ComfyUI e MIA utilizados localmente; eles usam os índices CUDA e wheels indicados pelos projetos. Diferentemente do lock da interface, esses dois locks não contêm hashes de cada wheel. O pacote Hunyuan tem hash do arquivo portátil e o patch só é aplicado sobre o arquivo upstream esperado. Atualizações exigem revisar manifesto, locks e validação — não se usa `git pull` ou `latest` durante a instalação.

O setup não redistribui os pesos nem unifica as licenças: ComfyUI, Blender, Hunyuan, BFL, Mixamo e demais dependências continuam sujeitos aos seus termos. Os links são apresentados antes de instalar. O código dos agentes do AssetFactory está no repositório; nenhum agente de serviço pago é instalado.

Os testes automatizados do instalador simulam rede, processos, interrupções, corrupção, fontes divergentes e gates. A validação completa em uma máquina limpa com todos os downloads e inferência GPU é distinta dos testes unitários e deve ser registrada separadamente; não é substituída por `-Plan` ou `-Check`.
