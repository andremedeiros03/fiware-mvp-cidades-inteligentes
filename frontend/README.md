# Natal Smart Traffic · Frontend

Interface React para monitoramento acadêmico de tráfego sintético. Requer FastAPI em `127.0.0.1:8000` e Keyrock em `localhost:3005`.

Na raiz do repositório, execute cada comando no PowerShell.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
```

O Vite atende em `http://localhost:5173` e encaminha `/api` ao FastAPI. Para a versão compilada, encerre o servidor de desenvolvimento e use `npm.cmd --prefix frontend run preview`. Ambos usam a mesma porta e o mesmo proxy para o callback OAuth local.

A configuração do backend e o roteiro estão no [README do projeto](../README.md) e na [Sprint 3](../docs/SPRINT3.md).
