# Sistema de Integração de APIs — Produtos, Pedidos e Gateway

Um exemplo completo de integração entre três APIs em FastAPI, demonstrando autenticação JWT, gerenciamento de produtos, reserva de estoque e criação de pedidos com correlação entre serviços.

## 🏗️ Arquitetura

| API | Porta | Descrição |
|-----|-------|-----------|
| **Gateway** | 8000 | Autenticação e geração de token JWT |
| **Produtos** | 8001 | CRUD de produtos, reserva e consulta de estoque |
| **Pedidos** | 8002 | Criação de pedidos, integração com API de Produtos |

## 🚀 Início rápido

### 1. Instalar dependências

```bash
python -m pip install -r requirements.txt
```

### 2. Iniciar os serviços (3 terminais)

**Terminal 1 — API Gateway (porta 8000):**
```bash
uvicorn api_sistema:app_gateway --port 8000 --reload
```

**Terminal 2 — API de Produtos (porta 8001):**
```bash
uvicorn api_sistema:app_products --port 8001 --reload
```

**Terminal 3 — API de Pedidos (porta 8002):**
```bash
uvicorn api_sistema:app_orders --port 8002 --reload
```

### 3. Fazer login e obter token

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"auy0MplGGaTOhxrl"}'
```

Resposta esperada:
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...",
  "token_type": "bearer"
}
```

Use o `access_token` nos headers das próximas requisições:
```bash
-H "Authorization: Bearer SEU_TOKEN_AQUI"
```

## 📚 Documentação interativa

Acesse os documentos Swagger (OpenAPI) das APIs:

- Gateway: http://localhost:8000/docs
- Produtos: http://localhost:8001/docs
- Pedidos: http://localhost:8002/docs

## 👤 Gerenciamento de usuários

### Usuário padrão (desenvolvimento)

- **Username:** `admin`
- **Senha temporária:** `auy0MplGGaTOhxrl`
- **Email:** `admin@example.com`

### Produção — usando `users.json`

Crie `users.json` baseado em `users.example.json`:

**Opção 1 — Com password (hasheada automaticamente):**
```json
{
  "admin": {
    "password": "sua-senha-segura",
    "email": "admin@example.com",
    "full_name": "Administrador"
  }
}
```

**Opção 2 — Com hashed_password (bcrypt pré-computado):**
```json
{
  "admin": {
    "hashed_password": "$2b$12$A46pSEakAIYTapWBcarV..CwZWbcJFyL14d.KGHgOLhtLSsxGHIeS",
    "email": "admin@example.com",
    "full_name": "Administrador"
  }
}
```

**Gerar um novo hash bcrypt:**
```bash
python -c "from passlib.context import CryptContext; pwd=CryptContext(schemes=['bcrypt']); print(pwd.hash('sua-senha'))"
```

## 🔐 Segurança — Checklist antes de produção

- [ ] Defina `SECRET_KEY` em variável de ambiente (não hardcode)
- [ ] Crie `users.json` com usuários reais
- [ ] Remova a conta `admin` padrão
- [ ] Desabilite `--reload` no uvicorn
- [ ] Use HTTPS com reverse proxy (nginx/Apache)
- [ ] Configure CORS apenas para domínios autorizados
- [ ] Adicione rate limiting e throttling
- [ ] Configure logging/monitoring

### Exemplo de setup com variáveis de ambiente:

```bash
export SECRET_KEY='sua-chave-criptografada-super-secreta'
export PYTHONUNBUFFERED=1
uvicorn api_sistema:app_gateway --port 8000
```

## ⚙️ Detalhes técnicos

- **Framework:** FastAPI 0.100+
- **Autenticação:** JWT (python-jose)
- **Senhas:** bcrypt (passlib[bcrypt])
- **HTTP Async:** httpx
- **Validação:** Pydantic v2
- **Python:** 3.10+
- **Armazenamento:** Em memória (substituir por BD em produção)

## 📝 Estrutura de arquivos

```
API/
├── api_sistema.py          # Código principal (3 apps FastAPI)
├── README.md               # Este arquivo
├── requirements.txt        # Dependências pip
├── users.json              # Usuários (gerado — adicionar ao .gitignore)
└── users.example.json      # Template de exemplo
```

## 🔄 Fluxo típico de uso

1. **Login** → POST `/api/v1/auth/login` (Gateway)
   - Obter JWT token
2. **Listar produtos** → GET `/api/v1/products` (Produtos)
   - Sem autenticação obrigatória
3. **Criar pedido** → POST `/api/v1/orders` (Pedidos)
   - Requer autenticação
   - Integra automaticamente com API de Produtos
   - Valida disponibilidade e reserva estoque

## ⚠️ Observações importantes

- **Dados em memória:** Todos os dados são perdidos ao reiniciar o servidor
- **Para produção:** Configure um banco de dados real (PostgreSQL, MongoDB, etc.)
- **Timestamps:** Todas as datas usam **UTC** para consistência entre serviços
- **Rastreamento:** Cada requisição entre APIs usa `correlation_id` para logs correlacionados
- **Sem persistência de sessão:** Não use tokens em produção sem configurar `SECRET_KEY` forte

## 📞 Troubleshooting

**Erro: "ModuleNotFoundError: No module named 'fastapi'"**
```bash
python -m pip install -r requirements.txt
```

**Erro: "Address already in use"**
- A porta 8000, 8001 ou 8002 já está em uso
- Use portas diferentes: `--port 9000`

**Erro: "Credenciais inválidas"**
- Verifique se `users.json` existe ou use senha padrão: `auy0MplGGaTOhxrl`

**Erro: "Resposta inválida da API de Produtos"**
- Certifique-se de que a API de Produtos está rodando na porta 8001
- Verifique firewall/rede local
