from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        from django.db.models.signals import pre_delete
        from core.soft_delete import prevent_hard_delete

        for model in self.get_models():
            pre_delete.connect(prevent_hard_delete, sender=model)
