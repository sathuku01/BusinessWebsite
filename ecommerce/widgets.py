"""
Custom form widgets for the ecommerce application.
"""
from django import forms
from django.utils.safestring import mark_safe
from django.utils.html import format_html


class PasswordToggleWidget(forms.PasswordInput):
    """
    Password input widget with built-in visibility toggle button.
    
    Renders a password input field with a clickable eye icon button
    that toggles between showing/hiding the password.
    
    Features:
    - Automatic unique ID generation
    - Bootstrap Icons (bi-eye / bi-eye-slash)
    - ARIA accessibility support
    - Inline JavaScript for toggle functionality
    - Configurable icon classes and labels
    """
    
    template_name = 'widgets/password_toggle.html'
    
    def __init__(self, attrs=None, toggle_attrs=None, **kwargs):
        """
        Initialize the widget.
        
        Args:
            attrs: HTML attributes for the input element
            toggle_attrs: Additional attributes for the toggle button
            **kwargs: Additional keyword arguments passed to parent
        """
        default_attrs = {'class': 'form-control'}
        if attrs:
            default_attrs.update(attrs)
        super().__init__(attrs=default_attrs, **kwargs)
        
        self.toggle_attrs = {
            'class': 'password-toggle btn btn-link p-0 position-absolute end-0 top-50 translate-middle-y me-2',
            'type': 'button',
            'aria-label': 'Show password',
            'tabindex': '-1',
            'data-toggle-inline': 'true',
        }
        if toggle_attrs:
            self.toggle_attrs.update(toggle_attrs)
    
    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context['widget']
        
        # Generate unique IDs
        input_id = widget['attrs'].get('id', f'id_{name}')
        toggle_id = f'{input_id}_toggle'
        
        widget['input_id'] = input_id
        widget['toggle_id'] = toggle_id
        widget['toggle_attrs'] = self.toggle_attrs.copy()
        widget['toggle_attrs']['id'] = toggle_id
        widget['toggle_attrs']['data-target'] = input_id
        
        return context


class PasswordToggleWidgetNoJS(PasswordToggleWidget):
    """
    Password toggle widget without inline JavaScript.
    
    Use this when you want to include the toggle JavaScript
    separately (e.g., in a static JS file).
    """
    
    template_name = 'widgets/password_toggle_nojs.html'
