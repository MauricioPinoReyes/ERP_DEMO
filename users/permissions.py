# users/permissions.py
from django.contrib.auth.models import Permission
from django.db import models
from users.models import UserRole


# Mapeo módulo → modelos registrados en el admin.
# Solo los módulos que se acceden vía admin necesitan estar aquí.
# purchases y workorders van por vistas propias, no necesitan auth.Permission.
MODULE_MODELS = {
    'materials':  ['material', 'unit'],
    'inventory':  ['inventorymovements', 'locationinventory', 'movementtype'],
    'accounting': ['accountnature', 'accountgroup', 'accounttype',
                   'account', 'journal'],
    'customers':  ['customer'],
    'suppliers':  ['supplier'],
}

# Acciones por nivel de permiso
ACTIONS = {
    1: ['view'],
    2: ['view', 'add', 'change', 'delete'],
}


def get_user_module_level(user, module):
    """Devuelve el nivel (0/1/2) del usuario en el módulo dado."""
    if not user.is_authenticated:
        return 0
    result = UserRole.objects.filter(user_id=user).aggregate(
        m=models.Max(f'role__{module}')
    )['m']
    return result or 0


def sync_user_permissions(user):
    """
    Sincroniza los auth.Permission del usuario según sus UserRole.
    Se llama desde una señal al guardar/borrar UserRole o Role.
    NO toca is_staff (queda manual).
    """
    if user.is_superuser:
        return  # superusuarios ven todo, no tocar

    perms_to_add = set()

    for ur in UserRole.objects.filter(user_id=user).select_related('role'):
        role = ur.role
        for module, models_list in MODULE_MODELS.items():
            level = getattr(role, module, 0)
            if level == 0:
                continue
            for model_name in models_list:
                for action in ACTIONS.get(level, []):
                    codename = f'{action}_{model_name}'
                    try:
                        perms_to_add.add(Permission.objects.get(codename=codename))
                    except Permission.DoesNotExist:
                        pass  # modelo no registrado: se saltea

    user.user_permissions.set(perms_to_add)