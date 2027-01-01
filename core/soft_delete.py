"""Retain application records and their relationships when deactivating them."""
from django.contrib.auth.models import UserManager
from django.db import models, router
from django.utils import timezone


class SoftDeleteQuerySet(models.QuerySet):
    def deactivate(self):
        values = {"is_active": False}
        if hasattr(self.model, "updated_at"):
            values["updated_at"] = timezone.now()
        count = self.filter(is_active=True).update(**values)
        return count, {self.model._meta.label: count}

    deactivate.alters_data = True

    def delete(self):
        return self.deactivate()

    delete.alters_data = True
    delete.queryset_only = True


class AccountManager(UserManager.from_queryset(SoftDeleteQuerySet)):
    def dreams_users(self):
        return self.filter(app_grants__application__slug="dreams", app_grants__is_active=True)


class ActiveManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(is_active=True)


class SoftDeleteModel(models.Model):
    objects = SoftDeleteQuerySet.as_manager()

    class Meta:
        abstract = True

    def deactivate(self, using=None):
        if self.pk is None:
            raise ValueError("Cannot deactivate an unsaved record.")
        db = using or router.db_for_write(type(self), instance=self)
        result = type(self).objects.using(db).filter(pk=self.pk).deactivate()
        self.is_active = False
        return result

    deactivate.alters_data = True

    def delete(self, using=None, keep_parents=False):
        return self.deactivate(using=using)

    delete.alters_data = True


class ActiveRecord(SoftDeleteModel):
    """Hide inactive records from reverse relations and default detail lookups.

    Explicit .objects queries still include inactive records for administration.
    """
    is_active = models.BooleanField(default=True)
    active = ActiveManager()

    class Meta:
        abstract = True


def prevent_hard_delete(sender, instance, **kwargs):
    """Guard immutable logs, settings and any delete bypassing the soft manager."""
    raise models.ProtectedError(f"Permanent deletion of {sender._meta.label} is disabled.", [instance])
