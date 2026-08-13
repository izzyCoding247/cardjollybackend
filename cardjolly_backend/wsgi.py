# import os
# from app import create_app

# app = create_app(os.getenv("FLASK_ENV", "production"))

# Run database migrations automatically on startup
# This replaces the need for 'flask db upgrade' in a shell
# Safe to run on every startup — Alembic skips already-applied migrations
# with app.app_context():
#     try:
#         from flask_migrate import upgrade
#         upgrade()
#         print("Database migrations applied successfully")
#     except Exception as e:
#         print(f"Migration error: {e}")


import os
from app import create_app

app = create_app(os.getenv("FLASK_ENV", "production"))

with app.app_context():
    try:
        from flask_migrate import upgrade
        upgrade()
        print("Database migrations applied successfully")
    except Exception as e:
        print(f"Migration error: {e}")