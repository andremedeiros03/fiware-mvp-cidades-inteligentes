# Sprint 2 — Análise, roteamento e inteligência artificial

## Objetivo e entregas

A Sprint 2 transformou a infraestrutura da Sprint 1 em um backend capaz de consultar snapshots, analisar padrões históricos, calcular trajetos com pesos dinâmicos e interpretar resultados por meio de LLM com Tool Calling. A validação foi realizada no ambiente local do projeto, na branch `feature/smart-routing`.

| Atividade | Resultado funcional |
|---|---|
| SP2-01 — Testes de carga | Publicações MQTT e persistência verificadas; divergências registradas |
| SP2-02 — Base histórica | Semana sintética consolidada |
| SP2-03 — History Service | Consultas parametrizadas ao CrateDB |
| SP2-04 — Orion Service | Snapshot dos 15 sensores monitorados |
| SP2-05 — Analytics Service | Indicadores por corredor |
| SP2-06 — Routing Service | Comparação de três critérios de roteamento |
| SP2-07 — FastAPI | 11 endpoints funcionais |
| SP2-08 — Integração LLM | Gemini e Groq configuráveis |
| SP2-09 — Tool Calling | Oito ferramentas locais autorizadas |
| SP2-10 — Integração e validação | Demonstração histórica, testes, tratamento de erros e documentação |

A publicação no GitHub é uma etapa posterior à revisão dos arquivos. A aprovação funcional não implica implantação em produção.

## 1. Base histórica

Período simulado: **27/11/2026 00:00 a 04/12/2026 00:00 (fim exclusivo)**, UTC-03:00. A grade possui uma observação por sensor a cada cinco minutos, 288 instantes por dia, cinco corredores e 15 sensores. As datas representam o relógio da simulação, não necessariamente a data em que os testes foram executados.

Corredores: Salgado Filho (`salgado-filho`), Prudente de Morais (`prudente`), Nevaldo Rocha (`nevaldo-rocha`), Antônio Basílio (`antonio-basilio`) e Romualdo Galvão (`romualdo-galvao`).

| Base | Observações distintas no intervalo | Esperadas | Cobertura |
|---|---:|---:|---:|
| CrateDB — QuantumLeap | 30.237 | 30.240 | 99,9901% |
| PostgreSQL — Draco | 30.240 | 30.240 | 100% |

A base do CrateDB contém 2.015 dos 2.016 snapshots completos. Uma interrupção da simulação por suspensão do computador foi recuperada com `sprint1/resume.py`, que publicou os 3.669 registros então ausentes. As três observações que permaneceram ausentes no CrateDB foram verificadas no PostgreSQL no mesmo instante: 03/12/2026 09:05 UTC-03 (12:05 UTC). Identificadores curtos:

- `s1-sensor-osm-503422271-554860585-0`
- `s1-sensor-osm-503426482-504801691-0`
- `s1-sensor-osm-4850564572-596783070-0`

A causa específica da divergência entre os caminhos de persistência não foi estabelecida. Não foi executado backfill manual nem nova publicação para mascarar a divergência. A recuperação a partir do PostgreSQL permanece uma possibilidade não realizada. O histórico foi consultado sem duplicatas detectadas no intervalo validado.

### Indicadores temporais

| Data simulada | Registros CrateDB | Congestionamento | Cobertura |
|---|---:|---:|---:|
| 27/11 | 4.320 | 23,33% | 100% |
| 28/11 | 4.320 | 1,99% | 100% |
| 29/11 | 4.320 | 8,15% | 100% |
| 30/11 | 4.320 | 18,15% | 100% |
| 01/12 | 4.320 | 26,39% | 100% |
| 02/12 | 4.320 | 19,58% | 100% |
| 03/12 | 4.317 | 20,85% | 99,9306% |

| Indicador | Dias úteis | Fim de semana | Geral |
|---|---:|---:|---:|
| Observações | 21.597 | 8.640 | 30.237 |
| Congestionadas | 4.678 | 438 | 5.116 |
| Congestionamento | 21,66% | 5,07% | 16,92% |
| Velocidade média (km/h) | 38,947 | 42,955 | 40,092 |
| Ocupação média | 15,905% | 11,249% | 14,575% |
| Cobertura | 99,9861% | 100% | 99,9901% |

Melhor faixa histórica: 22h–23h, 7 de 1.260 observações congestionadas (0,56%); pior: 18h–19h, 868 de 1.260 (68,89%). A faixa 09h–10h, com 1.257/1.260 registros (99,7619%), foi excluída do ranking por cobertura incompleta. O ranking considera cobertura e classificação booleana completas e preserva empates; não é previsão de tráfego.

O último snapshot no Orion-LD apresenta 15/15 sensores sincronizados em `2026-12-04T02:55:00.000Z` (`2026-12-03T23:55:00-03:00`), sem congestionamento classificado nos segmentos observados. A camada de ferramentas fornece horário UTC e horário local já convertido.

## 2. Serviços e arquitetura

- `history_service.py`: consulta histórico filtrado por inventário/provedor conforme a consulta, com agregação por sensor.
- `orion_service.py`: normaliza observações do broker; valida a disponibilidade do inventário.
- `analytics_service.py`: agrega indicadores por corredor; a média de médias por sensor não deve ser confundida com uma média ponderada por observação.
- `temporal_service.py`: analisa períodos de até 31 dias com grade de cinco minutos, horário local, agrupamentos horário/diário/dias úteis e fins de semana, cobertura e ranking.
- `routing_service.py`: usa Dijkstra no grafo dirigido e pesos de distância, tempo de referência e tempo dinâmico; velocidades ausentes ou inválidas não devem ser interpretadas como congestionamento zero. O peso dinâmico usa a velocidade observada válida com piso de 5 km/h; vias não monitoradas utilizam referência.
- `tools_service.py`: registro autorizado, validação Pydantic, indicadores derivados, normalização de timestamps e envio de resultados ao agente.
- `agent_service.py`, `gemini_service.py`, `llm_service.py`: seleção manual de provedor, chamadas de ferramentas e histórico de auditoria. O Gemini usa SDK nativo, preservando conteúdo original e assinaturas durante o fluxo de funções.
- `main.py`: FastAPI com validação e tratamento de falhas de infraestrutura e de provedores.

## 3. Demonstração de roteamento histórico

O script `backend/services/historical_route_demo.py` priorizou snapshots completos com velocidades válidas, pesquisando pares candidatos de nós associados às arestas monitoradas. Encontrou um exemplo positivo no primeiro snapshot examinado (481 pares candidatos), às **07:05 de 27/11/2026**, com 15/15 sensores classificados como congestionados. Não houve alteração do broker nem nova publicação.

Origem: nó `503422528` (-5.8153365, -35.2059854). Destino: nó `503426482` (-5.8182028, -35.2070393).

| Métrica | Menor distância | Referência | Dinâmica |
|---|---:|---:|---:|
| Distância (m) | 970,60 | 974,50 | 1.611,11 |
| Tempo de referência (s) | 91,84 | 86,23 | 89,63 |
| Tempo estimado no mesmo cenário (s) | 149,77 | 144,16 | 89,63 |
| Arestas monitoradas no trajeto | 1 | 1 | 0 |
| Arestas congestionadas identificadas | 1 | 1 | 0 |

Economia estimada: 144,16 − 89,63 = **54,53 s (37,8%)**, apesar da distância maior. `route_changed = true`. Evidência: `historical_route_demo.json`.

Apenas 15/6.127 arestas do grafo (aprox. 0,245%) recebem velocidade observada; as outras 6.112 usam referência. A rota dinâmica escolhida não contém nenhuma aresta monitorada e seu tempo depende inteiramente das velocidades de referência. O caso foi selecionado por apresentar ganho positivo: comprova adaptação algorítmica em um cenário sintético, não ganho médio, garantia de desempenho ou ausência de congestionamento em vias não monitoradas.

## 4. Inteligência artificial

O Gemini `gemini-3.5-flash-lite` foi validado como provedor principal via SDK oficial; a Groq `openai/gpt-oss-120b` permanece alternativa configurável. A migração foi motivada por limite TPM (HTTP 429) na Groq. Um teste inicial do Gemini via compatibilidade OpenAI apresentou timeout; o Flash-Lite respondeu pela API nativa e SDK. A chave nunca precisa constar no repositório.

Ferramentas autorizadas: `analyze_current_traffic`, `get_current_traffic`, `analyze_historical_traffic`, `compare_routes`, `analyze_hourly_traffic`, `analyze_daily_traffic`, `find_best_travel_period`, `compare_weekday_weekend`.

Consultas ao Gemini via CLI e FastAPI confirmaram escolha de ferramentas, dados históricos corretos e combinação de múltiplas ferramentas. A aplicação utiliza cálculo determinístico no Python e instruções de interpretação; LLMs podem cometer erros, e cotas/latência continuam dependências externas. Sem troca automática de provedor nem controle físico de semáforos.

## 5. Validação final

- `python -m pytest -q tests/`: **97 passed in 4.17s**. A suíte inclui validação temporal, agente Gemini/Groq com mocks, APIs, roteamento, ferramentas e timestamps; não equivale a teste de carga completo nem garante ausência de falhas.
- Quatro endpoints temporais: HTTP 200, 30.237 observações, cobertura 99,9901% em cada consulta semanal.
- `POST /agent/chat`: HTTP 200, Gemini, `find_best_travel_period`, melhor faixa às 22h e pior às 18h.
- Horário local do snapshot confirmado deterministamente na resposta de `execute_tool`.

## 6. Limitações e próximos passos

O mapa é uma região piloto, não toda Natal. A telemetria é sintética, e os tempos calculados não representam medição real, previsão confiável ou navegação operacional. A extração OSM pode mudar; o inventário e o grafo originais precisam ser preservados com os dados persistentes para reproduzir os resultados. O frontend ainda não foi implementado. A Sprint 3 poderá consumir os endpoints diretamente e exibir geometrias, indicadores e respostas do agente com avisos de cobertura, fonte, período e natureza sintética.
