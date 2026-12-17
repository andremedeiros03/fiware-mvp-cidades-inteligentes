# Sprint 4 — Zona Sul de Natal

## Gravação da reposição no Grafana

Entre no Grafana e abra o painel **Natal Smart Traffic — reposição (dados sintéticos)**, na pasta FIWARE. Use o link **Zona Sul de Natal** no topo para aplicar o intervalo histórico da expansão. Mostre os indicadores, o mapa de sensores e semáforos e o último instante persistido no intervalo. Selecione um corredor para mostrar como o filtro afeta os sensores e as medições. Os semáforos representam o inventário do cenário inteiro.

Mostre os quatro gráficos temporais, o resumo por corredor, o perfil por hora e a comparação entre dias úteis e fim de semana. O link **Região piloto** troca o inventário e abre o intervalo do piloto. Na seção histórica de rotas, apresente os 54,53 segundos de economia no caso registrado. No painel **Rotas, assistente e diagnóstico**, entre com Keyrock para calcular uma rota a partir de duas coordenadas, enviar uma pergunta ao assistente e demonstrar o diagnóstico com uma conta `traffic_manager`. O assistente usa o provedor e a chave configurados no backend.

### Executar pelo terminal PowerShell do VS Code

Na raiz do projeto, preencha `.env.backend` a partir de `.env.backend.example`, mantendo os valores existentes. Use o Client ID e o Client Secret da aplicação Keyrock e a chave do provedor LLM selecionado. Encerre uma instância anterior do Uvicorn no terminal em que ela foi iniciada antes de subir o backend com a nova revisão.

```powershell
if (!(Test-Path .env.backend)) { Copy-Item .env.backend.example .env.backend }
code .env.backend
docker compose --env-file .env.keyrock -f docker-compose.keyrock.yml up -d --no-recreate
docker compose up -d --no-recreate
docker compose up -d --no-deps grafana
.\.venv-sprint1\Scripts\python.exe -m uvicorn backend.main:app --env-file .env.backend --host 127.0.0.1 --port 8000 --no-access-log
```

Use `localhost` para abrir o Grafana e entrar no Keyrock. O Compose carrega o plugin local `natal-workbench-panel` pelo identificador específico. Confirme que o login do Grafana já funciona e que a configuração de OAuth usa o callback `http://localhost:8000/auth/callback`. O painel chama a API diretamente na porta 8000. [Painel da reposição](http://localhost:3000/d/natal-reposicao)

Na entrega individual, envie os slides, o link do repositório e o vídeo. Identifique como sintéticos os dados demonstrados. [Painel da reposição](http://localhost:3000/d/natal-reposicao)

## Arquitetura e proteção do piloto

O React acessa o FastAPI pelo proxy Vite. O Keyrock continua decidindo acesso aos recursos existentes. Orion-LD recebe a telemetria MQTT autenticada via IoT Agent e notifica QuantumLeap e Draco. O CrateDB fornece as séries da API e o PostgreSQL alimenta o Grafana. As ferramentas do Gemini e do Groq reutilizam os serviços do backend.

O checkpoint local da Sprint 3 é `4d8009e`. O backup em `geodata/output/sprint3-backup/` inclui o GraphML, inventários, GeoJSON e a evidência histórica. O grafo original tem SHA-256 `1779e2c7ed713a54a254c4b393cbbf5112b7ccd16e786f74aa77f58d2bad0b72`. A evidência original mantém a economia de 54,53 s e a redução aproximada de 37,8%.

## Base geográfica e inventário

O limite administrativo é a união dos sete bairros da R.A. Sul na Malha de Bairros do Censo 2022, código de subdistrito `24081020507`. A malha contém Lagoa Nova, Candelária, Capim Macio, Neópolis, Nova Descoberta, Pitimbu e Ponta Negra. As geometrias foram convertidas de SIRGAS 2000 para WGS 84. [IBGE, malha de bairros do RN](https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_de_setores_censitarios__divisoes_intramunicipais/censo_2022/bairros/gpkg/UF/RN/)

A área técnica combina a Zona Sul com o recorte piloto e adiciona 350 m em projeção UTM 25S. Isso mantém os cinco corredores de origem e dá margem aos acessos próximos da divisa. Há sensores em áreas adjacentes, como no eixo Abel Cabral. A extração usou os extratos da API OpenStreetMap depois de falhas nos servidores Overpass. O OSMnx preservou a direção das vias, simplificou o grafo e reteve a maior componente fortemente conectada. O recorte técnico delimita a seleção de coordenadas. A presença de uma área dentro do recorte não significa que todos os pontos estejam próximos de uma via. O backend rejeita pontos a mais de 250 m da malha. [OpenStreetMap, dados e atribuição](https://www.openstreetmap.org/copyright)

| Indicador | Piloto | Zona Sul v1 |
| --- | ---: | ---: |
| Corredores | 5 | 15 |
| Sensores | 15 | 75 |
| Semáforos virtuais | 10 | 60 |
| Nós | 2.687 | 11.899 |
| Arestas direcionadas | 6.127 | 26.857 |
| Extensão direcionada | — | 1.714,980 km |
| Extensão instrumentada | — | 11,794 km |
| Cobertura por extensão | — | 0,6877% |

Os cinco corredores preservados são Salgado Filho, Prudente de Morais, Nevaldo Rocha, Antônio Basílio e Romualdo Galvão. Foram adicionados Roberto Freire, Ayrton Senna, Jaguarari, Capitão-Mor Gouveia, Omar O’Grady, Rota do Sol, Praia de Ponta Negra, dos Pinheirais, Industrial João Motta e Abel Cabral. Integração e BR-101 Sul não renderam seleção independente pelos nomes do extrato. A BR-101 apresenta sobreposição de nomenclatura com o eixo Salgado Filho, e o inventário evita contar novamente as mesmas arestas. Industrial João Motta e Abel Cabral completam a rede com eixos conectados.

Cada corredor tem cinco sensores. A seleção começa por extensão e espalha os demais pontos maximizando a distância aos pontos já escolhidos. Em pares recíprocos do mesmo trecho OSM, apenas uma direção é instrumentada. A extensão de referência soma todas as arestas direcionadas para medir a parcela do grafo que recebe pesos observados. Os semáforos são dispositivos virtuais com nós únicos, associados a segmentos monitorados e com plano inicial `normal`. Foram escolhidos cinco nós com marcação de semáforo no OSM e 55 cruzamentos de simulação.

## Cenários e simulação

| ID | Janela de referência em Fortaleza | Provedor | Observações esperadas |
| --- | --- | --- | ---: |
| `piloto-v1` | 27/11 a 03/12/2026 | `simulador-sprint1` | 30.240 |
| `zona-sul-v1` | 10 a 16/12/2026 | `simulador-zona-sul-v1` | 151.200 |

Os dados da expansão usam identificadores `s4-`. A série é gerada a cada cinco minutos, com semente fixa. Cada lote é validado pela igualdade dos pares sensor e `dateObserved` em ambos os bancos. A retomada ignora passos integralmente confirmados. O diário local reserva cada passo antes da primeira publicação. Passos parciais, divergentes ou de resultado incerto ficam bloqueados para reenvio, pois a cadeia de notificação não comprovou deduplicação ponta a ponta. Os ensaios anteriores com divergência foram preservados em 8 e 9 de dezembro, fora da janela oficial.

## Reprodução local

1. Baixe `RN_bairros_CD2022.gpkg` da fonte oficial para `geodata/output/`. Gere a expansão com `python -m geodata.expand_south --osm-tiles`. O comando reaproveita os extratos em cache. O parâmetro `--graph` permite partir de GraphML existente.
2. Execute `python -m sprint1.provision --inventory geodata/output/zona-sul-v1`. Registros já existentes da expansão são preservados. O provisionador acrescenta planos ausentes aos semáforos da expansão sem redefinir o plano já configurado.
3. Com as variáveis MQTT locais configuradas, execute `python -m sprint1.expand_simulation --smoke --window 1 --spacing 0.15`. O cenário completo exige o recibo do teste reduzido. O comando da semana é `python -u -m sprint1.expand_simulation --window 1 --spacing 0.15 --batch-steps 12`.
4. Com os dois inventários locais disponíveis, gere o dashboard de cenários com `python -m grafana.generate_scenarios`. O painel original fica disponível.
5. Preencha `.env.backend` conforme `.env.backend.example`, selecione `NST_NETWORK=zona-sul-v1` e execute `.\iniciar_projeto.ps1`. O script reaproveita valores já configurados no processo, verifica portas e serviços e solicita valores ausentes por entrada segura no terminal.

Use `.\iniciar_projeto.ps1 -NonInteractive` para falhar com uma mensagem quando faltarem credenciais. O inicializador preserva processos que já ocupam as portas e cuja origem não pode verificar. Antes da homologação, encerre o FastAPI anterior no terminal em que ele foi iniciado e execute a revisão nova com as variáveis da aplicação.

## Evidências e roteiro

- O piloto permaneceu reproduzível. O CrateDB retornou 30.237 de 30.240 observações esperadas, cobertura de 99,9901%. O PostgreSQL retornou 30.240.
- A bateria reduzida concluída com cadência de 150 ms por publicação persistiu **150 chaves distintas em cada banco** e sincronizou 75 entidades no Orion-LD em 26,1 s.
- A publicação da semana iniciou após o teste reduzido. Os dois primeiros lotes confirmaram **1.800 chaves iguais nos dois bancos**. O terceiro lote, de 02h a 03h de 10/12/2026 no relógio do cenário, parou após as verificações repetidas mostrarem 899 chaves no CrateDB e 900 no PostgreSQL. O total da janela oficial ficou em **2.699 no CrateDB e 2.700 no PostgreSQL**. A meta é 151.200 em cada banco e o recibo final ainda não foi emitido.
- A única diferença do terceiro lote foi a chave `s4-sensor-osm-505068010-502589094-0` em `dateObserved=1796880000000` (02h20 de Fortaleza em 10/12/2026). A cadeia de notificação não oferece uma garantia comprovada de deduplicação dessa chave. O lote foi preservado. A retomada segura dos passos inéditos está descrita abaixo.
- Com o snapshot reduzido real, o roteador retornou as três opções para Candelária–Capim Macio, Lagoa Nova–Ponta Negra e Neópolis–Nova Descoberta. As menores distâncias foram 3,376 km, 8,562 km e 6,224 km.
- As nove consultas SQL do dashboard foram executadas no PostgreSQL para cada um dos dois cenários. O teste do cenário expandido ocorreu antes da ingestão da janela oficial e retornou zero observações no painel de contagem.
- A consulta real da ferramenta horária do agente retornou 108 de 108 observações na primeira hora da janela oficial em Capim Macio. A renderização pelo Gemini ou Groq continua dependente do ambiente de apresentação.
- As verificações automatizadas abrangeram 123 testes Python, build TypeScript/Vite, lint e sintaxe PowerShell. Uma instância isolada do FastAPI respondeu às consultas de cobertura e histórico usando os dados locais e substituição de autorização somente no teste.
- A porta 8000 ainda respondeu com o OpenAPI da Sprint 3 no início da auditoria. Sem configuração local do OAuth e do Gemini ou Groq no processo atual, a validação autenticada de interface e uma resposta ao vivo sobre o novo cenário continuam pendentes.
- Para a banca, apresente primeiro o painel do mapa e alterne as camadas de cobertura, corredores e sensores. Compare dois bairros no roteador e abra o experimento arquivado. No histórico, alterne os cenários e confirme a cobertura de cada um. Peça ao assistente uma análise do cenário expandido e valide o Markdown, a fonte e a indicação de dados sintéticos.

## Finalização e resiliência

Os logs do IoT Agent e do Draco registraram a chave ausente de 02h20. O registro do Draco apareceu às 03h41min28s UTC no relógio do host. Os logs de QuantumLeap, Orion-LD e Mosquitto da janela consultada não mostraram uma falha atribuível à chave. As assinaturas de persistência estavam ativas. No CrateDB, os dois vizinhos de cinco minutos existem com `time_index = dateObserved`. A evidência confirma a divergência, sem localizar de forma conclusiva a etapa em que ocorreu.

O simulador reserva os passos imediatamente antes de publicar, compara as chaves de cada banco e guarda checkpoints JSON por lote em `geodata/output/zona-sul-v1/checkpoints/official/`. O conjunto de chaves inclui cenário, sensor e epoch de `dateObserved`. Passos com qualquer registro ou marca de tentativa são preservados. A espera por persistência reconsulta os bancos com backoff de 1, 2, 4, 8, 15 e 20 segundos. Duplicatas, chaves inesperadas, perda acima de 2% com tolerância mínima de duas chaves ou três lotes novos degradados consecutivos interrompem a publicação para diagnóstico. Uma lacuna pontual não impede passos inéditos. A operação não repete notificações incertas.

O comando `python -m sprint1.expand_simulation --verify-only --until-step 48 --batch-steps 12` é somente leitura. Ele retorna cobertura global, por sensor e corredor, duplicatas e chaves ausentes no prefixo solicitado. Omita `--until-step` para auditar os 2.016 passos da semana, inclusive aqueles ainda sem dados. A execução completa usa `python -u -m sprint1.expand_simulation --batch-steps 12 --window 1 --spacing 0.15`. A janela de 10 a 16/12 usa exclusivamente datas sintéticas.

| Evidência da retomada | Resultado |
| --- | --- |
| Dois instantes novos da prova reduzida | 150 registros novos em cada banco |
| Prefixo auditado de 48 instantes (3.600 chaves) | CrateDB 3.599 e PostgreSQL 3.600. Zero duplicatas. Cobertura de 99,972222% e 100%, respectivamente |
| Lacuna anterior | Única diferença nesse prefixo, preservada e identificada por chave |
| Auditoria posterior de 60 instantes, até 05h de 10/12 | CrateDB 4.498 e PostgreSQL 4.500 chaves distintas. Zero duplicatas. Cobertura de 99,955556% e 100% nesse prefixo, após 316,21 s da execução de retomada |
| Semana integral | Execução retomada. A meta permanece 151.200 chaves em cada banco |

O segundo desvio no CrateDB aparece no sensor `s4-sensor-osm-7217581270-11399986034-0`, corredor Roberto Freire. O primeiro pertence ao corredor Praia de Ponta Negra. No prefixo auditado, cada sensor afetado tem 59 de 60 observações e cada corredor afetado tem 299 de 300. Os demais sensores e corredores atingiram a cobertura integral no prefixo, assim como todo o PostgreSQL. O arquivo local `official-audit-latest.json` registra as chaves e o detalhamento por sensor e corredor.

### Jurisdição e ambiente

A auditoria `python -m geodata.jurisdiction_audit` compara cada trecho instrumentado com os bairros do IBGE e exporta as porções municipais para os popups do mapa. Os cinco trechos instrumentados da Avenida Abel Cabral estão em Nova Parnamirim, município de Parnamirim, e somam **554,37 m** na projeção UTM. Entram como extensão técnica, fora dos sete bairros administrativos de Natal. No conjunto dos segmentos, a interseção em UTM atribuiu 10.539,97 m a Natal e 678,55 m a Parnamirim. Outros 543,79 m ficaram sem classificação na malha de bairros usada. A cifra de **0,6877%** usa as extensões direcionadas do grafo OSM, em vez de áreas de polígonos ou das medições UTM de jurisdição.

O inicializador compara a versão `0.4.0` e o inventário do FastAPI e pode substituir um processo antigo somente após identificar o ouvinte do projeto e validar as configurações necessárias. O modo `-NonInteractive` preservou os processos existentes ao detectar a ausência de `KEYROCK_CLIENT_ID`, `KEYROCK_CLIENT_SECRET` e `GEMINI_API_KEY`. Uma instância isolada da Sprint 4 respondeu em 8001 com `zona-sul-v1`, apresentou o artefato de demonstração e rejeitou chamadas anônimas de cobertura e diagnóstico. A porta 8000 ainda atende a versão 0.2.0.

Antes da apresentação, reinicie com o perfil local, confirme o retorno de `/api/health` com a revisão 0.4.0 e repita a troca entre cidadão e gestor no navegador. No histórico expandido, mostre as chaves e a cobertura apuradas e identifique a classificação parcial se houver lacunas. Ainda faltam o ensaio autenticado no navegador, uma resposta ao vivo do Gemini para a janela expandida e a confirmação final da ingestão.

Na finalização, 125 testes Python, build e lint passaram. O teste isolado com os serviços locais verificou 75 sensores e 15 corredores no Orion-LD, camadas do mapa, coordenada externa rejeitada com 422, filtro combinado de bairro e corredor pela ferramenta do agente e o histórico piloto com 30.237 observações. As nove consultas SQL do Grafana passaram novamente para cada cenário. A conexão de automação do navegador esteve indisponível.

## Banca de 08/12/2026

Se o Orion-LD estiver entre dois instantes da simulação, o assistente tenta até três consultas. Persistindo a dessincronização, usa o último instante completo do inventário ativo no CrateDB e informa a origem histórica e o horário simulado em Fortaleza. A análise usa somente observações do mesmo instante. Os pesos do roteamento dinâmico continuam condicionados à sincronização do Orion-LD.

Para recarregar a correção quando a porta 8000 já serve uma revisão 0.4.0, use `.\iniciar_projeto.ps1 -RestartBackend` no mesmo ambiente que contém as credenciais. O inicializador verifica o processo e as configurações antes de substituí-lo.

### Preparação fora dos seis minutos

Com a projeção desligada, execute no PowerShell:

```powershell
Set-Location 'C:\Users\medei\Desktop\fiware-semaforos'; $env:NST_NETWORK='zona-sul-v1'; $env:LLM_PROVIDER='gemini'; .\iniciar_projeto.ps1
```

O inicializador solicita os valores ausentes de `KEYROCK_CLIENT_ID`, `KEYROCK_CLIENT_SECRET` e `GEMINI_API_KEY`, um por vez, em campos sem eco. Use o ID e o segredo da aplicação OAuth existente no Keyrock e a chave Gemini do ambiente de demonstração. O comando usa as credenciais para o processo local, sem gravá-las em um arquivo. O callback esperado da aplicação Keyrock é `http://localhost:8000/auth/callback`. Se o perfil estiver em `.env.backend`, o mesmo inicializador reaproveita suas configurações.

Anote os PIDs da simulação antes e compare depois da inicialização. A substituição atua no ouvinte verificado da porta 8000. O simulador é outro processo e publica diretamente no Mosquitto. As leituras de integridade vão diretamente aos bancos.

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match '-m sprint1\.expand_simulation\b' } | Select-Object ProcessId,CreationDate; Get-Content .\geodata\output\zona-sul-v1\official-resume.log -Tail 2
Invoke-RestMethod 'http://localhost:5173/api/health' | Select-Object status,version,inventory_version
```

O estado esperado é `ok`, `0.4.0`, `zona-sul-v1` e a mesma identificação do simulador. Prepare as duas contas Keyrock e a aba autenticada do Grafana. Se o script não reconhecer o processo antigo ou se a verificação de saúde falhar, preserve a simulação e use as evidências locais do roteiro. Evite reiniciar o Compose durante a apresentação.

### Roteiro de seis minutos

| Tempo | Ação | Resultado esperado e alternativa |
| --- | --- | --- |
| 00:00–00:40 | Versão e acesso anônimo. Rode a consulta sem sessão e mostre o painel como cidadão. | `401` no comando; painel com 75 sensores e 15 corredores após o login. Se o Keyrock falhar, mostre somente o `401` e o teste automatizado já aprovado. |
| 00:40–01:40 | Execute o ensaio MQTT abaixo. | Uma chave, QoS 1 confirmado, Orion verdadeiro e uma linha em cada banco, com os mesmos valores. Se a confirmação ao vivo falhar, mostre o recibo verificado do ensaio anterior e identifique sua data. |
| 01:40–02:40 | Abra o mapa, alterne as camadas e mostre uma rota. | Sete bairros, limite técnico separado da região administrativa e 60 semáforos virtuais. Durante uma escrita, a rota dinâmica pode encontrar um snapshot ainda em atualização. Nesse caso, abra o experimento histórico arquivado. |
| 02:40–03:30 | Mostre o Grafana no intervalo fixo de 00h a 01h em Fortaleza. | Seletor no cenário expandido e contagem de 900. Se o Grafana estiver indisponível, mostre a referência consultada diretamente dos bancos. |
| 03:30–04:40 | Faça a pergunta ao Gemini. | Confira as contagens e a cobertura na tabela abaixo. Se a resposta demorar, mostre a referência local e informe que o provedor não respondeu neste ensaio. |
| 04:40–06:00 | Abra o diagnóstico como cidadão, saia e entre como gestor. | `403` para cidadão e `200` para gestor. Use a mesma janela com a sessão Keyrock. Se a troca falhar, registre que o teste ao vivo ficou pendente e mostre a suíte automatizada. |

Comandos da apresentação, cada um em uma única linha:

```powershell
curl.exe -sS -o NUL -w 'HTTP %{http_code}' http://localhost:5173/api/analytics/current
Start-Process 'http://localhost:5173/'
Get-Content .env.mqtt-simulator | ForEach-Object { $k,$v=$_ -split '=',2; if($k -in @('MQTT_USERNAME','MQTT_PASSWORD')){[Environment]::SetEnvironmentVariable($k,$v,'Process')} }; $env:CRATE_URL='http://127.0.0.1:4200'; $env:ORION_URL='http://127.0.0.1:1026'; $env:IOTA_URL='http://127.0.0.1:4041'; .\.venv-sprint1\Scripts\python.exe -m sprint1.demo_banca
Start-Process 'http://localhost:5173/mapa'
Start-Process 'http://localhost:3000/d/natal-scenarios?from=1796871600000&to=1796875199999&var-scenario=simulador-zona-sul-v1'
Start-Process 'http://localhost:5173/api/admin/diagnostics'
```

Abra o diagnóstico na janela em que a conta está autenticada. Use a aba Rede do navegador para observar o código HTTP, sem projetar cookies, cabeçalhos ou a resposta de `/auth/me`. A checagem do Grafana usa uma janela histórica fixa e evita as horas ainda em publicação.

Alternativas verificáveis:

```powershell
$env:CRATE_URL='http://127.0.0.1:4200'; $env:ORION_URL='http://127.0.0.1:1026'; .\.venv-sprint1\Scripts\python.exe -m sprint1.demo_banca --check
Get-Content .\geodata\output\zona-sul-v1\banca-prova-verificada.json
Get-Content .\geodata\output\zona-sul-v1\banca-referencia-gemini.json
Invoke-RestMethod 'http://localhost:8000/demo/historical-route' | Select-Object time_saved_s,analysis_type
python -m pytest -q tests/test_security_service.py
```

Pergunta ao Gemini: **“No cenário sintético zona-sul-v1, compare 00h–01h e 02h–03h de 10/12/2026 em America/Fortaleza. Para cada intervalo, informe observações registradas no CrateDB, esperadas, ausentes e cobertura. Identifique o intervalo com lacuna e deixe claro que os horários são sintéticos.”**

| Intervalo em Fortaleza | Esperadas | CrateDB | Ausentes | Cobertura do CrateDB | PostgreSQL |
| --- | ---: | ---: | ---: | ---: | ---: |
| 00h–01h | 900 | 900 | 0 | 100% | 900 |
| 02h–03h | 900 | 899 | 1 | 99,8889% | 900 |

### Evidência obtida no ensaio

- A publicação autenticada do ensaio confirmou QoS 1 para `banca-s4-29038a1a0da9`, em `2026-12-08T11:42:25Z`. Orion-LD, CrateDB e PostgreSQL confirmaram a mesma chave com **32 km/h, intensidade 21 e ocupação 18%**. Cada banco retornou uma linha. O dispositivo e o provedor `demo-banca-sprint4` são exclusivos do ensaio e ficam fora das seleções oficiais. A opção `--check` confirmou o mesmo recibo sem nova publicação.
- Na checagem após o ensaio, a simulação oficial estava ativa. O checkpoint até 17h no relógio sintético registrava 15.298 chaves no CrateDB e 15.300 no PostgreSQL. As duas lacunas conhecidas permaneceram contabilizadas.
- O frontend respondeu HTTP 200, e as chamadas anônimas de analytics e diagnóstico retornaram 401 pelo proxy. Os 21 testes automatizados de segurança passaram. A porta 8000 ainda servia 0.2.0. O endereço do Grafana respondeu com redirecionamento para login e o serviço respondeu HTTP 200 no health. A consulta exata do painel Grafana para a janela da banca retornou 900 no PostgreSQL. A janela de automação do navegador ficou indisponível e a sessão com a revisão 0.4.0 e Gemini ainda depende das credenciais. A visita autenticada às telas não foi homologada neste ensaio.
