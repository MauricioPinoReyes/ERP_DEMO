from django import forms
from .models import (
    WorkOrder, WorkOrderMaterial, WorkOrderTask,
    WorkOrderAssignment, WorkOrderDailyConsumption, WorkOrderDailyLabor
)

from materials.models import Material
from django.forms import inlineformset_factory

class WorkOrderForm(forms.ModelForm):
    class Meta:
        model = WorkOrder
        fields = [
            'work_order_number', 'customer', 'product_description', 'quantity',
            'commitment_date', 'estimated_cost', 'status', 'location', 'notes'
        ]
        widgets = {
            'commitment_date': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }


class WorkOrderMaterialForm(forms.ModelForm):
    class Meta:
        model = WorkOrderMaterial
        fields = ['material', 'estimated_quantity', 'unit_cost']


class WorkOrderTaskForm(forms.ModelForm):
    class Meta:
        model = WorkOrderTask
        fields = ['task_name', 'description', 'estimated_hours', 'position']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 2}),
        }


class WorkOrderAssignmentForm(forms.ModelForm):
    class Meta:
        model = WorkOrderAssignment
        fields = ['worker', 'task']


class WorkOrderDailyConsumptionForm(forms.ModelForm):
    """
    Formulario de consumo diario que filtra materiales por OT
    y muestra información de estimado vs consumido.
    """
    class Meta:
        model = WorkOrderDailyConsumption
        fields = ['consumption_date', 'material', 'quantity_consumed', 'unit_cost', 'waste_quantity', 'notes']
        widgets = {
            'consumption_date': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }
    
    def __init__(self, *args, **kwargs):
        # ✅ Extraer work_order de los kwargs
        self.work_order = kwargs.pop('work_order', None)
        super().__init__(*args, **kwargs)
        
        # ✅ Filtrar materiales solo los asignados a esta OT
        if self.work_order:
            estimated_materials = self.work_order.estimated_materials.values_list('material_id', flat=True)
            self.fields['material'].queryset = Material.objects.filter(id__in=estimated_materials)
            self.fields['material'].label = 'Material (solo materiales asignados a esta OT)'


class WorkOrderDailyLaborForm(forms.ModelForm):
    class Meta:
        model = WorkOrderDailyLabor
        fields = ['labor_date', 'worker', 'regular_hours', 'overtime_hours', 'hourly_rate']
        widgets = {
            'labor_date': forms.DateInput(attrs={'type': 'date'}),
        }




# Formset para consumos múltiples
WorkOrderDailyConsumptionFormSet = inlineformset_factory(
    WorkOrder,
    WorkOrderDailyConsumption,
    form=WorkOrderDailyConsumptionForm,
    extra=0,  # No agregar filas vacías extra
    can_delete=False,  # No permitir eliminar (los consumos ya registrados no se borran aquí)
)        