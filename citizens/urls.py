from django.urls import path

from . import pwa_views, views

urlpatterns = [
    path('', views.home, name='citizen-home'),
    path('lang/<str:code>/', views.set_language, name='citizen-language'),
    path('privacy/', views.privacy, name='citizen-privacy'),
    path('register/', views.register, name='citizen-register'),
    path('verify/', views.verify, name='citizen-verify'),
    path('login/', views.sign_in, name='citizen-login'),
    path('logout/', views.sign_out, name='citizen-logout'),
    path('new/', views.new_report, name='citizen-new-report'),
    path('api/reports/<str:reference>/photos/', views.upload_photo, name='citizen-upload-photo'),
    path('sw.js', pwa_views.service_worker, name='citizen-sw'),
    path('manifest.webmanifest', pwa_views.manifest, name='citizen-manifest'),
    path('mine/', views.my_reports, name='citizen-my-reports'),
    path('close-account/', views.close_account, name='citizen-close-account'),
    path('api/reports/', views.submit_report, name='citizen-submit-report'),
]
