from django import forms, template

register = template.Library()


@register.filter
def bs(field, extra=''):
    """Renderiza o widget do campo com as classes do Bootstrap (e is-invalid se tiver erro)."""
    widget = field.field.widget
    if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect, forms.CheckboxSelectMultiple)):
        css = 'form-check-input'
    elif isinstance(widget, forms.Select):
        css = 'form-select'
    else:
        css = 'form-control'
    if field.errors:
        css += ' is-invalid'
    if extra:
        css += f' {extra}'
    existing = widget.attrs.get('class', '')
    #remove classes antigas de layout que vinham nos forms
    existing = ' '.join(c for c in existing.split() if c not in ('form-control', 'form-select'))
    return field.as_widget(attrs={'class': f'{existing} {css}'.strip()})


@register.filter
def field_type(field):
    widget = field.field.widget
    if isinstance(widget, forms.CheckboxInput):
        return 'checkbox'
    if isinstance(widget, forms.RadioSelect):
        return 'radio'
    return 'input'
