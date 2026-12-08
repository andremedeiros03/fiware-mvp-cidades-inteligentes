# Sprint 3 — Natal Smart Traffic

Interface acadêmica da UFRN/IMD para monitorar a região piloto de Natal, visualizar os dados da simulação e comparar trajetos. O frontend React/Vite usa o proxy local `/api` e o FastAPI aplica o OAuth 2.0 e o RBAC do Keyrock. Orion-LD fornece os snapshots e CrateDB recebe o histórico via QuantumLeap. Draco/PostgreSQL e Grafana seguem na infraestrutura existente. Leaflet usa os arquivos geográficos locais e as camadas base do OpenStreetMap. O roteamento usa o GraphML existente no backend.

## Backlog e aceite

| Módulo | Critério de conclusão |
| --- | --- |
| Autenticação | Entrar como `citizen`, sair e entrar como `traffic_manager` na mesma janela. A sessão antiga deixa de valer. POST por cookie requer CSRF. O diagnóstico exige decisão Permit e papel de gestor. |
| Painel | Exibir os quatro indicadores do Orion-LD, sensores, corredores e horário do último snapshot em Fortaleza. Identificar cobertura parcial e indicadores ausentes. |
| Mapa | Exibir as feições dos corredores, sensores, segmentos e semáforos. O indicador de congestionamento vem da observação associada ao segmento. Preservar popups e atribuição ao OpenStreetMap. |
| Rotas | Selecionar coordenadas no mapa ou por teclado, comparar as três alternativas do backend, inspecionar geometrias, tempos, distâncias e economia. A evidência arquivada aparece identificada como demonstração histórica. |
| Histórico | Filtrar período e corredor, alternar agrupamento por dia ou hora, ver os quatro gráficos, empates no ranking, cobertura e comparação de dias úteis e fins de semana. |
| Assistente | Enviar perguntas com CSRF, mostrar carregamento, erro, resposta e provedor configurado no servidor. |
| Entrega | Rodar testes Python, build e lint. Validar consultas locais sem republicar o histórico. Registrar etapas que dependem das contas Keyrock e da chave do provedor. |

## Decisões

- O logout encerra a sessão da aplicação, solicita revogação de access e refresh tokens e expira os cookies assinados `session` e `session.sig` do Keyrock 8.4 no host `localhost`. A interface apaga os dados em cache da sessão encerrada.
- A vista histórica abre com 27/11 a 03/12/2026, inclusive. Converte a data final para o início do dia seguinte no fuso de Fortaleza, conforme o fim exclusivo da API. Os gráficos preservam lacunas e o ranking usa o critério de cobertura do backend.
- O mapa associa Orion-LD e inventário pelo ID de segmento. Se o snapshot falhar, os segmentos permanecem visíveis como sem classificação. O simulador e o grafo continuam sendo as fontes de referência.
- A opção de demonstração lê o JSON histórico versionado. O cálculo normal consulta o Orion-LD e pode retornar três percursos coincidentes, inclusive com economia zero. As partes sem observação usam pesos de referência.
- O chat envia uma pergunta por chamada. A interface mantém a conversa da visita atual, enquanto o provedor configurado no servidor executa cada pergunta separadamente.

## Roteiro de demonstração · 7–9 minutos

1. Abra `http://localhost:5173`. Entre como cidadão e apresente a origem sintética dos indicadores. Confira o timestamp em Fortaleza e a quantidade de sensores consultados.
2. No **Mapa de Natal**, amplie um corredor. Abra o popup de um sensor e o de um semáforo virtual. Explique a legenda de congestionamento e a atribuição OpenStreetMap.
3. Em **Rotas inteligentes**, marque origem e destino em lados diferentes de um corredor e compare os três trajetos. Mostre tempo estimado, distância e cobertura. Abra **Demonstração histórica** para exibir a mudança de percurso documentada na Sprint 2.
4. Em **Análises históricas**, use a semana que já aparece selecionada. Alterne entre agrupamento por hora e por dia, selecione um corredor e compare melhores horários, cobertura e os dois tipos de dia.
5. Em **Assistente de IA**, use uma pergunta sugerida para a semana de referência e confira se a resposta identifica a simulação. O provedor deve estar configurado no mesmo processo do FastAPI.
6. Como cidadão, visite diretamente `/diagnostico` e confirme a restrição. Selecione **Sair** e entre com a conta de gestor na mesma janela. Confirme o papel no cabeçalho e abra **Diagnóstico**.

Preparação e instalação estão no [README](../README.md). Os papéis e o provisionamento original do Keyrock estão na [Sprint 2.1](SPRINT2.1.md). O inventário e o GraphML permanecem em `geodata/output/`, fora do Git.

## Verificação local

A homologação posterior informada pelo responsável confirmou autenticação, troca de papéis, painel, mapa, rotas, histórico e uma consulta ao Gemini sobre o último snapshot. O checkpoint local da versão homologada é `4d8009e`. Os registros abaixo correspondem à execução anterior, que ainda tinha validações manuais pendentes.

- Suíte Python com 118 testes aprovados, incluindo expiração dos cookies web do Keyrock no logout, exigência de CSRF e acesso ao diagnóstico por papel e decisão do Keyrock. Build TypeScript/Vite e lint aprovados.
- Inventário conferido com cinco corredores, 15 sensores, 10 semáforos e grafo de 2.687 nós e 6.127 arestas direcionadas.
- O Orion-LD retornou um snapshot sincronizado de 15 sensores às 23h55 de 03/12/2026 em Fortaleza. O CrateDB retornou 32.305 registros no total e 30.237 na semana de referência. O ranking global confirmou 22h. A comparação do último snapshot retornou as três opções com economia de zero no par arquivado. A evidência histórica registra 54,53 segundos de economia.
- O PostgreSQL retornou 32.310 registros no total e 30.240 na semana de referência, filtrados por `dateObserved`.
- O FastAPI já ativo na porta 8000 servia uma revisão anterior. A revisão atual foi exercitada em processo de teste separado. Reinicie o FastAPI no terminal que contém as variáveis locais do Keyrock e do provedor antes da demonstração.
- A troca de usuários no navegador e uma resposta ao vivo do Gemini ou Groq ainda precisam de validação com as contas de demonstração e o provedor configurado. A inspeção visual automatizada ficou pendente porque a sessão de navegador estava indisponível.
