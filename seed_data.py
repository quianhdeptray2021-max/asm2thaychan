import csv
import hashlib
from decimal import Decimal
from pathlib import Path

import models
from database import SessionLocal, initialize_database

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "orders_dataset.csv"


def stable_id(prefix, value):
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{digest}"


def main():
    if not DATA_PATH.is_file():
        raise FileNotFoundError(f"Không tìm thấy dữ liệu: {DATA_PATH}")
    initialize_database()
    with DATA_PATH.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise ValueError("Tập dữ liệu không có đơn hàng.")

    db = SessionLocal()
    try:
        if db.query(models.Order).first():
            print("Database already has orders; skipping to avoid duplicates.")
            return

        customers = {}
        products = {}
        orders = []
        items = []
        for row in rows:
            name = row["customer_name"].strip()
            product_name = row["product_name"].strip()
            product_id = stable_id("PROD", product_name)
            customer_id = stable_id("CUST", name)

            if customer_id not in customers:
                customers[customer_id] = models.Customer(
                    id=customer_id,
                    name=name,
                )
            if product_id not in products:
                products[product_id] = models.Product(
                    id=product_id,
                    name=product_name,
                    category=row.get("category") or "",
                    price=Decimal(row["price"]),
                    description=row.get("product_description") or product_name,
                    image_url=row.get("image_url") or "",
                )

            order_id = row["order_id"].strip()
            orders.append(
                models.Order(
                    id=order_id,
                    customer_id=customer_id,
                    total=Decimal(row["price"]),
                    status=row.get("status") or "Pending",
                    priority=row["priority"].strip(),
                    product_description=row.get("product_description") or "",
                )
            )
            items.append(
                models.OrderItem(
                    order_id=order_id,
                    product_id=product_id,
                    quantity=1,
                    price=Decimal(row["price"]),
                )
            )

        db.add_all(list(customers.values()))
        db.add_all(list(products.values()))
        db.add_all(orders)
        db.add_all(items)
        db.commit()
        print(
            f"Seeded {len(customers)} customers, {len(products)} products, "
            f"and {len(orders)} orders."
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
