from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.generic import TemplateView

from . import passkeys, views
from .forms import LoginForm

app_name = "accounts"

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="accounts/login.html", authentication_form=LoginForm), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("register/confirm/<uidb64>/<token>/", views.confirm_email, name="confirm_email"),
    path("register/resend/", views.resend_confirmation, name="resend_confirmation"),
    path(
        "register/check-email/",
        TemplateView.as_view(
            template_name="accounts/message.html",
            extra_context={
                "title": "Check your email",
                "message": "We've sent you a link to confirm your email address. Click it to finish "
                           "creating your account. It can take a few minutes, and may land in spam.",
            },
        ),
        name="confirm_sent",
    ),
    path("settings/profile/", views.edit_profile, name="edit_profile"),
    path("settings/delete-account/", views.delete_account, name="delete_account"),
    path("settings/theme/", views.set_theme, name="set_theme"),
    path("settings/passkeys/", passkeys.passkey_list, name="passkeys"),
    path("settings/passkeys/<int:pk>/delete/", passkeys.passkey_delete, name="passkey_delete"),
    path("settings/passkeys/register/options/", passkeys.register_options, name="passkey_register_options"),
    path("settings/passkeys/register/verify/", passkeys.register_verify, name="passkey_register_verify"),
    path("login/passkey/options/", passkeys.login_options, name="passkey_login_options"),
    path("login/passkey/verify/", passkeys.login_verify, name="passkey_login_verify"),
    path(
        "settings/password/",
        auth_views.PasswordChangeView.as_view(
            template_name="accounts/form_page.html",
            success_url=reverse_lazy("accounts:password_change_done"),
            extra_context={"title": "Change password", "button": "Change password"},
        ),
        name="password_change",
    ),
    path(
        "settings/password/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/message.html",
            extra_context={"title": "Password changed", "message": "Your password has been changed."},
        ),
        name="password_change_done",
    ),
    path(
        "password-reset/",
        views.PasswordResetView.as_view(
            template_name="accounts/form_page.html",
            email_template_name="accounts/password_reset_email.txt",
            subject_template_name="accounts/password_reset_subject.txt",
            success_url=reverse_lazy("accounts:password_reset_done"),
            extra_context={
                "title": "Reset your password",
                "intro": "Enter your email address and we'll send you a link to set a new password.",
                "button": "Send reset link",
            },
        ),
        name="password_reset",
    ),
    path(
        "password-reset/sent/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/message.html",
            extra_context={
                "title": "Check your email",
                "message": "If an account uses that address, a reset link is on its way.",
            },
        ),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/form_page.html",
            success_url=reverse_lazy("accounts:password_reset_complete"),
            extra_context={"title": "Choose a new password", "button": "Set password"},
        ),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/message.html",
            extra_context={
                "title": "Password set",
                "message": "Your new password is ready. You can sign in now.",
            },
        ),
        name="password_reset_complete",
    ),
    path("members/", views.member_list, name="member_list"),
    path("members/lookup/", views.mention_lookup, name="mention_lookup"),
    path("members/<int:pk>-<str:slug>/", views.profile, name="profile"),
    path("members/<int:pk>/", views.profile, name="profile_short"),
    path("profile/<int:ipb_id>-<str:slug>/", views.ipb_profile, name="ipb_profile"),
    path("profile/<int:ipb_id>/", views.ipb_profile),
]
