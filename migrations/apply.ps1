$ErrorActionPreference = "Stop"
$migrationFile = Join-Path $PSScriptRoot "001_initial.sql"
$migrationSql = Get-Content -LiteralPath $migrationFile -Raw

$migrationSql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U proplens -d proplens
if ($LASTEXITCODE -ne 0) {
    throw "Database migration failed with exit code $LASTEXITCODE"
}
