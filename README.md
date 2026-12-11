# Overleaf MCP

Servidor MCP local para o Overleaf Community Edition, com ferramentas para
projetos, documentos, arquivos e compilação LaTeX.

## Configuração

1. Instale o [uv](https://docs.astral.sh/uv/).
2. Copie `.env.example` para `.env` e preencha as credenciais do seu Overleaf.
3. Confirme que os containers do Overleaf e do MongoDB estão acessíveis pelo Docker.

O `.env` fica fora do Git. O comando do MCP usa `uv --env-file .env`, portanto as
credenciais são carregadas apenas no processo local do servidor.

## Adicionar ao Codex

No PowerShell, a partir da raiz deste repositório:

```powershell
./setup_codex.ps1
```

Ou execute diretamente:

```powershell
codex mcp add overleaf -- uv run --env-file .env python -m overleaf_mcp
```

Depois, use `codex mcp list` ou `/mcp` no Codex para confirmar a conexão.

## Execução manual

```text
uv run --env-file .env python -m overleaf_mcp
```

O servidor usa transporte stdio e fica aguardando mensagens MCP quando executado
diretamente.
