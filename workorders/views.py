import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.db import models, IntegrityError
from django.forms import inlineformset_factory
from django.utils import timezone
from decimal import Decimal

from users.models import UserRole
from inventory.models import MovementType, InventoryMovements
from core.models import Currency
from materials.models import Material

from .models import (
    WorkOrder, WorkOrderMaterial, WorkOrderTask,
    WorkOrderAssignment, WorkOrderDailyConsumption, WorkOrderDailyLabor,
    WorkOrderStatus
)
from .forms import (
    WorkOrderForm, WorkOrderMaterialForm, WorkOrderTaskForm,
    WorkOrderAssignmentForm, WorkOrderDailyConsumptionForm, WorkOrderDailyLaborForm
)


# ==============================================================================
# API ENDPOINTS
# ==============================================================================

@login_required
def get_material_consumption_info(request, work_order_pk, material_id):
    """API endpoint para obtener información de consumo de un material específico en una OT."""
    work_order = get_object_or_404(WorkOrder, pk=work_order_pk)
    material = get_object_or_404(Material, pk=material_id)
    
    estimated = work_order.estimated_materials.filter(material=material).first()
    estimated_qty = estimated.estimated_quantity if estimated else 0
    
    consumed = work_order.daily_consumptions.filter(material=material).aggregate(
        total_consumed=models.Sum('quantity_consumed'),
        total_waste=models.Sum('waste_quantity')
    )
    total_consumed = consumed['total_consumed'] or 0
    total_waste = consumed['total_waste'] or 0
    total_used = total_consumed + total_waste
    
    available = estimated_qty - total_used
    
    data = {
        'material_id': material.id,
        'material_name': material.name,
        'estimated_quantity': float(estimated_qty),
        'consumed_quantity': float(total_consumed),
        'waste_quantity': float(total_waste),
        'total_used': float(total_used),
        'available': float(available),
        'current_stock': float(material.current_stock),
        'min_stock': float(material.min_stock),
        'unit': material.unit.symbol if material.unit else '',
    }
    
    return JsonResponse(data)


# ==============================================================================
# VISTAS PRINCIPALES DE ÓRDENES DE TRABAJO
# ==============================================================================

@login_required
def work_order_list(request):
    """Lista de órdenes de trabajo con filtros y exportación a CSV"""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission == 0:
        return redirect('dashboard')
    
    work_orders = WorkOrder.objects.select_related('customer', 'status').all()
    
    customer = request.GET.get('customer')
    status = request.GET.get('status')
    
    if customer:
        work_orders = work_orders.filter(customer__name__icontains=customer)
    if status:
        work_orders = work_orders.filter(status__name__iexact=status)
    
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="work_orders.csv"'
        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)
        writer.writerow(['OT Number', 'Customer', 'Product', 'Commitment Date', 'Status', 'Estimated Cost', 'Real Cost'])
        
        for wo in work_orders:
            writer.writerow([
                wo.work_order_number,
                wo.customer.name,
                wo.product_description,
                wo.commitment_date,
                wo.status.name,
                wo.estimated_cost,
                wo.real_cost
            ])
        return response
    
    paginator = Paginator(work_orders, 10)
    page_obj = paginator.get_page(request.GET.get('page'))
    
    return render(request, 'workorders/work_order_list.html', {
        'page_obj': page_obj,
        'can_edit': max_permission == 2
    })


@login_required
def work_order_create(request):
    """HU05 - Paso 1: Crear OT con cliente, materiales estimados y tareas."""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_list')
    
    MaterialFormSet = inlineformset_factory(
        WorkOrder, WorkOrderMaterial,
        form=WorkOrderMaterialForm,
        extra=1,  
        can_delete=True
    )
    
    TaskFormSet = inlineformset_factory(
        WorkOrder, WorkOrderTask,
        form=WorkOrderTaskForm,
        extra=1, 
        can_delete=True
    )
    
    if request.method == 'POST':
        form = WorkOrderForm(request.POST)
        material_formset = MaterialFormSet(request.POST, prefix='materials')
        task_formset = TaskFormSet(request.POST, prefix='tasks')
        
        print("="*80)
        print("🔍 DEBUG: VALIDACIÓN DEL FORMULARIO PRINCIPAL")
        print(f"¿Es válido el form principal?: {form.is_valid()}")
        
        if not form.is_valid():
            print("❌ ERRORES DEL FORMULARIO PRINCIPAL:")
            print(form.errors)
            print("📋 DATOS RECIBIDOS (cleaned_data):")
            print(form.cleaned_data)
        print("-" * 80)
        
        if form.is_valid() and material_formset.is_valid() and task_formset.is_valid():
            print("✅ TODOS LOS FORMULARIOS SON VÁLIDOS")
            
            work_order = form.save(commit=False)
            
            # 🔍 DEBUG: Verificar si el cliente se asignó correctamente
            print(f"🔍 WORK ORDER CUSTOMER ID DESPUÉS DE SAVE: {work_order.customer_id}")
            
            work_order.created_by = request.user
            created_status = WorkOrderStatus.objects.get(symbol='CREADA')
            work_order.status = created_status
            work_order.save()
            
            material_formset.instance = work_order
            material_formset.save()
            
            task_formset.instance = work_order
            task_formset.save()
            
            print(f"🎉 OT {work_order.work_order_number} creada exitosamente")
            print(f"📦 Materiales guardados: {work_order.estimated_materials.count()}")
            print(f"📦 Tareas guardadas: {work_order.tasks.count()}")
            print("="*80)
            
            messages.success(request, f'✅ OT {work_order.work_order_number} creada. Ahora asigna el personal.')
            return redirect('workorders:work_order_assign', pk=work_order.pk)
        else:
            print("⚠️ VALIDACIÓN FALLIDA. No se creó la OT.")
            print(f"   - Material formset errors: {material_formset.errors}")
            print(f"   - Task formset errors: {task_formset.errors}")
            print("="*80)
            messages.error(request, '❌ Hubo errores al crear la OT. Revisa los campos marcados en rojo.')
            
    else:
        form = WorkOrderForm()
        material_formset = MaterialFormSet(prefix='materials')
        task_formset = TaskFormSet(prefix='tasks')
    
    return render(request, 'workorders/work_order_form.html', {
        'form': form,
        'material_formset': material_formset,
        'task_formset': task_formset,
        'title': 'Crear Orden de Trabajo (Paso 1 de 2)'
    })


@login_required
def work_order_assign_personnel(request, pk):
    """HU05 - Paso 2: Asignar personal a las tareas de la OT."""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_list')
    
    work_order = get_object_or_404(WorkOrder, pk=pk)
    
    # Guardián: Solo se puede asignar personal si la OT está CREADA
    if not work_order.can_be_edited():
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}'. "
            f"El personal solo puede asignarse en estado 'Creada'."
        )
        return redirect('workorders:work_order_detail', pk=pk)
    
    tasks = work_order.tasks.all()
    
    # ✅ MODIFICADO: Si no hay tareas, mostrar mensaje pero permitir continuar
    if not tasks.exists():
        messages.warning(
            request, 
            f'⚠️ La OT {work_order.work_order_number} no tiene tareas definidas. '
            f'Puedes asignar personal más tarde desde el detalle de la OT.'
        )
        return redirect('workorders:work_order_detail', pk=pk)
    
    if request.method == 'POST':
        assignments_created = 0
        assignments_updated = 0
        
        for task in tasks:
            worker_ids = request.POST.getlist(f'task_{task.pk}_workers')
            
            for worker_id in worker_ids:
                if worker_id:
                    assignment, created = WorkOrderAssignment.objects.update_or_create(
                        work_order=work_order,
                        worker_id=worker_id,
                        defaults={'task': task}
                    )
                    
                    if created:
                        assignments_created += 1
                    else:
                        assignments_updated += 1
        
        if assignments_created > 0 or assignments_updated > 0:
            msg_parts = []
            if assignments_created > 0:
                msg_parts.append(f'{assignments_created} new assignments created')
            if assignments_updated > 0:
                msg_parts.append(f'{assignments_updated} existing assignments updated')
            messages.success(request, f'✅ {", ".join(msg_parts)}.')
        else:
            messages.info(request, 'No assignments were registered.')
        
        return redirect('workorders:work_order_detail', pk=work_order.pk)
    
    from django.contrib.auth import get_user_model
    User = get_user_model()
    active_workers = User.objects.filter(is_active=True).order_by('username')
    
    return render(request, 'workorders/work_order_assign.html', {
        'work_order': work_order,
        'tasks': tasks,
        'workers': active_workers,
        'title': f'Asignar Personal - OT {work_order.work_order_number}'
    })


@login_required
def work_order_detail(request, pk):
    """Detalle completo de una orden de trabajo"""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission == 0:
        return redirect('dashboard')
    
    work_order = get_object_or_404(
        WorkOrder.objects.select_related('customer', 'status', 'location'),
        pk=pk
    )

    all_assignments = work_order.assignments.select_related('worker').all()

    tasks_data = []
    for task in work_order.tasks.all():
        workers = [assign.worker for assign in all_assignments if assign.task_id == task.pk]
        
        tasks_data.append({
            'task': task,
            'workers': workers
        })
    
    return render(request, 'workorders/work_order_detail.html', {
        'work_order': work_order,
        'materials': work_order.estimated_materials.select_related('material').all(),
        'tasks_data': tasks_data,
        'consumptions': work_order.daily_consumptions.select_related('material').all(),
        'labor_records': work_order.daily_labor.select_related('worker').all(),
        'can_edit': max_permission == 2,
        'deviation': work_order.calculate_deviation_percentage(),
        'has_alert': work_order.has_cost_deviation_alert()
    })


@login_required
def work_order_edit(request, pk):
    print("="*60)
    print(f"🚀 ENTRANDO A work_order_edit para OT #{pk}")
    print(f"📋 Método: {request.method}")
    print("="*60)
    
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    print(f"✅ Paso 1: max_permission = {max_permission}")
    
    if max_permission < 2:
        print(f"❌ Permisos insuficientes, redirigiendo...")
        return redirect('workorders:work_order_list')
    
    work_order = get_object_or_404(WorkOrder, pk=pk)
    print(f"✅ Paso 2: work_order obtenido = {work_order.work_order_number}")
    
    # Guardián: Solo editable en estado CREADA
    print(f"✅ Paso 3: Verificando guardián...")
    print(f"   - work_order.status = {work_order.status}")
    print(f"   - work_order.status.symbol = {work_order.status.symbol}")
    print(f"   - can_be_edited() = {work_order.can_be_edited()}")
    
    if not work_order.can_be_edited():
        print(f"❌ Guardián bloqueó la edición, redirigiendo...")
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}' "
            f"y no puede ser editada. Solo las OT en estado 'Creada' son editables."
        )
        return redirect('workorders:work_order_detail', pk=pk)
    
    print(f"✅ Paso 4: Guardián aprobado, creando formsets...")
    
    
    MaterialFormSet = inlineformset_factory(
        WorkOrder, WorkOrderMaterial,
        form=WorkOrderMaterialForm,
        extra=1,
        can_delete=True
    )
    
    TaskFormSet = inlineformset_factory(
        WorkOrder, WorkOrderTask,
        form=WorkOrderTaskForm,
        extra=1,
        can_delete=True
    )
    
    print(f"✅ Paso 5: Formsets creados")
    
    if request.method == 'POST':
        print(f"✅ Paso 6: Procesando POST...")
        
        form = WorkOrderForm(request.POST, instance=work_order)
        material_formset = MaterialFormSet(request.POST, instance=work_order, prefix='materials')
        task_formset = TaskFormSet(request.POST, instance=work_order, prefix='tasks')
        
        print(f"✅ Paso 7: Formularios instanciados")
        print(f"   - form.is_valid() = {form.is_valid()}")
        print(f"   - material_formset.is_valid() = {material_formset.is_valid()}")
        print(f"   - task_formset.is_valid() = {task_formset.is_valid()}")
        
        if not form.is_valid():
            print(f"❌ Errores en form principal: {form.errors}")
        
        if not material_formset.is_valid():
            print(f"❌ Errores en material_formset: {material_formset.errors}")
        
        if not task_formset.is_valid():
            print(f"❌ Errores en task_formset: {task_formset.errors}")
        
        if form.is_valid() and material_formset.is_valid() and task_formset.is_valid():
            print(f"✅ Paso 8: Todos válidos, guardando...")
            form.save()
            material_formset.save()
            task_formset.save()
            
            print(f"✅ OT {work_order.work_order_number} actualizada exitosamente")
            print("="*60)
            
            messages.success(request, f'✅ OT {work_order.work_order_number} actualizada exitosamente')
            return redirect('workorders:work_order_detail', pk=work_order.pk)
        else:
            print(f"⚠️ Validación fallida. No se guardaron los cambios.")
            print("="*60)
            messages.error(
                request, 
                '❌ Hubo errores al guardar la OT. Revisa los campos marcados en rojo abajo.'
            )
    else:
        print(f"✅ Paso 6 (GET): Renderizando formulario vacío...")
        form = WorkOrderForm(instance=work_order)
        material_formset = MaterialFormSet(instance=work_order, prefix='materials')
        task_formset = TaskFormSet(instance=work_order, prefix='tasks')
    
    print(f"✅ Paso 9: Renderizando template...")
    return render(request, 'workorders/work_order_form.html', {
        'form': form,
        'material_formset': material_formset,
        'task_formset': task_formset,
        'work_order': work_order,
        'title': 'Editar Orden de Trabajo'
    })


@login_required
def work_order_close(request, pk):
    """HU06 - Cierre de OT con pantalla de confirmación."""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_list')
    
    work_order = get_object_or_404(
        WorkOrder.objects.select_related('customer', 'status', 'location'),
        pk=pk
    )
    
    # ✅ NUEVO GUARDIÁN: Solo se puede cerrar si está EN_PROCESO
    # (Reemplaza la validación antigua que solo verificaba COMPLETED)
    if not work_order.can_register_activity():
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}'. "
            f"Solo se pueden cerrar OT en estado 'En Proceso'."
        )
        return redirect('workorders:work_order_detail', pk=pk)
    
    if request.method == 'POST':
        work_order.real_cost = work_order.calculate_real_cost()
        work_order.closing_date = timezone.now().date()
        
        completed_status = get_object_or_404(WorkOrderStatus, symbol='COMPLETADA')
        work_order.status = completed_status
        work_order.save()
        
        if work_order.has_cost_deviation_alert():
            deviation = work_order.calculate_deviation_percentage()
            messages.warning(
                request,
                f'⚠️ OT {work_order.work_order_number} cerrada con desviación de {deviation:.2f}% (>15%)'
            )
        else:
            messages.success(request, f'✅ OT {work_order.work_order_number} cerrada exitosamente')
        
        return redirect('workorders:work_order_detail', pk=work_order.pk)
    
    # GET: Mostrar pantalla de confirmación con resumen
    consumptions = work_order.daily_consumptions.select_related('material').all()
    labor_records = work_order.daily_labor.select_related('worker').all()
    
    total_material_cost = sum(c.total_cost() for c in consumptions)
    total_labor_cost = sum(l.total_cost() for l in labor_records)
    total_waste_cost = sum(
        (c.waste_quantity * c.unit_cost) for c in consumptions if c.waste_quantity
    )
    
    labor_by_worker = {}
    for labor in labor_records:
        worker_name = labor.worker.username
        if worker_name not in labor_by_worker:
            labor_by_worker[worker_name] = {
                'regular_hours': 0,
                'overtime_hours': 0,
                'total_cost': 0,
            }
        labor_by_worker[worker_name]['regular_hours'] += labor.regular_hours
        labor_by_worker[worker_name]['overtime_hours'] += labor.overtime_hours
        labor_by_worker[worker_name]['total_cost'] += labor.total_cost()
    
    return render(request, 'workorders/work_order_close_confirm.html', {
        'work_order': work_order,
        'consumptions': consumptions,
        'labor_records': labor_records,
        'labor_by_worker': labor_by_worker,
        'total_material_cost': total_material_cost,
        'total_labor_cost': total_labor_cost,
        'total_waste_cost': total_waste_cost,
        'real_cost': total_material_cost + total_labor_cost,
        'deviation': work_order.calculate_deviation_percentage(),
        'has_alert': work_order.has_cost_deviation_alert(),
    })


@login_required
def work_order_release(request, pk):
    """
    Liberar OT de CREADA a EN_PROCESO.
    Solo se puede liberar si la OT está en estado CREADA.
    """
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_list')
    
    work_order = get_object_or_404(WorkOrder, pk=pk)
    
    # Validar que la OT esté en estado CREADA
    if work_order.status.symbol != 'CREADA':
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}'. "
            f"Solo se pueden liberar OT en estado 'Creada'."
        )
        return redirect('workorders:work_order_detail', pk=pk)
    
    if request.method == 'POST':
        try:
            work_order.release_to_production()
            messages.success(
                request, 
                f'✅ OT {work_order.work_order_number} liberada a producción. '
                f'Ahora puedes registrar consumos y horas.'
            )
        except ValueError as e:
            messages.error(request, f'❌ Error: {str(e)}')
        
        return redirect('workorders:work_order_detail', pk=pk)
    
    # Si no es POST, redirigir al detalle
    return redirect('workorders:work_order_detail', pk=pk)


@login_required
def work_order_cancel(request, pk):
    """
    Cancelar OT con motivo obligatorio.
    Solo se puede cancelar si la OT no está en estado terminal.
    """
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_list')
    
    work_order = get_object_or_404(WorkOrder, pk=pk)
    
    # Validar que la OT no esté en estado terminal
    if work_order.is_terminal_state():
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}' "
            f"y no puede ser cancelada."
        )
        return redirect('workorders:work_order_detail', pk=pk)
    
    if request.method == 'POST':
        reason = request.POST.get('cancellation_reason', '').strip()
        
        if not reason:
            messages.error(request, '❌ El motivo de cancelación es obligatorio.')
            return redirect('workorders:work_order_detail', pk=pk)
        
        try:
            work_order.cancel(reason, request.user)
            messages.success(
                request, 
                f'✅ OT {work_order.work_order_number} cancelada exitosamente.'
            )
        except ValueError as e:
            messages.error(request, f'❌ Error: {str(e)}')
        
        return redirect('workorders:work_order_detail', pk=pk)
    
    # Si no es POST, redirigir al detalle
    return redirect('workorders:work_order_detail', pk=pk)

# ==============================================================================
# VISTAS DE REGISTRO DIARIO (CONSUMOS Y MANO DE OBRA)
# ==============================================================================

@login_required
def daily_consumption_create(request, work_order_pk):
    """Registrar consumo diario de múltiples materiales (RF02, CA02.1 a CA02.5, CA03.1)"""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_detail', pk=work_order_pk)
    
    work_order = get_object_or_404(WorkOrder, pk=work_order_pk)
    
    # ✅ NUEVO GUARDIÁN: Solo se registran consumos si la OT está EN_PROCESO
    if not work_order.can_register_activity():
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}'. "
            f"Solo se permiten registros de consumo en estado 'En Proceso'."
        )
        return redirect('workorders:work_order_detail', pk=work_order_pk)
    
    estimated_materials = work_order.estimated_materials.select_related('material__unit').all()
    
    if not estimated_materials.exists():
        messages.warning(request, 'No hay materiales asignados a esta OT.')
        return redirect('workorders:work_order_detail', pk=work_order_pk)
    
    if request.method == 'POST':
        consumptions_registered = 0
        errors = []
        
        for est_material in estimated_materials:
            material = est_material.material
            
            quantity_str = request.POST.get(f'quantity_{material.pk}', '0')
            waste_str = request.POST.get(f'waste_{material.pk}', '0')
            unit_cost_str = request.POST.get(f'unit_cost_{material.pk}', '0')
            notes = request.POST.get(f'notes_{material.pk}', '')
            
            try:
                quantity = Decimal(quantity_str) if quantity_str else Decimal('0')
                waste = Decimal(waste_str) if waste_str else Decimal('0')
                unit_cost = Decimal(unit_cost_str) if unit_cost_str else Decimal('0')
            except Exception as e:
                errors.append(f'Valores inválidos para {material.name}')
                continue
            
            if quantity == 0 and waste == 0:
                continue
            
            total_deduction = quantity + waste
            
            if material.current_stock < total_deduction:
                errors.append(f"❌ Stock insuficiente para '{material.name}' (Disp: {material.current_stock})")
                continue
            
            try:
                consumption = WorkOrderDailyConsumption.objects.create(
                    work_order=work_order,
                    consumption_date=timezone.now().date(),
                    material=material,
                    quantity_consumed=quantity,
                    unit_cost=unit_cost,
                    waste_quantity=waste,
                    notes=notes,
                    created_by=request.user
                )
                
                material.deduct_stock(total_deduction)
                material.refresh_from_db()
                
                try:
                    movement_type = MovementType.objects.get(symbol__iexact='WO_CONS')
                except MovementType.DoesNotExist:
                    movement_type = MovementType.objects.first()
                
                default_currency = Currency.objects.first()
                
                InventoryMovements.objects.create(
                    id_inventory_movement=f"WO-CONS-{consumption.pk:06d}",
                    id_location=work_order.location,
                    id_material=material,
                    quantity=total_deduction,
                    unit_type=material.unit,
                    price=unit_cost,
                    currency=default_currency,
                    movement_type=movement_type,
                    created_by=request.user
                )
                
                consumptions_registered += 1
                
                if material.current_stock <= material.min_stock:
                    messages.warning(
                        request,
                        f"⚠️ ALERTA: '{material.name}' bajo stock mínimo ({material.min_stock}). Actual: {material.current_stock}"
                    )
                    
            except IntegrityError as e:
                errors.append(f"⚠️ Ya existe un consumo de '{material.name}' para hoy.")
            except Exception as e:
                errors.append(f'Error al registrar {material.name}: {str(e)}')
        
        work_order.real_cost = work_order.calculate_real_cost()
        work_order.save()
        
        if consumptions_registered > 0:
            messages.success(request, f'✅ {consumptions_registered} consumo(s) registrado(s)')
        else:
            messages.warning(request, '⚠️ No se registró ningún consumo. Revisa los mensajes de error.')
        
        if errors:
            for error in errors:
                messages.error(request, error)
        
        return redirect('workorders:work_order_detail', pk=work_order_pk)
    
    # GET
    materials_info = []
    for est_material in estimated_materials:
        material = est_material.material
        
        consumed = work_order.daily_consumptions.filter(material=material).aggregate(
            total_consumed=models.Sum('quantity_consumed'),
            total_waste=models.Sum('waste_quantity')
        )
        total_consumed = consumed['total_consumed'] or 0
        total_waste = consumed['total_waste'] or 0
        total_used = total_consumed + total_waste
        
        materials_info.append({
            'estimated_material': est_material,
            'material': material,
            'estimated_qty': est_material.estimated_quantity,
            'consumed_qty': total_consumed,
            'waste_qty': total_waste,
            'available': est_material.estimated_quantity - total_used,
            'current_stock': material.current_stock,
            'min_stock': material.min_stock,
            'unit': material.unit.symbol if material.unit else '',
        })
    
    return render(request, 'workorders/consumption_form.html', {
        'work_order': work_order,
        'materials_info': materials_info,
        'title': 'Registrar Consumo Diario'
    })


@login_required
def daily_labor_create(request, work_order_pk):
    """Registrar horas trabajadas diarias"""
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(
        max_permission=models.Max('role__workorders')
    )['max_permission'] or 0
    
    if max_permission < 2:
        return redirect('workorders:work_order_detail', pk=work_order_pk)
    
    work_order = get_object_or_404(WorkOrder, pk=work_order_pk)
    
    # ✅ NUEVO GUARDIÁN: Solo se registran horas si la OT está EN_PROCESO
    if not work_order.can_register_activity():
        messages.error(
            request, 
            f"La OT {work_order.work_order_number} está en estado '{work_order.status.name}'. "
            f"Solo se permiten registros de horas en estado 'En Proceso'."
        )
        return redirect('workorders:work_order_detail', pk=work_order_pk)
    
    if request.method == 'POST':
        form = WorkOrderDailyLaborForm(request.POST)
        if form.is_valid():
            labor = form.save(commit=False)
            labor.work_order = work_order
            labor.created_by = request.user
            labor.save()

            work_order.real_cost = work_order.calculate_real_cost()
            work_order.save()
            
            messages.success(request, '✅ Horas registradas exitosamente')
            return redirect('workorders:work_order_detail', pk=work_order_pk)
    else:
        form = WorkOrderDailyLaborForm()
    
    return render(request, 'workorders/labor_form.html', {
        'form': form,
        'work_order': work_order,
        'title': 'Registrar Horas Trabajadas'
    })