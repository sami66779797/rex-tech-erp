"""Run the ERP on the office PC: python serve.py, then open http://<this-pc>:8000 from any office browser."""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("ERP_DEBUG", "0")

from django.core.management import call_command  # noqa: E402
from django.core.wsgi import get_wsgi_application  # noqa: E402
from waitress import serve  # noqa: E402

application = get_wsgi_application()
call_command("collectstatic", interactive=False, verbosity=0)

from django.conf import settings  # noqa: E402
from django.contrib.staticfiles.handlers import StaticFilesHandler  # noqa: E402

if __name__ == "__main__":
    port = int(os.environ.get("ERP_PORT", "8000"))
    print(f"REX TECH ERP running on port {port}. Leave this window open.")
    serve(StaticFilesHandler(application) if not settings.DEBUG else application, host="0.0.0.0", port=port)
