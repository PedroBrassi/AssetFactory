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

## Correção dos pesos do joelho e proteção da saia

Cópia atual para continuar: `output/afrodite_referencia/animation_audit/knee_refined_20261114_08/pose_test.blend`. O quadro 30 contém a flexão de joelho de 60°. As imagens `knee_60_side.png` e `knee_60_front.png` permitem conferir a pose lateral e frontal.

As tentativas iniciais de separar roupa e perna apenas por coordenadas foram rejeitadas por piorarem as métricas. A solução em `scripts/blender_refine_afrodite_knee.py` identifica, numa cópia temporária com posições coincidentes unidas, os componentes abaixo de 31% da altura que incluem cada pé. Nessa seção foram encontrados dois componentes de perna, com 799 e 874 vértices, separados dos painéis de roupa. O mapeamento para o GLB original abrange 964 e 1.139 vértices, incluindo as costuras UV.

Somente essas regiões recebem influência de canela e pé, com transições suaves no joelho e tornozelo. A geometria original não é unida nem alterada. Os pesos dos braços são mantidos, e a influência retirada da roupa é redistribuída aos grupos do corpo. Se a identificação das pernas for ambígua, o script interrompe a correção.

| Métrica na flexão de 60° | Antes | Depois |
| --- | --- | --- |
| Arestas com comprimento superior a 3× o repouso | 19 | 0 |
| Maior razão de comprimento | 6,21× | 1,90× |
| Maior deslocamento fora dos componentes de perna | 0,463 unidade | Menor que 0,000001 unidade |

`tests/blender/check_afrodite_knee.py` verifica ambos os joelhos a 0°, 30°, 45°, 60° e 90°, incluindo movimento efetivo da perna flexionada, estabilidade da perna oposta, regiões protegidas de roupa e corpo, normalização dos pesos, geometria/faces/UVs e hashes das fontes. Os dez casos passaram; a maior razão de comprimento foi 2,18×. Os dez testes de cotovelo e dez de ombro também passaram na nova cópia.

**Limite desta etapa:** a saia deixou de acompanhar indevidamente a flexão isolada do joelho, mas permanece sem simulação de tecido e sem colisão. A perna pode atravessar painéis estáticos em algumas poses. A correção não aprova a aparência final, o movimento da coxa nem a caminhada.

Para repetir, execute `scripts/blender_refine_afrodite_knee.py` pelo Blender com `anterior.blend pasta_nova` após `--`. Para verificar, execute `tests/blender/check_afrodite_knee.py` com `anterior.blend corrigido.blend`. Use `--python-exit-code 1` para sinalizar falhas.

Próximo passo pequeno: testar o balanço da coxa e a interação da perna com a saia antes de montar um ciclo de caminhada.

## Teste de balanço da coxa — diagnóstico

Arquivo: `output/afrodite_referencia/animation_audit/thigh_test_20261114_01/thigh_test.blend`. A etapa acrescenta poses após o quadro 120 e mantém os pesos e a geometria da cópia anterior. Os quadros 30, 60 e 90 continuam disponíveis para os testes isolados anteriores.

| Quadro | Pose | Arestas acima de 3× | Maior razão de comprimento | Pares de interseção amostrados |
| --- | --- | --- | --- | --- |
| 1 | Repouso | 0 | 1,00× | 0 |
| 150 | Coxa esquerda para frente, 20° | 22 | 27,84× | 0 |
| 180 | Coxa esquerda para trás, 15° | 17 | 21,05× | 0 |
| 210 | Coxa direita para frente, 20° | 98 | 39,73× | 0 |
| 240 | Coxa direita para trás, 15° | 90 | 30,30× | 118 |
| 270 | Coxa esquerda à frente, joelho a 40° | 22 | 27,84× | 73 |
| 300 | Coxa direita à frente, joelho a 40° | 98 | 39,73× | 175 |
| 330 | Retorno ao repouso | 0 | 1,00× | 0 |

Há imagens frontais e laterais para cada pose, exceto o repouso final. A inspeção visual confirmou arrasto de roupa e passagens da perna por painéis em algumas poses. O movimento da coxa também deslocou partes da região superior do corpo em até 0,012 unidade. **O teste da coxa não está aprovado**: a próxima correção deve tratar os pesos da coxa/quadril e a influência sobre a roupa, antes de criar a caminhada.

As interseções são pares de triângulos entre 2.940 faces da parte inferior das pernas e 9.246 faces candidatas de roupa abaixo de 45% da altura. Essa classificação usa conectividade e altura, não reconhecimento semântico; pode incluir outras superfícies e não cobre toda a coxa. As contagens não medem volume penetrado nem equivalem a uma validação completa de colisão.

`scripts/blender_afrodite_thigh_test.py` gera o experimento a partir do blend anterior em uma pasta nova. `tests/blender/check_afrodite_thigh.py` reabre o arquivo e verifica preservação exata de geometria/faces/UVs/pesos, poses e métricas de alongamento reproduzíveis, imagens, marcadores e hashes das fontes. Essa verificação confirma a reprodução do diagnóstico, não a qualidade do modelo.

As oito poses do diagnóstico foram verificadas no arquivo salvo. Os trinta testes anteriores de cotovelo, ombro e joelho também passaram nessa cópia; esse resultado não valida os novos movimentos de coxa.

Não é um ciclo de caminhada: ainda não há IK, contato dos pés, deslocamento do corpo ou simulação/colisão de tecido.

## Correção de pesos da coxa e do quadril

Cópia atual: `output/afrodite_referencia/animation_audit/thigh_refined_20261114_01/thigh_test.blend`. Os quadros 150 a 300 preservam as poses de diagnóstico; 210 é a coxa direita à frente e 300 combina coxa direita e joelho.

`scripts/blender_refine_afrodite_thigh.py` resolve uma transição harmônica dos pesos em um grafo temporário da malha, com posições coincidentes unidas apenas para o cálculo. As duas pernas abaixo de 31% da altura servem de limites, a roupa nessa seção permanece sem influência de coxa e a transição ao quadril termina a 48% da altura. A solução convergiu em 2.992 iterações, com variação máxima inferior a 0,000001. A geometria real, faces, UVs e os pesos de braço, antebraço, mão, canela e pé foram preservados.

| Pose | Maior razão antes | Maior razão depois | Pares de interseção antes → depois |
| --- | --- | --- | --- |
| Coxa esquerda à frente | 27,84× | 1,47× | 0 → 71 |
| Coxa esquerda atrás | 21,05× | 1,53× | 0 → 147 |
| Coxa direita à frente | 39,73× | 1,44× | 0 → 3 |
| Coxa direita atrás | 30,30× | 1,72× | 118 → 333 |
| Coxa e joelho esquerdos | 27,84× | 1,64× | 73 → 62 |
| Coxa e joelho direitos | 39,73× | 1,64× | 175 → 3 |

As seis poses deixaram de apresentar arestas com comprimento superior a 3× o repouso. A parte superior do corpo ficou estável, com deslocamento máximo inferior a 0,000001 unidade na região verificada.

**A correção é de pesos, não de colisão da roupa.** A amostragem de interseções aumentou em algumas poses, sobretudo na coxa direita para trás. São contagens de pares de triângulos, não volume penetrado; imagens e relatório foram preservados para a revisão. O conjunto perna/saia continua sem aprovação para caminhada ou jogo.

`tests/blender/check_afrodite_thigh_refinement.py` reabre a cópia e confere as oito poses, métricas reproduzíveis, movimento efetivo das pernas, estabilidade da parte superior do corpo, pesos normalizados e grupos preservados, geometria/faces/UVs e hashes das fontes até o GLB. Essa verificação e os trinta testes anteriores de cotovelo, ombro e joelho passaram na nova cópia.

Para repetir, execute o script de correção no Blender com `diagnostico.blend pasta_nova` após `--`. Execute a verificação com `diagnostico.blend corrigido.blend`. Use `--python-exit-code 1` para sinalizar falhas.

Próxima etapa: preparar controles próprios para os painéis da saia e testar seu afastamento da perna nas poses já registradas, antes de criar a caminhada.
