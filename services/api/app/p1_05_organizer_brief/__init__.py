"""P1-05 — цифровой бриф организатора и проект положения (изолированный тестовый контур).

Пакет никогда не подключается к ``app/main.py``: отдельная база SQLAlchemy,
только SQLite в памяти, только синтетические данные ``M02-TEST``.
"""

from app.p1_05_organizer_brief.app import create_p1_05_test_app

__all__ = ["create_p1_05_test_app"]
