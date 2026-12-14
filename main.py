import os
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

import joblib
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import APIError, AsyncOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload

import models
from database import BASE_DIR, SessionLocal, engine, get_db, initialize_database

MODEL_PATH = BASE_DIR / "priority_model.pkl"
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="SmartOrder - Quản lý và phân loại đơn hàng",
    description="Module 1 quản lý đơn hàng tích hợp ML và soạn email tự động.",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=150)
    product_id: str = Field(min_length=1, max_length=50)
    quantity: int = Field(default=1, ge=1, le=1000)
    product_description: Optional[str] = Field(default=None, max_length=1000)


class StatusUpdate(BaseModel):
    status: Literal["Pending", "Processing", "Completed", "Cancelled"]


def require_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    expected_key = os.getenv("API_KEY")
    if not expected_key:
        raise HTTPException(
            status_code=503, detail="Chưa cấu hình API_KEY trong biến môi trường."
        )
    if not x_api_key or not secrets.compare_digest(x_api_key, expected_key):
        raise HTTPException(status_code=401, detail="API Key không hợp lệ.")


@lru_cache(maxsize=1)
def get_priority_model():
    if not MODEL_PATH.is_file():
        raise HTTPException(
            status_code=503,
            detail="Chưa có priority_model.pkl. Hãy chạy: python train_model.py",
        )
    return joblib.load(MODEL_PATH)


async def draft_high_priority_email(
    order_id: str, customer_name: str, description: str
):
    db = SessionLocal()
    try:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            message = "Chưa cấu hình OPENAI_API_KEY; email chưa được soạn."
            db.add(
                models.OrderLog(
                    order_id=order_id,
                    status="failed",
                    message=message,
                )
            )
            db.commit()
            return

        try:
            client = AsyncOpenAI(api_key=api_key)
            response = await client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Bạn là nhân viên chăm sóc khách hàng. Soạn email tiếng Việt "
                            "ngắn gọn, lịch sự cho đơn hàng ưu tiên cao. Không tự bịa "
                            "thời gian giao hoặc chính sách."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Soạn email cho khách {customer_name}. "
                            f"Mã đơn: {order_id}. Mô tả đơn hàng: {description}"
                        ),
                    },
                ],
                max_tokens=300,
            )
            email = response.choices[0].message.content
            if not email:
                db.add(
                    models.OrderLog(
                        order_id=order_id,
                        status="failed",
                        message="OpenAI trả về nội dung email rỗng.",
                    )
                )
                db.commit()
                return
        except APIError as exc:
            db.add(
                models.OrderLog(
                    order_id=order_id,
                    status="failed",
                    message=f"Lỗi OpenAI: {str(exc)[:1800]}",
                )
            )
            db.commit()
            return

        db.add(
            models.OrderLog(
                order_id=order_id,
                status="completed",
                message=email,
            )
        )
        db.commit()
    finally:
        db.close()


@app.get("/")
def read_root():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "model_ready": MODEL_PATH.is_file(),
        "email_ready": bool(os.getenv("OPENAI_API_KEY")),
        "write_api_key_configured": bool(os.getenv("API_KEY")),
    }


@app.get("/api/products")
def get_products(
    limit: int = Query(default=12, ge=1, le=50),
    db: Session = Depends(get_db),
):
    products = db.query(models.Product).order_by(models.Product.name).limit(limit).all()
    return [
        {
            "id": product.id,
            "name": product.name,
            "category": product.category,
            "price": float(product.price or 0),
            "description": product.description,
            "image_url": product.image_url,
        }
        for product in products
    ]


@app.get("/api/orders")
def get_orders(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
    priority: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.Order).options(
        joinedload(models.Order.customer),
        joinedload(models.Order.items).joinedload(models.OrderItem.product),
    )
    if priority and priority != "All":
        if priority not in {"High", "Medium", "Low"}:
            raise HTTPException(status_code=400, detail="Priority không hợp lệ.")
        query = query.filter(models.Order.priority == priority)
    if search:
        term = f"%{search.strip()}%"
        query = query.outerjoin(models.Customer).filter(
            models.Customer.name.ilike(term) | models.Order.id.ilike(term)
        )

    total = query.with_entities(func.count(models.Order.id)).scalar() or 0
    orders = (
        query.order_by(models.Order.order_date.desc(), models.Order.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    rows = []
    for order in orders:
        first_product = next(
            (item.product for item in order.items if item.product is not None), None
        )
        rows.append(
            {
                "order_id": order.id,
                "customer_name": order.customer.name if order.customer else "Khách vãng lai",
                "product": first_product.name if first_product else "N/A",
                "product_description": order.product_description
                or (first_product.description if first_product else "N/A"),
                "total": float(order.total or 0),
                "order_date": str(order.order_date) if order.order_date else "",
                "priority": order.priority,
                "status": order.status,
            }
        )
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit,
        "data": rows,
    }


@app.post("/api/orders", dependencies=[Depends(require_api_key)])
def create_order(
    order_in: OrderCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    product = (
        db.query(models.Product)
        .filter(models.Product.id == order_in.product_id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=404, detail="Sản phẩm không tồn tại.")

    description = (order_in.product_description or "").strip() or product.description or product.name
    model_text = f"{product.name}. {description}"
    priority = str(get_priority_model().predict([model_text])[0])
    if priority not in {"High", "Medium", "Low"}:
        raise HTTPException(status_code=500, detail="Model trả về priority không hợp lệ.")

    customer = (
        db.query(models.Customer)
        .filter(models.Customer.name == order_in.customer_name.strip())
        .first()
    )
    if not customer:
        customer = models.Customer(
            id=f"CUST-{uuid.uuid4().hex[:8].upper()}",
            name=order_in.customer_name.strip(),
        )
        db.add(customer)
        db.flush()

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = models.Order(
        id=order_id,
        customer_id=customer.id,
        total=product.price * order_in.quantity,
        order_date=date.today(),
        status="Pending",
        priority=priority,
        product_description=description,
    )
    order.items.append(
        models.OrderItem(
            product_id=product.id,
            quantity=order_in.quantity,
            price=product.price,
        )
    )
    db.add(order)
    db.commit()

    email_status = "not_required"
    if priority == "High":
        background_tasks.add_task(
            draft_high_priority_email, order.id, customer.name, model_text
        )
        email_status = "queued"
    return {
        "message": "Tạo đơn hàng thành công.",
        "order_id": order.id,
        "priority": priority,
        "email_draft": email_status,
    }


@app.put("/api/orders/{order_id}/status", dependencies=[Depends(require_api_key)])
def update_status(
    order_id: str,
    payload: StatusUpdate,
    db: Session = Depends(get_db),
):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng.")
    order.status = payload.status
    db.commit()
    return {"message": "Cập nhật trạng thái thành công.", "status": order.status}


@app.get(
    "/api/orders/{order_id}/logs",
    dependencies=[Depends(require_api_key)],
)
def get_order_logs(order_id: str, db: Session = Depends(get_db)):
    logs = (
        db.query(models.OrderLog)
        .filter(models.OrderLog.order_id == order_id)
        .order_by(models.OrderLog.created_at.desc())
        .all()
    )
    return [
        {
            "status": log.status,
            "message": log.message,
            "created_at": log.created_at.isoformat() if log.created_at else "",
        }
        for log in logs
    ]


@app.delete("/api/orders/{order_id}", dependencies=[Depends(require_api_key)])
def delete_order(order_id: str, db: Session = Depends(get_db)):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng.")
    db.delete(order)
    db.commit()
    return {"message": f"Đã xóa đơn hàng {order_id}."}
