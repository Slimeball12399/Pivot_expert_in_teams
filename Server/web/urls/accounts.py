"""Accounts: logging in and out, the password reset (email -> code -> new
password), and the Users page with its invite actions. Included at the site
root, so the paths here are the full ones."""

from django.urls import path

from ..views import auth, users

urlpatterns = [
    path("login/", auth.login, name="login"),
    path("logout/", auth.logout, name="logout"),
    path("forgot-password/", auth.forgot_password, name="forgot_password"),
    path("verify-code/", auth.verify_code, name="verify_code"),
    path("verify-code/resend/", auth.resend_code, name="resend_code"),
    path("password-reset/", auth.password_reset, name="password_reset"),

    path("users/", users.user_list, name="users"),
    path("users/<uuid:user_id>/", users.user_detail, name="user"),
    path("users/<uuid:user_id>/progress/", users.user_progress, name="user_progress"),
    path("users/invite/", users.invite_create, name="invite_create"),
    path("users/invite/suggestions/",
         users.invite_suggestions, name="invite_suggestions"),
    path("users/invites/<uuid:invite_id>/resend/",
         users.invite_resend, name="invite_resend"),
    path("users/invites/<uuid:invite_id>/cancel/",
         users.invite_cancel, name="invite_cancel"),
]
