from django.apps import AppConfig


class NoticesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'notices'

    def ready(self):
        from django.contrib.auth.signals import user_logged_in

        from .invitations import claim_on_login
        user_logged_in.connect(claim_on_login, dispatch_uid="notices-claim-invitations")
