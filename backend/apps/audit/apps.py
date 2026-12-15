from django.apps import AppConfig


class AuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.audit"
    label = "audit"
    verbose_name = "Audit"

    def ready(self):
        # Bounded change-tracking receivers (explicit model list only).
        from apps.audit.signals.change_tracking import register_change_tracking

        register_change_tracking()

        # Every Celery task on the Background Jobs page (CR-97).
        from apps.audit.signals.celery_jobs import register_task_jobs

        register_task_jobs()
