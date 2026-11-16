# Integração MIA — validação local

Em 16/11/2026, a integração foi exercitada com a instalação MIA v2 já existente no Ubuntu-24.04/WSL2, ambiente Miniforge `assetfactory-mia`, RTX 3070 Laptop 8 GB e Blender 5.3 no Windows.

- Consulta real ao serviço pelo worker do AssetFactory: disponível e interface compatível.
- Fluxo real completo com **Corrida de teste**: GLB/FBX exportados, Blender validou o rig e salvou `review.blend`. A nova versão fica em `output/afrodite_referencia/animation/mia_<data>_<id>/`; consulte a página Animação para o caminho exato.
- Fluxo real completo pelos botões Qt com **Somente rig**: resultado versionado em `mia_20261116_011526_d4d2c5ba`, 22 ossos, abertura habilitada e temporizador da interface continuou ativo durante o processamento.
- O SHA256 do GLB original da Afrodite foi conferido após a geração: `b85ae1e8851f6a81f056033b6200ca2f8b583d8ce94afbc92c33271a1653eca0`.
- A suíte sem modelos inclui testes de cópia/versionamento, caminhos com espaços, isolamento da consulta, falhas preservando versões anteriores, resultados incompletos, configuração inválida, respostas intermediárias do Gradio e responsividade Qt.

Os testes técnicos não aprovam a qualidade artística. Permanecem deformações de roupa e fragmentos no modelo de teste; a corrida requer revisão antes do uso no jogo. A integração não altera a malha de origem para corrigir esses problemas e não publica automaticamente o resultado na exportação Godot.
