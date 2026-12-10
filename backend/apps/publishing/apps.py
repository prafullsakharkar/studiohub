"""
Publishing app configuration.
"""
from django.apps import AppConfig


class PublishingConfig(AppConfig):
    """Publishing app configuration."""
    name = "apps.publishing"
    verbose_name = "Publishing"

    def ready(self) -> None:
        from apps.publishing import providers

        providers.register()
