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

## Próximo passo pequeno

Na cópia de trabalho, revisar os três fragmentos menores e identificar quais bordas abertas são intencionais. Depois preparar um esqueleto humano simples e pesos para testar flexão de joelho, cotovelo e ombro. Só decidir por retopologia após observar os defeitos de deformação; cabelo e saias também precisam de uma estratégia própria.

## Repetir a auditoria

Executar na raiz do projeto, com Blender instalado. Informar uma **pasta nova** como destino:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe' --background --factory-startup --python-exit-code 1 --python scripts/blender_animation_audit.py -- 'caminho/modelo.glb' 'caminho/pasta_nova'
```

O script recusa um destino existente e reutiliza `inspect_mesh` e `connected_components` da validação atual. Não altera o pipeline nem exporta por cima do GLB.
