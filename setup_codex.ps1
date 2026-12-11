param(
    [string]$ServerName = "overleaf"
)

if (-not (Test-Path -LiteralPath ".\.env")) {
    throw "Arquivo .env não encontrado. Copie .env.example para .env e preencha as credenciais."
}

codex mcp add $ServerName -- uv run --env-file .env python -m overleaf_mcp
