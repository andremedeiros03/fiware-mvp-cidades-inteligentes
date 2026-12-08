# Natal Smart Traffic

Projeto acadêmico da UFRN/IMD. A Sprint 4 usa a branch `feature/zona-sul-expansion`.

- O React usa o proxy local `/api` para o FastAPI. O Keyrock decide acesso por método e recurso. Mantenha state OAuth, cookies HttpOnly, CSRF, revogação e o diagnóstico restrito a `traffic_manager`.
- Orion-LD fornece o último snapshot do simulador. O CrateDB fornece os agregados históricos por `dateObserved`, em America/Fortaleza. PostgreSQL/Draco e Grafana integram a infraestrutura de persistência e análise existente.
- O inventário geográfico e o GraphML em `geodata/output/` devem corresponder às entidades FIWARE. O agente usa o provedor configurado no backend.
- Preserve o inventário piloto na raiz de `geodata/output/`. A expansão usa `geodata/output/zona-sul-v1/`, identificadores `s4-` e um provedor distinto. Exija confirmação de ambos os bancos por lote e trate tentativas incertas como pendências de conciliação.
- Preserve volumes, arquivos locais de credenciais, a semana histórica e as alterações do usuário. Identifique dados sintéticos em todas as telas.
- Rode `python -m pytest -q tests/`, `npm.cmd --prefix frontend run build` e `npm.cmd --prefix frontend run lint`. Consulte `docs/SPRINT4.md` para o roteiro atual.
