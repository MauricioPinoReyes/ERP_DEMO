from decimal import Decimal  # ✅ NUEVO
from django.db import models
from django.db.models import F  # ✅ NUEVO
from django.conf import settings
from core.models import Status

class Unit(models.Model):

    name = models.CharField(max_length=50, unique=True, verbose_name='Unit Name')
    symbol = models.CharField(max_length=10, unique=True, verbose_name='Symbol')

    class Meta:
        verbose_name = "Unit"
        verbose_name_plural = "Units"

    def __str__(self):
        return f"{self.name} ({self.symbol})"

class MaterialType(models.Model):
    
    name = models.CharField(max_length=50, unique=True, verbose_name='Material Type Name')
    symbol = models.CharField(max_length=10, unique=True, verbose_name='Symbol')

    class Meta:
        verbose_name = "Material Type"
        verbose_name_plural = "Material Types"

    def __str__(self):
        return f"{self.name} ({self.symbol})"


class Material(models.Model):
    
    id_material = models.CharField(max_length=50, null=True, unique=True, verbose_name="Material ID")
    name = models.CharField(max_length=100, verbose_name="Name")
    description = models.TextField(max_length=250, blank=True, verbose_name="Description")
    unit = models.ForeignKey(Unit, default=1, on_delete=models.PROTECT, verbose_name="Unit measure")
    material_type = models.ForeignKey(MaterialType, default=1, on_delete=models.PROTECT, verbose_name="Material type")

    
    current_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Current Stock")
    min_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0.00,verbose_name="Minimum Stock Alert Level", help_text="Nivel de stock que dispara la alerta de compra")

    status = models.ForeignKey(Status, default=1, on_delete=models.PROTECT, verbose_name="Status")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name = "Material"
        verbose_name_plural = "Materials"

    def __str__(self):
        return self.id_material

    def add_stock(self, quantity):
        """
        Suma unidades al stock actual.
        Usado en ENTRADAS: compras (PUR), devoluciones, ajustes positivos.
        """
        quantity = Decimal(str(quantity))
        # F() evita race conditions en entorno concurrente
        Material.objects.filter(pk=self.pk).update(
            current_stock=F('current_stock') + quantity
        )
        self.refresh_from_db()

    def deduct_stock(self, quantity):
        """
        Resta unidades al stock actual.
        Usado en SALIDAS: consumo de OT, ventas, ajustes negativos.
        """
        quantity = Decimal(str(quantity))
        Material.objects.filter(pk=self.pk).update(
            current_stock=F('current_stock') - quantity
        )
        self.refresh_from_db()

    def is_below_min_stock(self):
        """Alerta de stock mínimo (RF de compras)."""
        return self.current_stock < self.min_stock