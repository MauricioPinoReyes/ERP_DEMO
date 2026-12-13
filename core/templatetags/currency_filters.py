from django import template

register = template.Library()

@register.filter
def clp(value):
    try:
        value = float(value)
        formatted = f"{value:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"${formatted}"
    except (ValueError, TypeError):
        return "$0"