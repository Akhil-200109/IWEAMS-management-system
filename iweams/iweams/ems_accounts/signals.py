"""Removes files from disk when their record is deleted or the file is replaced."""
from django.db import transaction
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

from . import security  # noqa: F401  Connects the login signals.
from .models import Certificate, Event, User

FILE_FIELDS = {User: "profile_photo", Event: "image", Certificate: "file"}


def _remove(file):
    if file:
        transaction.on_commit(lambda: file.storage.delete(file.name))


@receiver(post_delete)
def remove_file(sender, instance, **kwargs):
    if sender in FILE_FIELDS:
        _remove(getattr(instance, FILE_FIELDS[sender]))


@receiver(pre_save)
def remove_replaced_file(sender, instance, **kwargs):
    if sender not in FILE_FIELDS or instance._state.adding:
        return
    field = FILE_FIELDS[sender]
    old = sender.objects.filter(pk=instance.pk).first()
    if old and getattr(old, field) and getattr(old, field) != getattr(instance, field):
        _remove(getattr(old, field))
