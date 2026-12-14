"""Pruebas del módulo de compras.

Cubre la numeración visible de las órdenes de compra (HU03 / RF06).

`NumeracionOrdenCompraTests` queda **en rojo a propósito**: documenta un defecto
del código de producción, no un error de la prueba. El valor esperado ('11') es
el que exige la regla de negocio; el código actual devuelve '10'.
"""

import datetime
import json

from django.test import TestCase
from django.urls import reverse

from core.models import Country, Currency, Status
from materials.models import Material, MaterialType, Unit
from purchases.models import OrderStatus, PurchaseOrder
from suppliers.models import Supplier
from users.models import User


class NumeracionOrdenCompraTests(TestCase):
    """El número visible de la OC debe continuar la serie y no repetirse.

    `PurchaseOrder.id_purchase_order` es un `CharField` y el siguiente número se
    calcula con `Max('id_purchase_order')` (purchases/views.py:178). `Max` sobre
    texto ordena alfabéticamente: con las órdenes '9' y '10' ya registradas
    devuelve '9', así que la orden nueva vuelve a numerarse '10' y se duplica.

    Caso reproducido en la base de desarrollo: 8 órdenes con el número '10'.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='logistica', password='Prueba.2026',
        )
        cls.status_material = Status.objects.create(name='Activo')
        cls.country = Country.objects.create(name='Chile', iso_code='CL')
        cls.currency = Currency.objects.create(
            name='Peso chileno', iso_code='CLP', symbol='CLP',
        )
        cls.supplier = Supplier.objects.create(
            id_supplier='S-1',
            name='Papeles del Sur',
            tax_id='76123456-7',
            country=cls.country,
            state_province='RM',
            city='Santiago',
            address='Calle 1',
            zip_code=8320000,
            phone='+56911111111',
            email='ventas@papeles.cl',
            contact_name='Ana',
            contact_role='Ventas',
            category='Papel',
            payment_terms='30 días',
            currency=cls.currency,
            payment_method='Transferencia',
            bank_account='000',
            status='Activo',
        )
        cls.unit = Unit.objects.create(name='Unidad', symbol='UN')
        cls.material_type = MaterialType.objects.create(name='Papel', symbol='PAP')
        cls.material = Material.objects.create(
            id_material='M-1',
            name='Papel Bond 75g',
            unit=cls.unit,
            material_type=cls.material_type,
            current_stock=0,
            min_stock=0,
            status=cls.status_material,
        )
        cls.order_status = OrderStatus.objects.create(
            name='Confirmada', symbol='CONFIRMED',
        )

        # Historia ya registrada: la serie llegó a '9' y a '10'.
        for numero, fecha in (
            ('9', datetime.date(2026, 12, 8)),
            ('10', datetime.date(2026, 12, 9)),
        ):
            PurchaseOrder.objects.create(
                id_purchase_order=numero,
                id_supplier=cls.supplier,
                estimated_delivery_date=fecha,
                status=cls.order_status,
                created_by=cls.user,
            )

    def test_orden_nueva_continua_la_serie_no_repite_el_10(self):
        """Con '9' y '10' registradas, la siguiente OC debe numerarse '11'."""
        self.client.force_login(self.user)

        payload = {
            'id_supplier': self.supplier.id_supplier,
            'estimated_delivery_date': '2026-12-31',
            'lines': [
                {
                    'id_material': self.material.id_material,
                    'unit_material': self.unit.symbol,
                    'currency_supplier': self.currency.symbol,
                    'quantity': 10,
                    'price': 1000,
                    'position': 1,
                },
            ],
        }
        respuesta = self.client.post(
            reverse('purchases:create_purchase_order'),
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        numero_nuevo = respuesta.json()['id_purchase_order']

        self.assertEqual(
            numero_nuevo,
            '11',
            msg=(
                'La numeración quedó pegada: se esperaba "11" y se generó '
                f'"{numero_nuevo}". `Max()` sobre un CharField compara texto '
                "('9' > '10'); usar un secuenciador de base de datos o "
                "cast numérico, y `unique=True` en el campo."
            ),
        )
        self.assertEqual(
            PurchaseOrder.objects.filter(id_purchase_order='11').count(),
            1,
            msg='La orden nueva no aparece con el número 11.',
        )
