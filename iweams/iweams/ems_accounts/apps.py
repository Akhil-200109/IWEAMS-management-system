from django.apps import AppConfig


class EmsAccountsConfig(AppConfig):
    name = "ems_accounts"
    verbose_name = "IWEAMS"

    def ready(self):
        from . import signals  # noqa: F401
