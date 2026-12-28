"""
Rendering app configuration (docs/sync CR-111).

StudioHub reads the studio's Muster farm: one ``RenderJob`` per farm job, linked to the project and task its files
belong to. Phase R1 only reads; nothing is sent to the farm.
"""

from django.apps import AppConfig


class RenderingConfig(AppConfig):
    name = "apps.rendering"
    verbose_name = "Rendering"
