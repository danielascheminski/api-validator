# ==================== DEPENDÊNCIAS ====================
import os
import logging

from fastapi import FastAPI, HTTPException, Depends, status, Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, validator, EmailStr
from typing import List, Optional, Dict
import json
from pathlib import Path
from datetime import datetime, timedelta
from jose import JWTError, jwt
from passlib.context import CryptContext
import httpx
import uuid
import asyncio
from enum import Enum

# ==================== CONFIGURAÇÕES ====================

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

# logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# ==================== MODELS PYDANTIC ====================

class ProductCategory(str, Enum):
    ELETRONICOS = "eletronicos"
    LIVROS = "livros"
    ROUPAS = "roupas"
    ALIMENTOS = "alimentos"

class ProductBase(BaseModel):
    name: str = Field(..., min_length=3, max_length=100, description="Nome do produto")
    description: Optional[str] = Field(None, max_length=500, description="Descrição do produto")
    price: float = Field(..., gt=0, description="Preço deve ser maior que zero")
    stock_quantity: int = Field(..., ge=0, description="Quantidade em estoque")
    category: ProductCategory
    active: bool = Field(default=True)

    @validator('price')
    def validate_price(cls, v):
        if v > 1000000:
            raise ValueError('Preço não pode exceder R$ 1.000.000,00')
        return round(v, 2)

    class Config:
        json_schema_extra = {
            "example": {
                "name": "Notebook Dell Inspiron",
                "description": "Notebook com 16GB RAM e SSD 512GB",
                "price": 3500.00,
                "stock_quantity": 10,
                "category": "eletronicos",
                "active": True
            }
        }

class Product(ProductBase):
    id: str
    created_at: datetime
    updated_at: datetime

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=3, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    price: Optional[float] = Field(None, gt=0)
    stock_quantity: Optional[int] = Field(None, ge=0)
    category: Optional[ProductCategory]
    active: Optional[bool]

class OrderItem(BaseModel):
    product_id: str
    quantity: int = Field(..., gt=0, description="Quantidade deve ser maior que zero")
    unit_price: float = Field(..., gt=0)

    @validator('quantity')
    def validate_quantity(cls, v):
        if v > 1000:
            raise ValueError('Quantidade não pode exceder 1000 unidades')
        return v

class OrderStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"

class OrderBase(BaseModel):
    customer_id: str
    customer_name: str = Field(..., min_length=3, max_length=100)
    customer_email: EmailStr
    items: List[OrderItem] = Field(..., min_items=1)
    shipping_address: str = Field(..., min_length=10, max_length=200)

    @validator('items')
    def validate_items(cls, v):
        if len(v) > 50:
            raise ValueError('Pedido não pode ter mais de 50 itens')
        return v

    class Config:
        json_schema_extra = {
            "example": {
                "customer_id": "cust-123",
                "customer_name": "João Silva",
                "customer_email": "joao@email.com",
                "items": [
                    {
                        "product_id": "prod-001",
                        "quantity": 2,
                        "unit_price": 3500.00
                    }
                ],
                "shipping_address": "Rua das Flores, 123 - Cuiabá/MT"
            }
        }

class Order(OrderBase):
    id: str
    status: OrderStatus
    total_amount: float
    created_at: datetime
    updated_at: datetime
    correlation_id: str

class OrderCreate(OrderBase):
    pass

class User(BaseModel):
    username: str
    email: EmailStr
    full_name: str

class UserInDB(User):
    hashed_password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str

# ==================== BANCO DE DADOS (SIMULADO) ====================

products_db: Dict[str, Product] = {}
orders_db: Dict[str, Order] = {}


def _load_users_from_file() -> Dict[str, UserInDB]:
    users: Dict[str, UserInDB] = {}
    users_file = Path(__file__).parent / "users.json"
    if not users_file.exists():
        return users

    try:
        raw = users_file.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as e:
        logger.error(f"Falha ao ler users.json: {e}")
        return users

    # suportar lista ou dicionário
    if isinstance(data, list):
        for u in data:
            if not isinstance(u, dict):
                continue
            username = u.get("username")
            if not username:
                continue
            if "hashed_password" in u:
                hp = u["hashed_password"]
            elif "password" in u:
                hp = pwd_context.hash(u["password"])
            else:
                logger.warning(f"Usuário {username} ignorado: sem senha")
                continue
            users[username] = UserInDB(
                username=username,
                email=u.get("email", ""),
                full_name=u.get("full_name", ""),
                hashed_password=hp,
            )
    elif isinstance(data, dict):
        for username, u in data.items():
            if not isinstance(u, dict):
                continue
            if "hashed_password" in u:
                hp = u["hashed_password"]
            elif "password" in u:
                hp = pwd_context.hash(u["password"])
            else:
                logger.warning(f"Usuário {username} ignorado: sem senha")
                continue
            users[username] = UserInDB(
                username=username,
                email=u.get("email", ""),
                full_name=u.get("full_name", ""),
                hashed_password=hp,
            )

    return users


def _default_admin() -> Dict[str, UserInDB]:
    logger.warning("Nenhum arquivo users.json encontrado. Usando conta 'admin' padrão para desenvolvimento.")
    return {
        "admin": UserInDB(
            username="admin",
            email="admin@sistema.com",
            full_name="Administrador",
            hashed_password=pwd_context.hash("admin123"),
        )
    }


users_db: Dict[str, UserInDB] = _load_users_from_file() or _default_admin()

# Dados iniciais de produtos
def init_products():
    initial_products = [
        {
            "name": "Notebook Dell Inspiron 15",
            "description": "Intel Core i7, 16GB RAM, SSD 512GB",
            "price": 4299.90,
            "stock_quantity": 15,
            "category": "eletronicos"
        },
        {
            "name": "Mouse Logitech MX Master",
            "description": "Mouse wireless ergonômico",
            "price": 449.00,
            "stock_quantity": 50,
            "category": "eletronicos"
        },
        {
            "name": "Clean Code - Robert Martin",
            "description": "Livro sobre código limpo",
            "price": 89.90,
            "stock_quantity": 30,
            "category": "livros"
        }
    ]
    
    for prod_data in initial_products:
        product = Product(
            id=f"prod-{str(uuid.uuid4())[:8]}",
            **prod_data,
            active=True,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        products_db[product.id] = product

# ==================== AUTENTICAÇÃO ====================

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais inválidas",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
        token_data = TokenData(username=username)
    except JWTError:
        raise credentials_exception
    
    user = users_db.get(token_data.username)
    if user is None:
        raise credentials_exception
    return user

# ==================== API DE PRODUTOS ====================

app_products = FastAPI(title="API de Produtos", description="API para gerenciamento de produtos", version="1.0.0")

@app_products.on_event("startup")
async def startup_products():
    init_products()
    logger.info("API de Produtos iniciada")
    logger.info(f"{len(products_db)} produtos carregados")

@app_products.post("/api/v1/products", response_model=Product, status_code=status.HTTP_201_CREATED)
async def create_product(
    product: ProductCreate,
    current_user: User = Depends(get_current_user)
):
    """Cria um novo produto"""
    product_id = f"prod-{str(uuid.uuid4())[:8]}"
    new_product = Product(
        id=product_id,
        **product.model_dump(),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )
    products_db[product_id] = new_product
    return new_product

@app_products.get("/api/v1/products", response_model=List[Product])
async def list_products(
    category: Optional[ProductCategory] = None,
    active: bool = True,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None
):
    """Lista produtos com filtros opcionais"""
    filtered_products = list(products_db.values())
    
    if category:
        filtered_products = [p for p in filtered_products if p.category == category]
    
    filtered_products = [p for p in filtered_products if p.active == active]
    
    if min_price:
        filtered_products = [p for p in filtered_products if p.price >= min_price]
    
    if max_price:
        filtered_products = [p for p in filtered_products if p.price <= max_price]
    
    return filtered_products

@app_products.get("/api/v1/products/{product_id}", response_model=Product)
async def get_product(product_id: str):
    """Obtém um produto específico"""
    if product_id not in products_db:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    return products_db[product_id]

@app_products.put("/api/v1/products/{product_id}", response_model=Product)
async def update_product(
    product_id: str,
    product_update: ProductUpdate,
    current_user: User = Depends(get_current_user)
):
    """Atualiza um produto existente"""
    if product_id not in products_db:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    
    product = products_db[product_id]
    update_data = product_update.model_dump(exclude_unset=True)

    # use pydantic model_copy to apply updates and keep validation
    updated = product.model_copy(update=update_data)
    updated.updated_at = datetime.utcnow()
    products_db[product_id] = updated
    return updated

@app_products.delete("/api/v1/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: str,
    current_user: User = Depends(get_current_user)
):
    """Remove um produto (soft delete)"""
    if product_id not in products_db:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    
    products_db[product_id].active = False
    products_db[product_id].updated_at = datetime.utcnow()

@app_products.post("/api/v1/products/{product_id}/reserve")
async def reserve_stock(
    product_id: str,
    quantity: int,
    x_correlation_id: Optional[str] = Header(None)
):
    """Reserva estoque de um produto (usado internamente pela API de Pedidos)"""
    if product_id not in products_db:
        raise HTTPException(status_code=404, detail="Produto não encontrado")
    
    product = products_db[product_id]
    
    if not product.active:
        raise HTTPException(status_code=400, detail="Produto inativo")
    
    if product.stock_quantity < quantity:
        raise HTTPException(
            status_code=400,
            detail=f"Estoque insuficiente. Disponível: {product.stock_quantity}"
        )
    
    product.stock_quantity -= quantity
    product.updated_at = datetime.utcnow()

    logger.info(f"[{x_correlation_id}] Estoque reservado: {quantity}x {product.name}")
    
    return {
        "product_id": product_id,
        "reserved_quantity": quantity,
        "remaining_stock": product.stock_quantity
    }

# ==================== API DE PEDIDOS ====================

app_orders = FastAPI(title="API de Pedidos", description="API para gerenciamento de pedidos com integração à API de Produtos", version="1.0.0")

PRODUCTS_API_URL = "http://localhost:8001/api/v1"

async def validate_and_reserve_products(items: List[OrderItem], correlation_id: str):
    """Valida disponibilidade e reserva produtos via API de Produtos"""
    async with httpx.AsyncClient() as client:
        for item in items:
            try:
                # Buscar informações do produto
                response = await client.get(
                    f"{PRODUCTS_API_URL}/products/{item.product_id}",
                    timeout=5.0
                )
                if response.status_code == 404:
                    raise HTTPException(status_code=400, detail=f"Produto {item.product_id} não encontrado")

                try:
                    product = response.json()
                except ValueError:
                    raise HTTPException(status_code=502, detail="Resposta inválida da API de Produtos")

                if not product.get('active', False):
                    raise HTTPException(status_code=400, detail=f"Produto {product.get('name', item.product_id)} está inativo")

                if abs(item.unit_price - float(product.get('price', 0))) > 0.01:
                    raise HTTPException(status_code=400, detail=f"Preço do produto {product.get('name', item.product_id)} divergente. Esperado: {product.get('price')}")

                reserve_response = await client.post(
                    f"{PRODUCTS_API_URL}/products/{item.product_id}/reserve",
                    params={"quantity": item.quantity},
                    headers={"x-correlation-id": correlation_id},
                    timeout=5.0
                )

                if reserve_response.status_code != 200:
                    # tentar obter detalhe com segurança
                    try:
                        err = reserve_response.json().get('detail')
                    except ValueError:
                        err = reserve_response.text
                    raise HTTPException(status_code=400, detail=err or 'Erro ao reservar estoque')

            except httpx.RequestError as e:
                raise HTTPException(status_code=503, detail=f"Erro ao comunicar com API de Produtos: {str(e)}")

@app_orders.on_event("startup")
async def startup_orders():
    logger.info("API de Pedidos iniciada")
    logger.info(f"Integrada com API de Produtos: {PRODUCTS_API_URL}")

@app_orders.post("/api/v1/orders", response_model=Order, status_code=status.HTTP_201_CREATED)
async def create_order(
    order: OrderCreate,
    current_user: User = Depends(get_current_user)
):
    """Cria um novo pedido com validação de produtos"""
    correlation_id = str(uuid.uuid4())
    logger.info(f"[{correlation_id}] Criando pedido para {order.customer_name}")
    
    # Validar e reservar produtos
    await validate_and_reserve_products(order.items, correlation_id)
    
    # Calcular total
    total_amount = sum(item.quantity * item.unit_price for item in order.items)
    
    # Criar pedido
    order_id = f"order-{str(uuid.uuid4())[:8]}"
    new_order = Order(
        id=order_id,
        **order.model_dump(),
        status=OrderStatus.CONFIRMED,
        total_amount=round(total_amount, 2),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        correlation_id=correlation_id
    )
    
    orders_db[order_id] = new_order
    
    logger.info(f"[{correlation_id}] Pedido {order_id} criado com sucesso - Total: R$ {total_amount:.2f}")
    
    return new_order

@app_orders.get("/api/v1/orders", response_model=List[Order])
async def list_orders(
    status: Optional[OrderStatus] = None,
    customer_id: Optional[str] = None,
    current_user: User = Depends(get_current_user)
):
    """Lista pedidos com filtros opcionais"""
    filtered_orders = list(orders_db.values())
    
    if status:
        filtered_orders = [o for o in filtered_orders if o.status == status]
    
    if customer_id:
        filtered_orders = [o for o in filtered_orders if o.customer_id == customer_id]
    
    return filtered_orders

@app_orders.get("/api/v1/orders/{order_id}", response_model=Order)
async def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user)
):
    """Obtém um pedido específico"""
    if order_id not in orders_db:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    return orders_db[order_id]

@app_orders.patch("/api/v1/orders/{order_id}/status")
async def update_order_status(
    order_id: str,
    new_status: OrderStatus,
    current_user: User = Depends(get_current_user)
):
    """Atualiza o status de um pedido"""
    if order_id not in orders_db:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    
    order = orders_db[order_id]
    order.status = new_status
    order.updated_at = datetime.utcnow()
    
    return {"order_id": order_id, "status": new_status}

# ==================== API GATEWAY (AUTENTICAÇÃO) ====================

app_gateway = FastAPI(
    title="API Gateway",
    description="Gateway de autenticação para as APIs",
    version="1.0.0"
)

@app_gateway.post("/api/v1/auth/login", response_model=Token)
async def login(login: LoginRequest):
    """Autentica usuário e retorna token JWT"""
    user = users_db.get(login.username)
    if not user or not verify_password(login.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha incorretos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username}, expires_delta=access_token_expires
    )

    return {"access_token": access_token, "token_type": "bearer"}

@app_gateway.get("/api/v1/auth/me", response_model=User)
async def read_users_me(current_user: User = Depends(get_current_user)):
    """Retorna informações do usuário autenticado"""
    return current_user

# ==================== EXECUÇÃO ====================

if __name__ == "__main__":
    import uvicorn

    banner = """
Sistema de Integração de APIs - Pedidos e Produtos

Para executar em terminais separados:
    Terminal 1 - API Gateway (porta 8000):
        uvicorn api_sistema:app_gateway --port 8000 --reload
    Terminal 2 - API de Produtos (porta 8001):
        uvicorn api_sistema:app_products --port 8001 --reload
    Terminal 3 - API de Pedidos (porta 8002):
        uvicorn api_sistema:app_orders --port 8002 --reload

Documentação interativa:
    http://localhost:8000/docs (Gateway)
    http://localhost:8001/docs (Produtos)
    http://localhost:8002/docs (Pedidos)

Obs: em produção, defina a variável de ambiente `SECRET_KEY` e remova credenciais padrão.
"""

    logger.info(banner)