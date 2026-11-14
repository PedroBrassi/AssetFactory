# Afrodite — auditoria preliminar para animação

Conferência realizada no Blender 5.3 em 14/11/2026, usando o GLB já exportado.
Esta etapa avalia geometria; não cria esqueleto, pesos ou animação e não comprova qualidade de deformação.

## Resultado observado

- Origem: `output/afrodite_referencia/exports/godot/afrodite_referencia/v001/model.glb`.
- SHA-256: `b85ae1e8851f6a81f056033b6200ca2f8b583d8ce94afbc92c33271a1653eca0`, preservado após a execução.
- Uma malha com 20.452 vértices, 27.999 faces triangulares e nenhuma face quadrangular.
- Uma camada UV e um material; nenhum esqueleto, ação ou shape key.
- A conectividade bruta indica 442 componentes. Ao unir posições coincidentes numa cópia temporária, com tolerância local de 0,000001, restam 4 componentes: 15.053, 33, 28 e 9 vértices.
- Bordas abertas caem de 12.063 para 3.755 na mesma cópia. Algumas podem corresponder a superfícies abertas de roupa; a contagem não identifica sozinha defeitos anatômicos.
- Nenhuma face degenerada ou aresta solta detectada pela verificação existente.
- As vistas frontal e lateral mostram a silhueta do personagem e pequenos fragmentos perto dos pés. A prévia usa material neutro para expor a geometria, não para julgar a textura.

## O que isso permite concluir

A fragmentação bruta do GLB superestimava a separação geométrica, pois vértices coincidentes podem estar separados por costuras UV. A união de posições foi apenas diagnóstica: não foi aplicada ao modelo exportado nem à cópia de revisão.

O personagem é uma base para experimentar rigging, mas ainda não está aprovado para animação. Triângulos não impedem animação por si só; a distribuição das faces nas articulações, os pesos, as roupas e o cabelo precisam ser avaliados dobrando o modelo com um esqueleto. Ainda não foi feita essa avaliação.

## Arquivos para continuar

Em `output/afrodite_referencia/animation_audit/audit_20261114_01/`:

- `review.blend`: cópia importada para inspeção no Blender, sem reparos ou esqueleto.
- `front.png`, `side.png`, `back.png`: vistas ortográficas da geometria.
- `report.json`: métricas antes e depois da união diagnóstica.

Os arquivos gerados permanecem ignorados pelo Git. O GLB original e o estado do pipeline são preservados.

## Plano após a auditoria inicial

Na cópia de trabalho, revisar os três fragmentos menores e identificar quais bordas abertas são intencionais. Depois preparar um esqueleto humano simples e pesos para testar flexão de joelho, cotovelo e ombro. Só decidir por retopologia após observar os defeitos de deformação; cabelo e saias também precisam de uma estratégia própria.

## Repetir a auditoria

Executar na raiz do projeto, com Blender instalado. Informar uma **pasta nova** como destino:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe' --background --factory-startup --python-exit-code 1 --python scripts/blender_animation_audit.py -- 'caminho/modelo.glb' 'caminho/pasta_nova'
```

O script recusa um destino existente e reutiliza `inspect_mesh` e `connected_components` da validação atual. Não altera o pipeline nem exporta por cima do GLB.

## Etapa seguinte — esqueleto e poses experimentais

Foi criado um esqueleto de 16 ossos, com posições aproximadas específicas para a Afrodite em A-pose. O cálculo de pesos por Bone Heat falhou tanto na malha original como numa cópia com posições coincidentes unidas. Nenhum vértice recebeu pesos válidos por essas tentativas.

Para permitir uma primeira inspeção de movimento, o experimento usa pesos aproximados pela distância aos quatro ossos mais próximos, normalizados por vértice. **Esses pesos não constituem um rig aprovado** e não isolam semanticamente corpo, roupa e cabelo. A geometria, as UVs e os materiais da cópia final não foram unidos ou reparados.

Arquivo de trabalho: `output/afrodite_referencia/animation_audit/pose_test_20261114_03/pose_test.blend`.

Abra no Blender e selecione os quadros marcados na linha do tempo:

| Quadro | Teste |
| --- | --- |
| 1 | Repouso |
| 30 | Flexão de joelho de 60°, vista lateral em `knee_60.png` |
| 60 | Flexão de cotovelo de 75°, vista frontal em `elbow_75.png` |
| 90 | Elevação de ombro de 45°, vista frontal em `shoulder_45.png` |
| 120 | Retorno ao repouso |

As poses usam o lado X positivo do personagem, identificado como `.L` nos ossos. Existem imagens PNG e `report.json` na mesma pasta. A câmera do arquivo salvo fica frontal; use a vista lateral do Blender para examinar o joelho.

### Resultado visual e limites

O cotovelo e o ombro arrastam indevidamente partes da saia e do tronco. Na flexão do joelho, tecido e perna também precisam de tratamento separado. As métricas registraram arestas com alongamento superior a 3x nas três poses: 19 no joelho, 82 no cotovelo e 112 no ombro. São indicadores de deformação deste rig experimental, não uma prova de que a geometria é irrecuperável.

**Não aprovado para uso no jogo.** Corrigir primeiro a posição dos ossos e os pesos, começando pelo cotovelo: retirar influência do antebraço/mão sobre a saia e o tronco e refinar a transição do cotovelo. Repetir o teste antes de decidir pela necessidade de retopologia. Roupas, cabelo, dedos e uma caminhada completa continuam pendentes.

### Verificação realizada

O `.blend` salvo foi reaberto no Blender: 16 ossos, modificador vinculado ao esqueleto, pesos normalizados, ação com poses nos quadros indicados, contagens originais de vértices/faces e camada UV preservadas. O SHA-256 do GLB original permanece igual ao registrado acima. O teste não altera o pipeline nem gera outra exportação Godot.

Para repetir em outra pasta nova, execute `scripts/blender_afrodite_pose_test.py` com os mesmos dois argumentos da auditoria (GLB e destino). Esse script é um experimento específico, não um autorig geral.

## Correção dos pesos do cotovelo

Arquivo atualizado: `output/afrodite_referencia/animation_audit/elbow_refined_20261114_02/pose_test.blend`.
O quadro 60 contém o cotovelo de 75° e o quadro 90 continua disponível para revisar o ombro.

`scripts/blender_refine_afrodite_elbow.py` abre o experimento anterior e salva outra cópia. A correção restringe a influência do antebraço e da mão ao corredor geométrico dos braços em A-pose, redistribui os pesos fora dessa região e suaviza a transição no cotovelo e no pulso. Não separa semanticamente roupa e corpo. O corredor usa o contorno XZ e um limite de profundidade, pois os ossos aproximados estavam deslocados em relação à superfície do braço.

Na pose do cotovelo de 75°:

| Métrica | Antes | Depois |
| --- | --- | --- |
| Arestas com comprimento superior a 3× o repouso | 82 | 0 |
| Maior razão de comprimento | 6,56× | 1,26× |
| Maior deslocamento fora dos corredores dos braços | 0,105 unidade | Menor que 0,000001 unidade |

A inspeção visual confirmou que a saia e o tronco deixaram de acompanhar a flexão do antebraço na região protegida. Isso é uma melhora do teste de cotovelo, não uma aprovação de todo o rig. A pose de ombro ainda apresenta deformações do tronco e requer um ajuste próprio; o joelho também continua pendente.

Verificação automatizada em `tests/blender/check_afrodite_elbow.py`: reabre os arquivos e verifica os dois cotovelos a 0°, 30°, 60°, 75° e 90°; pesos normalizados, geometria e UVs iguais à cópia anterior, região central protegida estável e hash do GLB original preservado. Os dez casos passaram; a maior razão de comprimento foi 1,33×. Essas métricas não medem auto-interseções ou qualidade artística.

Para repetir, use o Blender com `--python-exit-code 1 --python scripts/blender_refine_afrodite_elbow.py -- anterior.blend pasta_nova`. Para verificar o resultado, execute `tests/blender/check_afrodite_elbow.py` pelo Blender com os argumentos `anterior.blend corrigido.blend` após `--`.

## Correção dos pesos do ombro

Para continuar o trabalho, use agora `output/afrodite_referencia/animation_audit/shoulder_refined_20261114_03/pose_test.blend`. O quadro 90 mostra a elevação do ombro de 45°; o quadro 60 mantém o teste do cotovelo e o quadro 1 é o repouso.

`scripts/blender_refine_afrodite_shoulder.py` reduz a influência dos braços sobre o centro do tronco e o cabelo posterior usando transições suaves nas coordenadas da A-pose. O peso retirado é redistribuído aos grupos do corpo; os pesos dos antebraços e das mãos são preservados. A geometria não é alterada.

| Métrica na elevação de 45° | Antes | Depois |
| --- | --- | --- |
| Arestas com comprimento superior a 3× o repouso | 101 | 0 |
| Maior razão de comprimento | 8,31× | 2,46× |
| Maior deslocamento no centro do tronco e cabelo posterior protegidos | 0,082 unidade | Menor que 0,000001 unidade |

A inspeção visual da pose frontal confirmou a redução do arrasto do tronco e do cabelo. O ombro continua sendo um rig experimental: as máscaras não reconhecem semanticamente o corpo, e métricas de arestas não aprovam anatomia, volume, auto-interseções ou qualidade artística.

`tests/blender/check_afrodite_shoulder.py` passou nos dois ombros a 0°, 15°, 30°, 45° e 60°; a pior razão de comprimento foi 2,90×. Também verificou normalização dos pesos, preservação exata de vértices/faces/UVs, pesos dos antebraços e mãos e hashes da cadeia de fontes até o GLB exportado. Os dez testes anteriores de cotovelo passaram na nova cópia, com a mesma pior razão de 1,33×.

Para repetir, execute `scripts/blender_refine_afrodite_shoulder.py` no Blender com os argumentos `anterior.blend pasta_nova` após `--`. Para verificar, execute `tests/blender/check_afrodite_shoulder.py` com `anterior.blend corrigido.blend`. Use `--python-exit-code 1` para sinalizar falhas na execução.

Próxima etapa: corrigir joelho e influência sobre a saia. Caminhada, combinações de movimentos e validação no Godot continuam pendentes.
