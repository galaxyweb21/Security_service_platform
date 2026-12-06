"""Staff sign-in page (replaces the plain DRF login form at /api-auth/login/)."""

from django.contrib.auth.views import LoginView
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator

REASONS = {'expired': 'Your session ended. Please sign in again.'}


@method_decorator(never_cache, name='dispatch')
class StaffLoginView(LoginView):
    template_name = 'auth/login.html'
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['next'] = self.get_redirect_url() or ''
        ctx['reason'] = REASONS.get(self.request.GET.get('reason', ''), '')
        return ctx
