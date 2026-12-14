"""Pruebas del módulo de órdenes de trabajo.

Cubre tres bloques:
  1. Máquina de estados (HU05/HU06): transiciones y guardas por acción.
  2. Flujo crítico: consumo diario, descuento de stock, movimiento de inventario
     y cálculo del costo real al cierre (RF02, RF08, RF09).
  3. Ejecución del presupuesto (HU06/RF09): la alerta aplica cuando el costo real
     queda en 85 % o menos del costo estimado.
"""

import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from core.models import Currency, Status
from customers.models import Customer
from inventory.models import InventoryMovements, LocationInventory, MovementType
from materials.models import Material, MaterialType, Unit
from users.models import Role, User, UserRole
from workorders.models import (
    WorkOrder,
    WorkOrderDailyConsumption,
    WorkOrderDailyLabor,
    WorkOrderMaterial,
    WorkOrderStatus,
)

ESTADOS = ('CREADA', 'EN_PROCESO', 'COMPLETADA', 'CANCELADA')


class WorkOrderFixtureMixin:
    """Datos mínimos para operar una OT de punta a punta."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='logistica', password='Prueba.2026')
        cls.role = Role.objects.create(
            role_name='Encargado de Logística', workorders=2, inventory=2,
        )
        UserRole.objects.create(user_id=cls.user, role=cls.role)

        cls.statuses = {
            symbol: WorkOrderStatus.objects.create(name=symbol.title(), symbol=symbol)
            for symbol in ESTADOS
        }
        cls.core_status = Status.objects.create(name='Activo')
        cls.currency = Currency.objects.create(name='Peso chileno', iso_code='CLP', symbol='$')
        cls.movement_type = MovementType.objects.create(
            name='Work Order Consumption', symbol='WO_CONS',
        )
        cls.location = LocationInventory.objects.create(
            id_location='L1', name='Planta', code='L1', status=cls.core_status,
        )
        cls.unit = Unit.objects.create(name='Unidad', symbol='UN')
        cls.material_type = MaterialType.objects.create(name='Papel', symbol='PAP')
        cls.material = Material.objects.create(
            id_material='M1', name='Papel Bond 75g', unit=cls.unit,
            material_type=cls.material_type, current_stock=Decimal('100.00'),
            min_stock=Decimal('10.00'), status=cls.core_status,
        )
        cls.customer = Customer.objects.create(
            id_customer='C1', name='Imprenta Cliente', tax_id='76123456-7',
            country='Chile', state_province='RM', city='Santiago', address='Calle 1',
            zip_code='8320000', phone='+56911111111', email='cliente@ejemplo.cl',
            contact_name='Ana', contact_role='Compras', category='Retail',
            payment_terms='30 días', currency='CLP', payment_method='Transferencia',
            bank_account='000', status='Activo',
        )

    def crear_ot(self, symbol='CREADA', numero='OT-TEST-001', costo_estimado='500.00'):
        ot = WorkOrder.objects.create(
            work_order_number=numero,
            customer=self.customer,
            product_description='Afiches 50x70',
            quantity=100,
            commitment_date=datetime.date(2026, 12, 31),
            estimated_cost=Decimal(costo_estimado),
            status=self.statuses[symbol],
            location=self.location,
            created_by=self.user,
        )
        WorkOrderMaterial.objects.create(
            work_order=ot, material=self.material,
            estimated_quantity=Decimal('50.00'), unit_cost=Decimal('2.00'),
        )
        return ot


class EstadoInicialTests(WorkOrderFixtureMixin, TestCase):
    def test_ot_sin_estado_explicito_queda_en_creada(self):
        """El `default=1` del FK status apunta a la primera fila insertada.

        Es frágil: solo funciona si CREADA es la fila con pk=1.
        """
        ot = WorkOrder.objects.create(
            work_order_number='OT-DEFAULT',
            customer=self.customer,
            product_description='Sin estado explícito',
            quantity=1,
            commitment_date=datetime.date(2026, 12, 31),
            location=self.location,
        )
        self.assertEqual(ot.status.symbol, 'CREADA')


class MaquinaDeEstadosTests(WorkOrderFixtureMixin, TestCase):
    def test_guardas_por_estado(self):
        creada = self.crear_ot('CREADA', 'OT-T1')
        proceso = self.crear_ot('EN_PROCESO', 'OT-T2')
        completada = self.crear_ot('COMPLETADA', 'OT-T3')

        self.assertTrue(creada.can_be_edited())
        self.assertFalse(creada.can_register_activity())
        self.assertFalse(creada.is_terminal_state())

        self.assertFalse(proceso.can_be_edited())
        self.assertTrue(proceso.can_register_activity())

        self.assertTrue(completada.is_terminal_state())
        self.assertFalse(completada.can_be_cancelled())

    def test_liberar_pasa_a_en_proceso(self):
        ot = self.crear_ot('CREADA', 'OT-T4')
        ot.release_to_production()
        ot.refresh_from_db()
        self.assertEqual(ot.status.symbol, 'EN_PROCESO')

    def test_liberar_dos_veces_falla(self):
        ot = self.crear_ot('CREADA', 'OT-T5')
        ot.release_to_production()
        with self.assertRaises(ValueError):
            ot.release_to_production()

    def test_cancelar_sin_motivo_falla(self):
        ot = self.crear_ot('CREADA', 'OT-T6')
        with self.assertRaises(ValueError):
            ot.cancel('   ', self.user)

    def test_cancelar_guarda_motivo_y_fecha(self):
        ot = self.crear_ot('CREADA', 'OT-T7')
        ot.cancel('Cliente desistió', self.user)
        ot.refresh_from_db()
        self.assertEqual(ot.status.symbol, 'CANCELADA')
        self.assertEqual(ot.cancellation_reason, 'Cliente desistió')
        self.assertIsNotNone(ot.closing_date)

    def test_no_se_puede_cancelar_una_completada(self):
        ot = self.crear_ot('COMPLETADA', 'OT-T8')
        with self.assertRaises(ValueError):
            ot.cancel('tarde', self.user)

class CostoManoDeObraTests(WorkOrderFixtureMixin, TestCase):
    def test_hora_extra_se_valoriza_con_recargo(self):
        ot = self.crear_ot('EN_PROCESO', 'OT-M2')
        labor = WorkOrderDailyLabor.objects.create(
            work_order=ot,
            labor_date=datetime.date(2026, 12, 12),
            worker=self.user,
            regular_hours=Decimal('0.00'),
            overtime_hours=Decimal('1.00'),
            hourly_rate=Decimal('3750.00'),
        )
        self.assertEqual(labor.total_cost(), Decimal('5625.00'))


class GuardasDeVistaTests(WorkOrderFixtureMixin, TestCase):
    def setUp(self):
        self.client.force_login(self.user)

    def test_no_se_registra_consumo_en_creada(self):
        ot = self.crear_ot('CREADA', 'OT-V1')
        respuesta = self.client.post(
            reverse('workorders:daily_consumption_create', args=[ot.pk]),
            data={},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(WorkOrderDailyConsumption.objects.count(), 0)

    def test_no_se_cierra_una_creada(self):
        ot = self.crear_ot('CREADA', 'OT-V2')
        respuesta = self.client.post(reverse('workorders:work_order_close', args=[ot.pk]))
        self.assertEqual(respuesta.status_code, 302)
        ot.refresh_from_db()
        self.assertEqual(ot.status.symbol, 'CREADA')


class FlujoCriticoTests(WorkOrderFixtureMixin, TestCase):
    def setUp(self):
        self.client.force_login(self.user)
        self.ot = self.crear_ot('EN_PROCESO', 'OT-F1')

    def _post_consumo(self, cantidad, merma='0', costo='2.00'):
        return self.client.post(
            reverse('workorders:daily_consumption_create', args=[self.ot.pk]),
            data={
                f'quantity_{self.material.pk}': cantidad,
                f'waste_{self.material.pk}': merma,
                f'unit_cost_{self.material.pk}': costo,
                f'notes_{self.material.pk}': 'consumo de prueba',
            },
            follow=True,
        )

    @staticmethod
    def _mensajes(respuesta):
        return [str(m) for m in respuesta.context['messages']]

    def test_consumo_descuenta_stock_y_registra_movimiento(self):
        self._post_consumo('10')

        self.material.refresh_from_db()
        self.assertEqual(self.material.current_stock, Decimal('90.00'))

        consumo = WorkOrderDailyConsumption.objects.get(work_order=self.ot)
        self.assertEqual(consumo.quantity_consumed, Decimal('10'))

        movimiento = InventoryMovements.objects.get(movement_type=self.movement_type)
        self.assertEqual(movimiento.quantity, 10)

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.real_cost, Decimal('20.00'))

    def test_consumo_alerta_cuando_baja_del_minimo(self):
        self.material.current_stock = Decimal('15.00')
        self.material.save(update_fields=['current_stock'])

        respuesta = self._post_consumo('10')

        self.material.refresh_from_db()
        self.assertTrue(self.material.is_below_min_stock())
        mensajes = [m.lower() for m in self._mensajes(respuesta)]
        self.assertTrue(
            any('stock m' in m and 'nimo' in m for m in mensajes),
            msg=f'Mensajes recibidos: {mensajes}',
        )

    def test_cierre_calcula_costo_real_y_marca_completada(self):
        self.ot.estimated_cost = Decimal('20.00')  # sin desviación: 20 real vs 20 estimado
        self.ot.save(update_fields=['estimated_cost'])
        self._post_consumo('10')

        self.client.post(reverse('workorders:work_order_close', args=[self.ot.pk]))

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.status.symbol, 'COMPLETADA')
        self.assertEqual(self.ot.real_cost, Decimal('20.00'))
        self.assertIsNotNone(self.ot.closing_date)
        self.assertFalse(self.ot.has_cost_deviation_alert())

    def test_cierre_alerta_cuando_el_costo_real_no_supera_el_85_por_ciento(self):
        self.ot.estimated_cost = Decimal('30.00')  # 20 real vs 30 estimado = 66,7 %
        self.ot.save(update_fields=['estimated_cost'])
        self._post_consumo('10')

        respuesta = self.client.post(
            reverse('workorders:work_order_close', args=[self.ot.pk]), follow=True,
        )

        mensajes = [m.lower() for m in self._mensajes(respuesta)]
        self.assertTrue(
            any('desviaci' in m for m in mensajes),
            msg=f'Mensajes recibidos: {mensajes}',
        )

    def test_cierre_duplicado_no_sobrescribe_el_cierre(self):
        """El cierre es idempotente: la segunda confirmación se rechaza por la
        guarda de estado dentro de la transacción."""
        self._post_consumo('10')
        self.client.post(reverse('workorders:work_order_close', args=[self.ot.pk]))

        self.ot.refresh_from_db()
        fecha_cierre = self.ot.closing_date
        costo = self.ot.real_cost

        respuesta = self.client.post(
            reverse('workorders:work_order_close', args=[self.ot.pk]), follow=True,
        )

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.status.symbol, 'COMPLETADA')
        self.assertEqual(self.ot.closing_date, fecha_cierre)
        self.assertEqual(self.ot.real_cost, costo)
        mensajes = [m.lower() for m in self._mensajes(respuesta)]
        self.assertTrue(any('en proceso' in m for m in mensajes), msg=mensajes)


class EjecucionPresupuestariaTests(WorkOrderFixtureMixin, TestCase):
    """Regla de alerta por ejecución del presupuesto (HU06/RF09).

    El dueño fijó el umbral el 13-12-2026: se alerta cuando el costo real queda
    en **85 % o menos** del costo estimado (desviación favorable de 15 % o más),
    no cuando se excede el presupuesto. El indicador que se muestra es la
    ejecución del presupuesto: `costo_real / costo_estimado * 100`.

    `has_cost_deviation_alert()` compara `abs(desviación) > 15`, así que hoy
    alerta en ambos sentidos: el segundo test de la clase falla a propósito.
    """

    def crear_ot_con_costos(self, numero, estimado, real):
        ot = self.crear_ot('CREADA', numero, costo_estimado=estimado)
        ot.real_cost = Decimal(real)
        return ot

    def test_alerta_cuando_el_costo_real_no_supera_el_85_por_ciento(self):
        ot = self.crear_ot_con_costos('OT-D1', '1000.00', '100.00')  # 10 % del presupuesto
        self.assertTrue(ot.has_cost_deviation_alert())

    def test_sin_alerta_cuando_el_costo_real_supera_el_presupuestado(self):
        """Ejecución del 200 % del presupuesto: no debe alertar."""
        ot = self.crear_ot_con_costos('OT-D2', '100.00', '200.00')
        self.assertFalse(
            ot.has_cost_deviation_alert(),
            msg=(
                'La OT costó 200 con un presupuesto de 100 (+100 %) y la alerta '
                'se disparó. El requisito la limita a una ejecución del 85 % o '
                'menos del presupuesto; `abs()` en '
                '`has_cost_deviation_alert()` también alerta cuando el costo se '
                'excede.'
            ),
        )

    def test_sin_alerta_cuando_la_ejecucion_supera_el_85_por_ciento(self):
        ot = self.crear_ot_con_costos('OT-D3', '100.00', '90.00')  # 90 % del presupuesto
        self.assertFalse(ot.has_cost_deviation_alert())
