# API REST — Natal Smart Traffic

## Cobertura e cenários da Sprint 4

- `GET /traffic/current?view=coverage` entrega limites, versão, métricas do grafo, extensão monitorada e contagens do inventário ativo. A cobertura representa a extensão direcionada instrumentada dividida pela extensão de todas as arestas do grafo.
- `GET /traffic/current?view=jurisdictions` entrega, por segmento, extensões calculadas da interseção com a malha de bairros do IBGE. Partes sem classificação aparecem com município nulo.
- `GET /traffic/current?view=scenarios` lista inventários, provedores, períodos, corredores, bairros com sensores e contagens esperadas. O catálogo descreve a janela prevista mesmo durante a ingestão. Os endpoints temporais informam contagem e cobertura efetivas.
- `GET /analytics/current` aceita filtros opcionais `corridor` e `neighborhood`. Os quatro endpoints temporais aceitam `scenario`, `corridor` e `neighborhood`. Sem cenário, o contrato legado continua usando o inventário piloto. Para `scenario=zona-sul-v1`, envie datas dentro de 10 a 16/12/2026 em Fortaleza, com fim exclusivo.
- Em `POST /routes/compare`, origem e destino são validados no polígono técnico com `NST_NETWORK=zona-sul-v1`. O retorno inclui o ajuste de cada ponto ao nó viário, em metros. As três rotas continuam disponíveis.

Base local: `http://127.0.0.1:8000`. Versão do aplicativo: `0.2.0`. Especificação interativa em `/docs` e JSON em `/openapi.json`. Os exemplos utilizam PowerShell.

## Endpoints

| Método | Caminho | Entrada |
|---|---|---|
| GET | `/` | Metadados do serviço |
| GET | `/health` | Verificação de vida do backend, não de toda infraestrutura |
| GET | `/traffic/current` | Sem parâmetros; observações do último snapshot |
| GET | `/traffic/history` | `start`, `end`; agregação histórica por sensor |
| GET | `/analytics/current` | Sem parâmetros; indicadores por corredor |
| GET | `/analytics/history` | `start`, `end`; indicadores históricos por corredor |
| GET | `/analytics/hourly` | `start`, `end`, `corridor` opcional |
| GET | `/analytics/daily` | `start`, `end`, `corridor` opcional |
| GET | `/analytics/best-period` | `start`, `end`, `corridor` opcional; dias completos |
| GET | `/analytics/weekday-weekend` | `start`, `end`, `corridor` opcional |
| POST | `/routes/compare` | JSON `origin` e `destination` |
| POST | `/agent/chat` | JSON `question` |

## Consultas temporais

Datas ISO 8601 com fuso obrigatório; início inclusivo, fim exclusivo. Os quatro endpoints temporais exigem alinhamento de cinco minutos e no máximo 31 dias. O ranking exige início e fim à meia-noite local (UTC-03:00). Para `corridor`, use um dos cinco identificadores do inventário: `salgado-filho`, `prudente`, `nevaldo-rocha`, `antonio-basilio`, `romualdo-galvao`. A ausência do filtro consulta os sensores de todos os corredores.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/analytics/hourly?start=2026-11-27T00:00:00-03:00&end=2026-12-04T00:00:00-03:00'
Invoke-RestMethod 'http://127.0.0.1:8000/analytics/best-period?start=2026-11-27T00:00:00-03:00&end=2026-12-04T00:00:00-03:00&corridor=nevaldo-rocha'
```

Campos principais: `source`, `synthetic_data`, `timezone`, `start`, `end_exclusive`, `corridor`, `expected_sensors`, `total_observations`, `expected_observations`, `missing_observations`, `coverage_pct`, `coverage_complete`, `total_sensors`, `avg_speed_kph`, `avg_occupancy_pct`, `avg_intensity`, `congested_observations`, `valid_congestion_samples`, `congestion_pct`, `buckets`.

Cada item de `buckets` contém `period` e seus indicadores. O agrupamento horário usa `HH:00` local, o diário usa `AAAA-MM-DD`, e o semanal retorna `weekday` e `weekend`. `null` representa valor indisponível/não aplicável, não zero. Ocupação é a fração sintética da via convertida em percentual. Intensidade é quantidade estimada por intervalo de cinco minutos, não taxa horária. Congestionamento é a proporção de observações com flag booleana verdadeira entre as classificações válidas.

`/analytics/best-period` acrescenta `best_hours`, `worst_hours`, `excluded_hours` e `ranking_criterion`. Preservar empates e informar cobertura. A semana validada apresentou `best_hours = ["22:00"]`, `worst_hours = ["18:00"]`, `excluded_hours = ["09:00"]` para todos os corredores em conjunto.

## Comparar rotas

```powershell
$body = @{origin=@{latitude=-5.820513;longitude=-35.207869};destination=@{latitude=-5.807503;longitude=-35.203107}} | ConvertTo-Json -Depth 4; Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/routes/compare' -ContentType 'application/json' -Body $body
```

O endpoint utiliza o último snapshot do Orion-LD, não o snapshot histórico do demonstrador. Retorna `routes.shortest`, `routes.reference`, `routes.dynamic`, com distâncias em metros, tempos em segundos/minutos, contagem de arestas monitoradas, `monitored_distance_pct`, nós e GeoJSON. `coverage` descreve o grafo inteiro; `route_changed` compara as arestas selecionadas pela referência e dinâmica. `time_saved_s` compara os tempos das duas rotas usando os mesmos pesos dinâmicos. Não confundir a cobertura do grafo com a cobertura do percurso. Origem/destino devem pertencer à região piloto e estar a até 250 m da malha; o mesmo nó não é aceito.

## Consultar o agente

```powershell
$body = @{question='Qual foi o melhor horario historico para trafegar entre 27/11/2026 e 03/12/2026, inclusive?'} | ConvertTo-Json; Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/agent/chat' -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

A pergunta não pode ser vazia e tem limite de 4.000 caracteres. O retorno inclui `provider`, `model`, `question`, `answer`, `synthetic_data`, `finish_reason`, `tool_calls_count`, `successful_tool_calls`, `tools_used`, `tool_history` e `usage`. `finish_reason=length` indica possível truncamento. O histórico permite auditar as fontes e valores usados, mas pode ser volumoso. O agente pode pedir coordenadas ou esclarecimentos. A chave é configurada no servidor, não enviada pelo frontend.

## Erros

| HTTP | Interpretação |
|---|---|
| 422 | Parâmetros ou corpo inválidos |
| 404 | Caminho inexistente entre nós |
| 429 | Cota do provedor atingida |
| 502 | Falha de comunicação com a IA |
| 503 | Serviço, configuração, fonte de dados ou modelo indisponível |
| 504 | Tempo limite excedido |
| 500 | Erro interno não previsto |

Trate falhas e cobertura incompleta explicitamente no frontend. Não apresente tráfego sintético como real. O histórico de 27/11 a 03/12 e o arquivo da demonstração são evidências experimentais, não previsão.

## Contratos consumidos pelo frontend

- `GET /analytics/current` inclui `avg_speed_kph`, `avg_occupancy_pct`, `avg_intensity` e `congestion_pct` globais e por corredor. A intensidade está em veículos estimados por cinco minutos. As médias globais usam observações válidas individuais. O percentual de congestionamento usa classificações booleanas válidas.
- `GET /traffic/current` retorna observações para colorir o mapa e recebe as formas opcionais `?view=segments`, `?view=corridors` e `?view=signals` para os arquivos locais de inventário. A autorização do Keyrock é a mesma para essas consultas.
- `GET /demo/historical-route` serve a evidência acadêmica sintética já publicada no repositório. A comparação do snapshot do Orion-LD usa `POST /routes/compare`.
- O frontend consulta `GET /auth/me` para identificar a sessão e obter o CSRF. `POST /auth/logout` mantém o retorno `session_closed` e `revocation_confirmed`, e também expira os cookies web assinados do Keyrock para a sessão local autenticada. O diagnóstico exige papel `traffic_manager` e decisão `Permit`.
