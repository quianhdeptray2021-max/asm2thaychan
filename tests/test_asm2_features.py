import os
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import main
import models


class SmartOrderFeatureTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        models.Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            customer = models.Customer(id="CUST-TEST", name="Test Customer")
            product = models.Product(
                id="PROD-TEST",
                name="Test Product",
                category="Test",
                price=500,
                description="Standard product",
            )
            order = models.Order(
                id="ORD-TEST",
                customer=customer,
                total=1000,
                order_date=date(2026, 3, 10),
                status="Processing",
                priority="High",
                product_description="Urgent test order",
            )
            order.items.append(
                models.OrderItem(product=product, quantity=2, price=500)
            )
            db.add_all([customer, product, order])
            db.commit()

        def override_get_db():
            with Session(self.engine) as db:
                yield db

        self.original_overrides = main.app.dependency_overrides.copy()
        main.app.dependency_overrides[main.get_db] = override_get_db
        main.app.dependency_overrides[main.require_authenticated_user] = lambda: None
        self.initialize_patch = patch.object(main, "initialize_database")
        self.initialize_patch.start()
        self.client = TestClient(main.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        main.app.dependency_overrides.clear()
        main.app.dependency_overrides.update(self.original_overrides)
        self.initialize_patch.stop()
        models.Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_orders_filter_and_date_range_validation(self):
        response = self.client.get(
            "/api/orders?status=Processing&priority=High&product_id=PROD-TEST"
            "&start_date=2026-03-01&end_date=2026-03-31"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["data"][0]["order_date"], "2026-03-10")

        invalid_range = self.client.get(
            "/api/orders?start_date=2026-04-01&end_date=2026-03-01"
        )
        self.assertEqual(invalid_range.status_code, 400)

    def test_stats_and_model_metrics_are_available_to_signed_in_users(self):
        stats = self.client.get(
            "/api/stats?start_date=2026-03-01&end_date=2026-03-31"
        )
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.json()["total_orders"], 1)
        self.assertEqual(stats.json()["priority_counts"]["High"], 1)
        self.assertEqual(stats.json()["revenue"], 1000)

        evaluation = self.client.get("/api/model/evaluation")
        self.assertEqual(evaluation.status_code, 200)
        report = evaluation.json()
        self.assertGreater(report["test_samples"], 0)
        self.assertGreaterEqual(report["accuracy"], 0)
        self.assertLessEqual(report["accuracy"], 1)
        self.assertEqual(
            sum(row["support"] for row in report["classes"]),
            report["test_samples"],
        )

    def test_model_prediction_returns_confidence_and_recommendation(self):
        prediction = self.client.post(
            "/api/model/predict",
            json={
                "product_id": "PROD-TEST",
                "product_description": "Giao hàng khẩn cấp trong buổi sáng",
            },
        )
        self.assertEqual(prediction.status_code, 200)
        result = prediction.json()
        self.assertIn(result["priority"], {"High", "Medium", "Low"})
        self.assertGreaterEqual(result["confidence"], 0)
        self.assertLessEqual(result["confidence"], 1)
        self.assertAlmostEqual(sum(result["probabilities"].values()), 1)
        self.assertTrue(result["recommendation"])

    def test_order_data_requires_an_authenticated_session(self):
        main.app.dependency_overrides.pop(main.require_authenticated_user)
        response = self.client.get("/api/orders")
        self.assertEqual(response.status_code, 401)

    def test_forgot_password_uses_configured_redirect_without_disclosing_email(self):
        with patch.dict(
            os.environ,
            {"SUPABASE_AUTH_REDIRECT_URL": "https://example.test/reset-password"},
        ), patch.object(main, "supabase_auth_request", return_value={}) as auth_request:
            response = self.client.post(
                "/api/auth/forgot-password",
                json={"email": "user@example.test"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("user@example.test", response.text)
        self.assertIn("Nếu email có tài khoản", response.json()["message"])
        auth_request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
