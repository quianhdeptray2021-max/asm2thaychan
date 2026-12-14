from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "orders_dataset.csv"
MODEL_PATH = BASE_DIR / "priority_model.pkl"


def main():
    if not DATA_PATH.is_file():
        raise FileNotFoundError(f"Không tìm thấy dữ liệu: {DATA_PATH}")

    data = pd.read_csv(DATA_PATH, encoding="utf-8-sig")
    required_columns = {"product_description", "priority"}
    if not required_columns.issubset(data.columns):
        raise ValueError("CSV cần có cột product_description và priority.")
    data = data.dropna(subset=["priority"])
    descriptions = data["product_description"].fillna("").astype(str)
    priorities = data["priority"].astype(str)

    # Keep repeated synthetic description templates in only one split.
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    train_index, test_index = next(
        splitter.split(descriptions, priorities, groups=descriptions)
    )
    x_train, x_test = descriptions.iloc[train_index], descriptions.iloc[test_index]
    y_train, y_test = priorities.iloc[train_index], priorities.iloc[test_index]
    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer()),
            ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )
    pipeline.fit(x_train, y_train)

    predictions = pipeline.predict(x_test)
    print(f"Test accuracy: {accuracy_score(y_test, predictions):.4f}")
    print(classification_report(y_test, predictions, zero_division=0))
    joblib.dump(pipeline, MODEL_PATH)
    print(f"Saved model: {MODEL_PATH}")


if __name__ == "__main__":
    main()
