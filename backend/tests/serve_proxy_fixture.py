"""Disposable local-only backend for frontend/tests/session-proxy.mjs."""
import os
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="gastro-proxy-test-") as directory:
        os.environ.update(
            DATABASE_URL="sqlite:///" + str(Path(directory) / "test.db"),
            AUTH_SECRET_KEY="local-test-only-signing-secret-not-for-deployment-123456",
            APP_ENV="development", SEED_DEMO_DATA="true",
            OLLAMA_BASE_URL="http://127.0.0.1:1", UPLOAD_DIR=str(Path(directory) / "uploads"),
        )
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from app import main
        import uvicorn
        main.seed_data()
        with main.SessionLocal() as db:
            db.add(main.Account(email="manager@example.test", role="staff",
                                password_hash=main.hash_password("local-test-password-12345")))
            db.commit()
        uvicorn.run(main.app, host="127.0.0.1", port=8000)
