# Validação por etapas — Afrodite

Registro da conferência local em **14/11/2026**, com o código da preparação em `b9c700f`.
As leituras de GPU e disponibilidade dos servidores são temporárias; repetir antes de gerar.

## Etapa 1 — entradas preparadas

- Ativo de origem: `afrodite_referencia`; o pipeline existente permanece na etapa de exportação.
- Candidata: `output/afrodite_referencia/image_prepared/prep_20261114_111316_067312_708878/report.json`.
- SHA-256 do relatório: `11a325464aca8a028e282ba99d9096492432b6cb58d3274c8cf8fee49861a19e`.
- Frente, lateral esquerda e costas: SHA-256 das origens e dos PNGs preparados conferidos com o relatório.
- Canvas: 1536 × 1536; escala comum e linha dos pés alinhada.
- Comparação visual realizada. Não foram identificados cortes evidentes na prévia.
- Aviso remanescente: a silhueta lateral se aproxima da borda do recorte; requer revisão na aprovação.
- A candidata ainda não foi aprovada para uma nova reconstrução.

## Etapa 2 — ambiente e disponibilidade

Conferência somente de leitura, reutilizando `DependencyDiagnostics`, `GpuTelemetry`
e `build_launch("hunyuan_mv")` existentes no projeto.

| Verificação | Resultado observado |
| --- | --- |
| Python da aplicação | 3.10.11; dependências verificadas pelo diagnóstico presentes |
| Hunyuan3D-2mv | Python externo, aplicação e arquivo de entrada do rasterizador presentes; comando de inicialização válido |
| Pesos do Hunyuan | Checkpoint local encontrado; integridade completa e funcionamento da texturização ainda não verificados |
| Blender | Executável 5.3 encontrado |
| Workflows e modelos SDXL/FLUX | JSONs e arquivos locais encontrados; compatibilidade dos nós depende de ComfyUI em execução |
| GPU | NVIDIA GeForce RTX 3070 Laptop GPU, 8192 MiB totais |
| VRAM na leitura | 2542 MiB usados, 5477 MiB livres; utilização de GPU de 34% |
| Processos da GPU | Nenhum identificado como ComfyUI ou Hunyuan; memória por processo indisponível nesta leitura |
| APIs locais | Consultas expiraram; nenhuma porta TCP em escuta em 8080 ou 8188 na conferência posterior |
| Processos dos servidores | Nenhum processo Python correspondente aos servidores ou seus inicializadores foi encontrado |
| Configuração Hunyuan | Multiview, perfil 5, porta 8080 |

Há instalação local suficiente para tentar iniciar o Hunyuan. A disponibilidade da API,
o carregamento dos modelos e a memória suficiente durante a geração ainda não foram comprovados.
Nenhum servidor foi iniciado, nenhuma geração foi enviada e nenhum modelo ou resultado existente foi alterado nesta etapa.

## Etapa 3 — inicialização e contrato da API

- Hunyuan multiview iniciado com a configuração central existente: perfil 5 e porta 8080.
- ComfyUI sem porta em escuta e sem processo identificado na GPU antes da inicialização.
- Variáveis `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1` usadas nesta execução para resolver os modelos do cache local.
- Log confirmou a carga do checkpoint multiview `model.fp16.safetensors` e o registro dos componentes de geometria e textura pelo mmgp.
- `GET /gradio_api/info` retornou HTTP 200. O endpoint `/generation_all` apresentou os 13 parâmetros esperados pelo `MeshAgent` e cinco retornos.
- Na leitura após a carga, a GPU tinha 1511 MiB ocupados e 6508 MiB livres no total do sistema. Essa leitura em repouso não demonstra memória suficiente durante a geração.
- Avisos observados: Triton ausente, VAE de pintura sem arquivo safetensors com fallback de serialização e divergência de classe declarada do UNet. Não impediram a inicialização; funcionamento de geração e texturização ainda precisa ser testado.
- Nenhuma chamada de geração foi enviada. O servidor iniciado nesta validação foi encerrado após a checagem e a porta 8080 deixou de ter escuta, liberando seus recursos.
- Log local, ignorado pelo Git: `logs/validation_hunyuan_20261114.log`.

Resultado: **inicialização e contrato da API validados**. Não foi necessário alterar código, dependências ou modelos. Este registro não aprova a candidata nem valida um modelo 3D novo.

## Próxima etapa — reconstrução de teste

1. Atualizar a leitura de VRAM e confirmar que o ComfyUI continua encerrado.
2. Iniciar novamente o Hunyuan multiview pelo controle existente e confirmar a disponibilidade da API `/generation_all`.
3. Revisar o aviso lateral e aprovar a candidata. A aprovação deve criar outro ativo, preservando a exportação da origem.
4. Executar a primeira reconstrução nesse novo ativo; registrar parâmetros, duração, resultado e eventuais erros.

A otimização Blender e a conferência no Godot virão após a revisão do novo modelo.
Não há resultado de reconstrução novo validado neste registro.
