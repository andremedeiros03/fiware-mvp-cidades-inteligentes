# Sprint 4 — Zona Sul de Natal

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
- A única diferença do terceiro lote foi a chave `s4-sensor-osm-505068010-502589094-0` em `dateObserved=1796880000000` (02h20 de Fortaleza em 10/12/2026). A cadeia de notificação não oferece uma garantia comprovada de deduplicação dessa chave. O lote foi preservado sem replay. Antes de retomar, é necessário um mecanismo de idempotência restrito ao cenário expandido ou uma nova janela validada, mantendo os ensaios anteriores disponíveis para auditoria.
- Com o snapshot reduzido real, o roteador retornou as três opções para Candelária–Capim Macio, Lagoa Nova–Ponta Negra e Neópolis–Nova Descoberta. As menores distâncias foram 3,376 km, 8,562 km e 6,224 km.
- As nove consultas SQL do dashboard foram executadas no PostgreSQL para cada um dos dois cenários. O teste do cenário expandido ocorreu antes da ingestão da janela oficial e retornou zero observações no painel de contagem.
- A consulta real da ferramenta horária do agente retornou 108 de 108 observações na primeira hora da janela oficial em Capim Macio. A renderização pelo Gemini ou Groq continua dependente do ambiente de apresentação.
- As verificações automatizadas abrangeram 123 testes Python, build TypeScript/Vite, lint e sintaxe PowerShell. Uma instância isolada do FastAPI respondeu às consultas de cobertura e histórico usando os dados locais e substituição de autorização somente no teste.
- A porta 8000 ainda respondeu com o OpenAPI da Sprint 3 no início da auditoria. Sem configuração local do OAuth e do Gemini ou Groq no processo atual, a validação autenticada de interface e uma resposta ao vivo sobre o novo cenário continuam pendentes.
- Para a banca, apresente primeiro o painel do mapa e alterne as camadas de cobertura, corredores e sensores. Compare dois bairros no roteador e abra o experimento arquivado. No histórico, alterne os cenários e confirme a cobertura de cada um. Peça ao assistente uma análise do cenário expandido e valide o Markdown, a fonte e a indicação de dados sintéticos.
