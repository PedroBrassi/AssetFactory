# Validação do setup — 17 e 18/11/2026

## Exercitado de verdade

- Clone Git local temporário da árvore de trabalho, inicialmente sem `.venv` ou `tools`, em Windows x64 com Python 3.10 e runtime Microsoft C++ já disponíveis.
- `setup.cmd -Components app -AcceptLicenses -NoDesktop`: instalação real das dependências com o lock e hashes, conferência de versões, importações e `pip check`; saída 0. O U2NET já existente no cache do usuário foi verificado por SHA256.
- `setup -Components app -Check -NoDesktop`: saída 0, sem instalar dependências.
- Repetição do setup da aplicação: retomada do ambiente identificado, sem recriação, saída 0.
- Comando final `./setup -Plan` sob `ExecutionPolicy Restricted`: saída 0, sem downloads. A entrada é `setup.cmd`; o script PowerShell fica em `scripts/setup_windows.ps1` para evitar a preferência do PowerShell por um `.ps1` homônimo na raiz.
- Sintaxe PowerShell e `bash -n` no instalador Linux.
- Checkout Git com `core.autocrlf=true`: o `.sh` permaneceu com finais de linha LF por causa de `.gitattributes`.

## Exercitado com simulação

A suíte cobre downloads interrompidos e retomados, SHA256 incorreto, ZIP com caminhos inseguros, patch idempotente com LF/CRLF, fontes locais divergentes preservadas, gates impedindo a instalação, estado parcial, ocultação de tokens nos erros, configuração do MIA e Blender, pastas de dados preservadas e recusa de GPU fora do perfil.

## Ainda não comprova

Não foi feita uma instalação nova de todos os componentes GPU com os aproximadamente 54 GiB de pesos. Bootstrap Python em Windows sem Python, instalação de MSVC/CUDA/WSL em Windows recém-instalado e inferência dos servidores recém-instalados não foram exercitados integralmente nesta validação. A presença de versões, importações e hashes corretos não substitui testes de geração com GPU.

Os modelos FLUX e os dados Mixamo exigem autorização da conta no Hugging Face. O setup apresenta pendência quando esse acesso, um reinício ou outro requisito externo falta; não registra instalação completa nesses casos. A instalação completa deve ser validada em uma máquina de teste com esses acessos liberados antes de ser anunciada como comprovada do zero.
