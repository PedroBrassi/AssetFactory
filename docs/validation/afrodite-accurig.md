# Afrodite — revisão da exportação AccuRIG

Conferência em 15/11/2026, usando Blender 5.3. Entradas fornecidas pelo usuário:
`afrodite_accurig.fbx` e `afrodite_accurig_rigged.fbx`.

## Estrutura importada

| Verificação | Resultado |
| --- | --- |
| Malhas | 1 |
| Vértices antes e depois | 20.452 |
| Triângulos antes e depois | 27.999 |
| Camadas UV | 1 |
| Materiais | 1 |
| Esqueletos | 1, com 118 ossos |
| Vértices com pesos | 20.452 |
| Vértices sem pesos de deformação | 0 |
| Soma dos pesos por vértice | 0,9999775 a 1,00000014 |
| Vértices fora da tolerância de normalização de 0,0001 | 0 |
| Máximo de influências por vértice | 6 |

As contagens da malha foram preservadas; isso não prova equivalência exata de vértices/poses entre FBXs. A maior dimensão vertical importada é aproximadamente 1,99 unidade. Quantidade de ossos e cobertura de pesos não aprovam deformação ou qualidade artística.

## Animação e materiais

- Ações esqueléticas importadas: `Armature|0_Open A_UE5`, quadros 1–1800, e `Armature|0_T-Pose`, quadro 1. Há duas ações adicionais do objeto de shape keys com intervalo 0–0, que não devem ser contadas como duas caminhadas extras.
- Taxa de quadros da cena: 60 FPS.
- Amostragem da ação ativa nos quadros 1, 60, 300, 600, 900, 1200, 1500 e 1800: maior deslocamento em relação ao primeiro quadro foi de aproximadamente 0,000235 unidade. Não foi identificada uma caminhada nessa amostra; a duração de uma ação não demonstra que ela contém movimento útil.
- Não foram importadas imagens de arquivo associadas ao material do FBX rigado. O JSON auxiliar também apresenta `Textures` e `Resource Textures` vazios. A presença de UVs não significa que os mapas de textura tenham sido exportados corretamente.
- As imagens de revisão usam material neutro para inspecionar geometria; a ausência de cor nelas, por si só, não seria prova de textura ausente. A conclusão acima vem dos dados de material/imagens e do JSON auxiliar.

## Arquivos da revisão

Pasta: `output/afrodite_referencia/accurig_review/review_20261115_01/`.
Contém cópias isoladas dos FBXs e pastas auxiliares em `input/`, `report.json`, `motion_check.json`, `review.blend` e vistas `front.png`/`side.png`.

`scripts/blender_inspect_external_rig.py` aceita um FBX e uma pasta nova, com `--reference outro.fbx` opcional. Ele importa cópias, confere cobertura de pesos, ossos, ações, contagens de malha e imagens; não altera os FBXs originais nem o estado do pipeline. O `.blend` salvo foi reaberto e as contagens e a normalização dos pesos foram conferidas. Os hashes dos dois FBXs permaneceram intactos durante a inspeção.

## Próximo teste

Recuperar o material do modelo original e avaliar este esqueleto com poses controladas, sem assumir que o clipe de caminhada foi exportado. Depois conferir a exportação/importação no Godot. O resultado é promissor como alternativa ao rig experimental, mas ainda não valida o funcionamento para outros personagens nem uma integração automática com o AssetFactory.


## Continuação da comparação

A textura original foi recuperada e a cópia ganhou poses controladas de joelho, cotovelo e ombro. O GLB reimportado preservou os 118 ossos e a imagem 2048 × 2048. Arquivos em `output/afrodite_referencia/accurig_review/textured_checks_20261115_01/`. Isso não corrige automaticamente colisões de roupa ou aprova o rig para o jogo.

O fluxo gratuito e independente do AccuRIG passou a usar projetos de pontos com Blender/Rigify; veja [o guia](../animation-rigify.md).
