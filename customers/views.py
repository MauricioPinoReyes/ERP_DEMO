from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import Customer
from .forms import CustomerForm, CsvUploadForm
from django.core.paginator import Paginator
from django.http import HttpResponse
import csv
import re
import io
from django.db import models
from users.models import UserRole
from django.contrib import messages

# Create your views here.
@login_required
def customers_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission == 0:
        return redirect('dashboard')
    
    customers_list = Customer.objects.all()

    id_customer = request.GET.get('id_customer')
    name = request.GET.get('name')
    country = request.GET.get('country')
    status = request.GET.get('status')

    if id_customer:
        customers_list = customers_list.filter(id_customer__icontains=id_customer)
    if name:
        customers_list = customers_list.filter(name__icontains=name)    
    if country:
        customers_list = customers_list.filter(country__icontains=country)
    if status is not None and status != '':
        customers_list = customers_list.filter(status=status)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="customers.csv"'

        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)

        writer.writerow(['ID Customer', 'Legal Name', 'Name', 'Tax ID', 'Country', 'State/Province', 'City', 'Address', 'Zip Code', 'Phone', 'Email',
                 'Contact name', 'Contact role', 'Category', 'Payment terms', 'Currency', 'Payment method', 'Bank account', 'Status', 'Created By', 'Created At', 'Updated At'])
        for customer in customers_list:
            writer.writerow([
                customer.id_customer,
                customer.legal_name,
                customer.name,
                customer.tax_id,
                customer.country,
                customer.state_province,
                customer.city,
                customer.address,
                customer.zip_code,
                customer.phone,
                customer.email,
                customer.contact_name,
                customer.contact_role,
                customer.category,
                customer.payment_terms,
                customer.currency,
                customer.payment_method,
                customer.bank_account,
                customer.status,
                customer.created_by.username if customer.created_by else 'N/A',
                customer.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                customer.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        return response
    
    paginator = Paginator(customers_list,10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(request, 'customers/customers_list.html', {'page_obj':page_obj})    


@login_required
def customer_create(request):
    
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('customers') # deberia redirecioar a customers_list por buena practica
    if max_permission == 0:
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = CustomerForm(request.POST)
        if form.is_valid():

            customer = form.save(commit=False)
            customer.created_by = request.user
            customer.save()

            """ return redirect('customers:customer_create') """
            messages.success(request, f'Cliente "{customer.name}" creado correctamente.')
            return redirect('customers:customers_list')
    else:
        form = CustomerForm()
        
    return render(request, 'customers/customer_form.html',{'form':form}) 
    

@login_required
def customer_edit(request,pk):

    customer = get_object_or_404(Customer,pk=pk)

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('customers')
    if max_permission == 0:
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = CustomerForm(request.POST, instance=customer)
        if form.is_valid():
            form.save()
            return redirect('customers:customers_list')
    else:
        form = CustomerForm(instance=customer)

    contex = {
        'form':form,
        'customer':customer,
    }
    
    return render(request, 'customers/customer_form.html', contex)
       
@login_required
def customer_delete(request,pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('customers:customers_list')
     
    customer = get_object_or_404(Customer,pk=pk)

    if request.method == 'POST':
        customer.delete()
        return redirect('customers:customers_list')
    
    return redirect('customers:customers_list')

@login_required
def customer_bulk_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('customers:customers_list')

    if request.method == 'POST':
        form = CsvUploadForm(request.POST, request.FILES)

        if form.is_valid():
            csv_file = request.FILES['csv_file']

            try:
                data_set = csv_file.read().decode('UTF-8')
            except UnicodeDecodeError:
                try:
                    csv_file.seek(0)
                    data_set = csv_file.read().decode('ISO-8859-1')
                except Exception as e:
                    return render(request, 'customers/customer_bulk_upload.html', {'form': form})

            io_string = io.StringIO(data_set)
            #reader = csv.DictReader(io_string)
            reader = csv.DictReader(io_string, delimiter=';')
               
            if reader.fieldnames:
                if reader.fieldnames[0].startswith('\ufeff'):
                    reader.fieldnames[0] = reader.fieldnames[0].lstrip('\ufeff')

                cleaned_fieldnames =[key.strip().lower() for key in reader.fieldnames]
                reader.fieldnames = cleaned_fieldnames

            successful_records = []
            error_records = []
            customers_to_create = []

            for i, row in enumerate(reader):

                row_number = i + 2
                form_data = {}

                for key, value in row.items():
                    cleaned_value = value.strip() if isinstance(value, str) else value
                    form_data[key] = cleaned_value

                form = CustomerForm(form_data)

                if form.is_valid():
                    customer = form.save(commit=False)
                    customer.created_by = request.user
                    customers_to_create.append(customer)
                    successful_records.append({'row': row_number, 'data': form_data})
                else:
                    errors = {
                        field: ', '.join(err)
                        for field, err in form.errors.items()
                    }
                    error_records.append({
                        'row': row_number,
                        'data': form_data,
                        'errors': errors
                    })

            if customers_to_create:
                Customer.objects.bulk_create(customers_to_create)

            messages.success(request, f'Process finished. {len(successful_records)} customers created successfully.')

            context = {
                'form': form,
                'successful_count': len(successful_records),
                'error_count': len(error_records),
                'total_rows': len(successful_records) + len(error_records),
                'error_records': error_records,
                'successful_records': successful_records,
                'report_generated': True
            }

            return render(request, 'customers/customer_bulk_upload.html', context)

        return render(request, 'customers/customer_bulk_upload.html', {'form': form})

    else:

        form = CsvUploadForm()
        return render(request, 'customers/customer_bulk_upload.html', {'form': form})                        


@login_required
def download_template_customers(request):

    """ header_fields = ['id_customer', 'legal_name', 'name', 'tax_id', 'country', 'state_province', 'city', 'address', 'zip_code', 'phone', 'email', 'contact_name', 'contact_role',
                     'category', 'payment_terms', 'currency', 'payment_method', 'bank_account', 'status']

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="customer_template.csv"'

    writer = csv.writer(response)
    writer.writerow(header_fields)

    return response """

    header_fields = ['id_customer', 'legal_name', 'name', 'tax_id', 'country', 'state_province', 'city', 'address', 'zip_code', 'phone', 'email', 'contact_name', 'contact_role',
                     'category', 'payment_terms', 'currency', 'payment_method', 'bank_account', 'status']

    response = HttpResponse(content_type='text/csv')
    
    response['Content-Disposition'] = 'attachment; filename="customer_template.csv"'
    
    
    response.write('\ufeff'.encode('utf-8'))

    
    writer = csv.writer(response, delimiter=';') 
    writer.writerow(header_fields)

    return response













# ============================================================================
# OBSERVACIONES GENERALES DE LA APP SUPPLIERS
# ============================================================================
# Esta app gestiona el CRUD de proveedores (Customers) con las siguientes características:
# - Sistema de permisos basado en UserRole (0=sin acceso, 1=solo ver, 2+=puede crear/editar/borrar)
# - Filtrado dinámico por múltiples campos (id, nombre, país, status)
# - Exportación a CSV
# - Paginación de resultados
# - Auditoría: registra quién crea/modifica cada registro (created_by, updated_by)
#
# HALLAZGOS DETECTADOS (para optimización posterior):
# 1. Inconsistencia en redirects: algunas vistas usan namespace ('customers:nombre') 
#    y otras no ('customers'). Esto puede causar confusión en mantenimiento.
# 2. Falta order_by() en customers_list, lo que puede causar resultados inconsistentes 
#    al paginar.
# 3. Código duplicado en validación de permisos (mismo bloque en 4 vistas).
# 4. La vista customer_delete no muestra página de confirmación, solo redirige.
# 5. La vista customer_edit no actualiza el campo updated_by.
# ============================================================================