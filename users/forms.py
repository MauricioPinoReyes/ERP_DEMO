from django import forms
from django.contrib.auth.forms import AuthenticationForm
from .models import User

class LoginForm(AuthenticationForm):

    username = forms.CharField(
        label = 'Usuario',
        widget = forms.TextInput(attrs={
            'class': 'form-cotrol',
            'placeholder':'Ingrese usuario'
        })
    )

    password = forms.CharField(
        label ='Clave',
        widget = forms.PasswordInput(attrs={
            'class': 'form-cotrol',
            'placeholder':'Ingrese clave'
        })
    )

    class Meta:
        
        model = User
        fields = ['username','password']