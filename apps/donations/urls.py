from django.urls import path

from . import checkout_views, views


app_name = "donations"

urlpatterns = [
    path("", checkout_views.index, name="index"),
    path("order/<uuid:order_id>/", checkout_views.review, name="review"),
    path("order/<uuid:order_id>/start/", checkout_views.start, name="start"),
    path("order/<uuid:order_id>/return/", checkout_views.payment_return, name="return"),
    path("order/<uuid:order_id>/complete/", checkout_views.complete, name="complete"),
    path("order/<uuid:order_id>/cancel/", checkout_views.cancel, name="cancel"),
    path("webhook/", checkout_views.webhook, name="webhook"),
    path("access/", views.access, name="access"),
    path("passkey/register/options/", views.registration_options, name="registration_options"),
    path("passkey/register/finish/", views.registration_finish, name="registration_finish"),
    path("passkey/authenticate/options/", views.authentication_options, name="authentication_options"),
    path("passkey/authenticate/finish/", views.authentication_finish, name="authentication_finish"),
    path("admin/settings/", views.settings_panel, name="settings"),
    path("admin/settings/test-sandbox/", views.test_sandbox_connection, name="test_sandbox"),
    path("admin/campaigns/", views.campaigns, name="campaigns"),
    path("admin/campaigns/<int:campaign_id>/", views.campaigns, name="campaign_edit"),
    path("admin/subscriptions/", views.subscription_history, name="subscription_history"),
    path("admin/subscriptions/<int:subscription_id>/", views.subscription_history, name="subscription_reconcile"),
]
