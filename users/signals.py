# users/signals.py
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from users.models import UserRole, Role
from users.permissions import sync_user_permissions


@receiver(post_save, sender=UserRole)
def user_role_saved(sender, instance, **kwargs):
    sync_user_permissions(instance.user_id)


@receiver(post_delete, sender=UserRole)
def user_role_deleted(sender, instance, **kwargs):
    sync_user_permissions(instance.user_id)


@receiver(post_save, sender=Role)
def role_saved(sender, instance, **kwargs):
    # Si cambia el Role, resincronizar todos los usuarios que lo tienen
    for ur in UserRole.objects.filter(role=instance):
        sync_user_permissions(ur.user_id)