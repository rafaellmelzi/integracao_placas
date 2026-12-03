# Guia de Teste no Windows (WINDOWS_TEST_GUIDE.md)

Este guia destina-se a executores no sistema operacional Windows. Nenhuma instalação local de Python, PostgreSQL ou Node é necessária.

---

## Pré-requisitos Únicos (PASSO 1)

1. Instale o **Git for Windows**: https://git-scm.com/download/win
2. Instale o **Docker Desktop for Windows**: https://www.docker.com/products/docker-desktop/

---

## Execução em 3 Passos (PASSO 2)

Abra o **PowerShell** ou **Prompt de Comando (cmd)** e execute:

```powershell
# 1. Clonar ou acessar a pasta do projeto
cd C:\caminho\para\o\projeto

# 2. Criar arquivo .env a partir do modelo
copy .env.example .env

# 3. Subir todos os serviços via Docker Compose (o build é necessário na primeira vez)
docker compose up -d --build
```

O Postgres publicado em `localhost:5432` usa o usuário `autoparts_user`, a senha `autoparts_password` e o banco `autoparts_db`. Essa senha é a mesma do `.env.example` e do `docker-compose.yml`. Dentro da rede do Compose o host do banco é `db`; a partir do Windows o host é `localhost`.

O serviço `api` aplica as migrações Alembic e o seed de demonstração ao iniciar. Não é preciso rodar migration manualmente neste caminho.

---

## Verificando os Serviços (PASSO 3)

Após subir o Docker, acesse no seu navegador:

- **Painel Administrativo:** http://localhost:8000/admin
- **Swagger UI (Documentação Interativa):** http://localhost:8000/docs
- **Status do Sistema (Healthcheck):** http://localhost:8000/health

---

## Como Configurar uma API Key Real de Placa

Para testar uma placa real de produção:

1. Abra o arquivo `.env` em um editor de texto (ex: Bloco de Notas).
2. Altere:
   ```env
   APP_ENV=production
   VEHICLE_PROVIDER=APIPLACA
   VEHICLE_API_KEY=SUA_CHAVE_OBTIDA_NO_PROVEDOR
   ```
   Para a FipePlaca use `VEHICLE_PROVIDER=FIPEPLACA` e `FIPEPLACA_API_KEY`. O nome do provedor também é aceito em minúsculas.
3. Recrie os containers para reler o `.env`. `docker compose restart` não recarrega `env_file`:
   ```powershell
   docker compose up -d --force-recreate
   ```
