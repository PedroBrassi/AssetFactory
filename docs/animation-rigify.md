# Animação local com Blender e Rigify

Esta é a primeira versão do fluxo para **humanoides**, com pontos ajustados manualmente e geração local de rig, pesos e uma prévia animada. O backend é o Blender com seu Rigify (código aberto, GPL-2.0-or-later). Não depende de AccuRIG, serviço pago, pesos de IA, download de modelos ou servidor de geração.

Não é um autorig universal nem uma caminhada pronta para produção. O guia inicial é uma sugestão do Rigify dimensionada para a altura do modelo; a pessoa precisa conferir a anatomia. Saia, cabelo e acessórios ainda podem exigir correção de pesos ou controles próprios.

## Usar pela interface

1. Selecione um ativo e abra **Animação · Rigify** na barra lateral, ou **Ctrl+0**.
2. Use um **GLB estático**, sem esqueleto existente. O modelo da exportação é sugerido automaticamente, mas é possível escolher outro GLB.
3. Clique em **1 · Criar projeto de pontos**. A cópia e o editor são preparados em segundo plano.
4. Clique em **2 · Ajustar pontos no Blender**. Use esse botão para registrar a aba temporária do AssetFactory; abrir o `.blend` diretamente não registra essa aba.
5. Selecione o esqueleto `AssetFactory_Guide`, pressione **Tab** para Edit Mode e ajuste as extremidades dos ossos. Confira de frente e de lado, sobretudo ombros, cotovelos, quadril, joelhos e pés. Não edite a malha para ajustar os pontos.
6. Na barra lateral do viewport (**N**), abra a aba **AssetFactory** e clique em **Salvar e confirmar pontos**. Isso salva coordenadas, orientação dos ossos, uma revisão JSON e o editor. O Blender aplica as transformações do guia para manter suas coordenadas consistentes.
7. Volte ao AssetFactory, clique em **Atualizar pontos salvos** e depois em **3 · Gerar rig e prévia**. A geração usa os últimos pontos confirmados, não mudanças ainda não confirmadas no editor.
8. Abra o resultado no Blender para conferir os controles, pesos e a prévia. A geração produz um GLB quando os pesos conseguem cobrir a malha. A importação final no Godot ainda deve ser verificada.

Se os pontos mudarem depois de uma geração, a interface avisa que o resultado anterior está desatualizado. Gere outra versão para usar as novas posições. O resultado anterior é preservado.

## Persistência

```text
output/<ativo>/animation/work_<data>_<id>/
├── model.glb                  # cópia imutável da entrada
├── project.json               # origem, backend e SHA-256
├── editor.blend               # guia editável
├── landmarks.json             # última revisão confirmada ou sugestão inicial
├── landmarks_versions/        # revisões confirmadas dos pontos
├── latest_run.json            # referência ao último resultado
└── rig_<data>_<id>/
    ├── points_used.json       # fotografia dos pontos usados nesta geração
    ├── rig.blend
    ├── report.json
    └── model.glb              # existe quando a geração/exportação tem sucesso
```

Os pontos incluem `head`, `tail` e `roll` dos ossos em coordenadas do Blender. São vinculados por SHA-256 à cópia de entrada. Não são reutilizados silenciosamente em outro personagem ou numa malha alterada. Para outro modelo, crie um projeto próprio e ajuste seu guia. Os pontos de um mesmo projeto podem ser reabertos e reaproveitados em várias gerações.

O modelo e o estado do pipeline de imagem/reconstrução/exportação não são substituídos. Essa etapa ainda tem relatórios próprios, separados dos estados do fluxo estático. Arquivos gerados permanecem ignorados pelo Git.

## Pesos e limites

O primeiro método é o cálculo de pesos por calor do Blender. Se deixar vértices sem pesos, o backend tenta uma cópia temporária voxelizada e transfere seus pesos à malha original, mantendo sua geometria e UVs. Esse método aproximado fica identificado no relatório. Os pesos finais são normalizados e limitados às quatro maiores influências por vértice. Se o cálculo falhar, o Blender com o rig é salvo para revisão, mas não é anunciada uma exportação pronta.

A cobertura de pesos não garante deformação correta. O fallback pode misturar influências de corpo e roupa. Revise o resultado visualmente; não há correção semântica automática de saia/cabelo nem simulação de tecido ou colisão. O guia básico não cria dedos ou rig facial.

A ação `AF_MovementPreview` é um ciclo de FK em espaço fixo para observar movimento. Não contém IK para contato com o chão, root motion ou uma caminhada de qualidade garantida. Ela pode mostrar pés deslizando e roupas atravessando o corpo. Os controles do Rigify ficam no `.blend`; o GLB exporta o esqueleto de deformação e a animação avaliada.

## Requisitos e validação

Testado com Blender 5.3 e o Rigify incluído em `scripts/addons_core/rigify`. O executável usa a configuração central `blender.executable` ou a busca já existente no projeto. As dependências Python da aplicação não foram ampliadas. Não foram instalados outros agentes ou addons.

- `tests/test_animation_workspace.py`: cópia/versionamento, vínculo dos pontos ao modelo, confirmação obrigatória, coordenadas inválidas, falhas e responsividade da página.
- `tests/blender/check_rigify_workspace.py`: abrir o resultado, conferir cobertura/normalização dos pesos e verificar que o GLB reimportado mantém o movimento. Execute pelo Blender com `--python-exit-code 1 --python tests/blender/check_rigify_workspace.py -- caminho/do/work_...`.
- Integração exercitada num modelo sintético: preparar guia, simular confirmação dos pontos, gerar Rigify, exportar e reimportar. Isso verifica a infraestrutura, não a qualidade de animação da Afrodite.
- Fallback voxel e operação de salvar pontos também exercitados em cópia sintética separada.

A Afrodite tem um projeto inicial preparado, com pontos **ainda não confirmados**. A geração real dela por este novo fluxo aguarda essa revisão manual.

## Comparação com o arquivo do AccuRIG

A textura de 2048×2048 do GLB original foi reaplicada à cópia do rig externo, com poses controladas nos quadros 1 (repouso), 30 (joelho), 60 (cotovelo), 90 (ombro) e 120 (repouso). Arquivos em `output/afrodite_referencia/accurig_review/textured_checks_20261115_01/`: `textured_rig.blend`, `textured_rig.glb`, prévias e relatório.

O GLB reimportado preservou o esqueleto de 118 ossos e a imagem de textura. Esse arquivo é apenas uma comparação com o rig já fornecido; o fluxo Rigify usa o GLB estático original e não depende dele.
