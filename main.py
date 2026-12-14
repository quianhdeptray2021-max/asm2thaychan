import os
import json
import uuid
from contextlib import asynccontextmanager
from datetime import date
from functools import lru_cache
from typing import Literal, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

import joblib
import pandas as pd
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import APIError, AsyncOpenAI
from pydantic import BaseModel, Field
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import StratifiedGroupKFold
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload

import models
from database import BASE_DIR, SessionLocal, get_db, initialize_database

MODEL_PATH = BASE_DIR / "priority_model.pkl"
DATA_PATH = BASE_DIR / "orders_dataset.csv"
STATIC_DIR = BASE_DIR / "static"
PRIORITY_RECOMMENDATIONS = {
    "High": "Ưu tiên xử lý, đóng gói chống sốc và liên hệ khách để xác nhận giao sớm.",
    "Medium": "Xử lý theo quy trình tiêu chuẩn và theo dõi thời gian giao dự kiến.",
    "Low": "Có thể giao theo lịch tiêu chuẩn và chọn phương án vận chuyển tiết kiệm.",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="SmartOrder - Quản lý và phân loại đơn hàng",
    description="ASM2 quản lý đơn hàng, thống kê và phân loại ưu tiên bằng ML.",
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


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=4096)


class PasswordUpdate(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class ModelPredictionRequest(BaseModel):
    product_id: str = Field(min_length=1, max_length=50)
    product_description: Optional[str] = Field(default=None, max_length=1000)


def supabase_auth_request(
    path: str,
    method: str = "POST",
    payload: Optional[dict] = None,
    access_token: Optional[str] = None,
):
    supabase_url = os.getenv("SUPABASE_URL")
    publishable_key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    if not supabase_url or not publishable_key:
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình SUPABASE_URL và SUPABASE_PUBLISHABLE_KEY.",
        )
    parsed_url = urlparse(supabase_url)
    if parsed_url.scheme not in {"https", "http"} or not parsed_url.netloc:
        raise HTTPException(status_code=503, detail="SUPABASE_URL không hợp lệ.")

    headers = {
        "apikey": publishable_key,
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    request = Request(
        f"{supabase_url.rstrip('/')}/auth/v1/{path}",
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=10) as response:
            response_body = response.read()
        try:
            return json.loads(response_body) if response_body else {}
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=502, detail="Supabase Auth trả về phản hồi không hợp lệ."
            ) from exc
    except HTTPError as exc:
        if path.startswith("token?") or (path == "user" and method == "GET"):
            raise HTTPException(
                status_code=401,
                detail="Thông tin đăng nhập hoặc phiên làm việc không hợp lệ.",
            ) from exc
        if path == "user" and method == "PUT":
            raise HTTPException(
                status_code=400,
                detail="Không thể cập nhật mật khẩu. Kiểm tra liên kết hoặc yêu cầu mật khẩu.",
            ) from exc
        if 400 <= exc.code < 500:
            raise HTTPException(
                status_code=400,
                detail="Supabase Auth từ chối yêu cầu. Kiểm tra cấu hình Auth.",
            ) from exc
        raise HTTPException(
            status_code=502, detail="Supabase Auth tạm thời không khả dụng."
        ) from exc
    except (URLError, TimeoutError) as exc:
        raise HTTPException(
            status_code=502, detail="Không thể kết nối tới Supabase Auth."
        ) from exc


def bearer_token(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập.")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.")
    return token


def require_authenticated_user(
    authorization: Optional[str] = Header(default=None),
):
    supabase_auth_request(
        "user", method="GET", access_token=bearer_token(authorization)
    )


@lru_cache(maxsize=1)
def get_priority_model():
    if not MODEL_PATH.is_file():
        raise HTTPException(
            status_code=503,
            detail="Chưa có priority_model.pkl. Hãy chạy: python train_model.py",
        )
    return joblib.load(MODEL_PATH)


def predict_priority(model_text: str):
    model = get_priority_model()
    priority = str(model.predict([model_text])[0])
    if priority not in PRIORITY_RECOMMENDATIONS:
        raise HTTPException(status_code=500, detail="Model trả về priority không hợp lệ.")

    probabilities = model.predict_proba([model_text])[0]
    confidence_by_priority = {
        str(label): float(probability)
        for label, probability in zip(model.classes_, probabilities)
    }
    return {
        "priority": priority,
        "confidence": confidence_by_priority[priority],
        "probabilities": confidence_by_priority,
        "recommendation": PRIORITY_RECOMMENDATIONS[priority],
    }


@lru_cache(maxsize=1)
def get_model_evaluation():
    if not DATA_PATH.is_file():
        raise HTTPException(
            status_code=503, detail="Không tìm thấy orders_dataset.csv để đánh giá model."
        )

    data = pd.read_csv(DATA_PATH, encoding="utf-8-sig")
    required_columns = {"product_description", "priority"}
    if not required_columns.issubset(data.columns):
        raise HTTPException(
            status_code=503, detail="Dataset thiếu cột product_description hoặc priority."
        )
    data = data.dropna(subset=["priority"])
    descriptions = data["product_description"].fillna("").astype(str)
    priorities = data["priority"].astype(str)
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    _, test_index = next(
        splitter.split(descriptions, priorities, groups=descriptions)
    )
    y_test = priorities.iloc[test_index]
    predictions = get_priority_model().predict(descriptions.iloc[test_index])
    report = classification_report(
        y_test, predictions, output_dict=True, zero_division=0
    )
    return {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "test_samples": int(len(y_test)),
        "classes": [
            {
                "name": label,
                "precision": float(report[label]["precision"]),
                "recall": float(report[label]["recall"]),
                "f1": float(report[label]["f1-score"]),
                "support": int(report[label]["support"]),
            }
            for label in ("High", "Medium", "Low")
        ],
    }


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


@app.get("/forgot-password")
def read_forgot_password():
    return FileResponse(STATIC_DIR / "forgot-password.html")


@app.get("/reset-password")
def read_reset_password():
    return FileResponse(STATIC_DIR / "reset-password.html")


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    session = supabase_auth_request(
        "token?grant_type=password",
        payload={"email": payload.email.strip(), "password": payload.password},
    )
    if not session.get("access_token") or not session.get("refresh_token"):
        raise HTTPException(
            status_code=502, detail="Supabase Auth không trả về phiên đăng nhập hợp lệ."
        )
    return session


@app.post("/api/auth/forgot-password")
def forgot_password(payload: ForgotPasswordRequest):
    redirect_url = os.getenv("SUPABASE_AUTH_REDIRECT_URL")
    if not redirect_url:
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình SUPABASE_AUTH_REDIRECT_URL cho email đặt lại mật khẩu.",
        )
    supabase_auth_request(
        f"recover?{urlencode({'redirect_to': redirect_url})}",
        payload={"email": payload.email.strip()},
    )
    return {
        "message": "Nếu email có tài khoản, hướng dẫn đặt lại mật khẩu sẽ được gửi."
    }


@app.post("/api/auth/refresh")
def refresh_session(payload: RefreshRequest):
    session = supabase_auth_request(
        "token?grant_type=refresh_token",
        payload={"refresh_token": payload.refresh_token},
    )
    if not session.get("access_token") or not session.get("refresh_token"):
        raise HTTPException(
            status_code=401, detail="Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."
        )
    return session


@app.put("/api/auth/password")
def update_password(
    payload: PasswordUpdate,
    authorization: Optional[str] = Header(default=None),
):
    supabase_auth_request(
        "user",
        method="PUT",
        payload={"password": payload.password},
        access_token=bearer_token(authorization),
    )
    return {"message": "Đã cập nhật mật khẩu. Bạn có thể đăng nhập lại."}


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "model_ready": MODEL_PATH.is_file(),
        "email_ready": bool(os.getenv("OPENAI_API_KEY")),
        "auth_ready": bool(
            os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_PUBLISHABLE_KEY")
        ),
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
    status: Optional[str] = None,
    search: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    product_id: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(require_authenticated_user),
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400, detail="Ngày bắt đầu không được sau ngày kết thúc."
        )
    query = db.query(models.Order).options(
        joinedload(models.Order.customer),
        joinedload(models.Order.items).joinedload(models.OrderItem.product),
    )
    if priority and priority != "All":
        if priority not in {"High", "Medium", "Low"}:
            raise HTTPException(status_code=400, detail="Priority không hợp lệ.")
        query = query.filter(models.Order.priority == priority)
    if status and status != "All":
        if status not in {"Pending", "Processing", "Completed", "Cancelled"}:
            raise HTTPException(status_code=400, detail="Trạng thái đơn hàng không hợp lệ.")
        query = query.filter(models.Order.status == status)
    if search:
        term = f"%{search.strip()}%"
        query = query.outerjoin(models.Customer).filter(
            models.Customer.name.ilike(term) | models.Order.id.ilike(term)
        )
    if start_date:
        query = query.filter(models.Order.order_date >= start_date)
    if end_date:
        query = query.filter(models.Order.order_date <= end_date)
    if product_id:
        query = (
            query.join(models.OrderItem)
            .filter(models.OrderItem.product_id == product_id)
            .distinct()
        )

    total = (
        query.with_entities(func.count(func.distinct(models.Order.id))).scalar() or 0
    )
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


@app.get("/api/stats", dependencies=[Depends(require_authenticated_user)])
def get_stats(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: Session = Depends(get_db),
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400, detail="Ngày bắt đầu không được sau ngày kết thúc."
        )

    query = db.query(models.Order)
    if start_date:
        query = query.filter(models.Order.order_date >= start_date)
    if end_date:
        query = query.filter(models.Order.order_date <= end_date)

    total_orders = query.count()
    revenue = query.with_entities(func.coalesce(func.sum(models.Order.total), 0)).scalar()
    priority_counts = {priority: 0 for priority in ("High", "Medium", "Low")}
    for priority, count in (
        query.with_entities(models.Order.priority, func.count(models.Order.id))
        .group_by(models.Order.priority)
        .all()
    ):
        priority_counts[priority] = count
    status_counts = {
        status: 0
        for status in ("Pending", "Processing", "Completed", "Cancelled")
    }
    for status, count in (
        query.with_entities(models.Order.status, func.count(models.Order.id))
        .group_by(models.Order.status)
        .all()
    ):
        status_counts[status] = count

    monthly_totals = {}
    for order_date, total in query.with_entities(
        models.Order.order_date, models.Order.total
    ).all():
        if order_date:
            month = str(order_date)[:7]
            monthly_totals[month] = monthly_totals.get(month, 0) + float(total or 0)
    revenue_by_month = [
        {"month": month, "revenue": round(amount, 2)}
        for month, amount in sorted(monthly_totals.items())
    ]

    return {
        "total_orders": total_orders,
        "revenue": float(revenue or 0),
        "priority_counts": priority_counts,
        "status_counts": status_counts,
        "revenue_by_month": revenue_by_month,
    }


@app.get(
    "/api/model/evaluation",
    dependencies=[Depends(require_authenticated_user)],
)
def model_evaluation():
    return get_model_evaluation()


@app.post(
    "/api/model/predict",
    dependencies=[Depends(require_authenticated_user)],
)
def model_prediction(
    payload: ModelPredictionRequest,
    db: Session = Depends(get_db),
):
    product = (
        db.query(models.Product)
        .filter(models.Product.id == payload.product_id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=404, detail="Sản phẩm không tồn tại.")
    description = (
        (payload.product_description or "").strip()
        or product.description
        or product.name
    )
    return predict_priority(f"{product.name}. {description}")


@app.post("/api/orders", dependencies=[Depends(require_authenticated_user)])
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
    prediction = predict_priority(model_text)
    priority = prediction["priority"]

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
        "confidence": prediction["confidence"],
        "recommendation": prediction["recommendation"],
        "email_draft": email_status,
    }


@app.put(
    "/api/orders/{order_id}/status",
    dependencies=[Depends(require_authenticated_user)],
)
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
    dependencies=[Depends(require_authenticated_user)],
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


@app.delete(
    "/api/orders/{order_id}",
    dependencies=[Depends(require_authenticated_user)],
)
def delete_order(order_id: str, db: Session = Depends(get_db)):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng.")
    db.delete(order)
    db.commit()
    return {"message": f"Đã xóa đơn hàng {order_id}."}
