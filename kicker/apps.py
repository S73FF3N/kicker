from django.apps import AppConfig


class KickerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "kicker"
    verbose_name = "Kickerliga"

    def ready(self):
        from organizations.hooks import register_admin_link

        register_admin_link("kicker", "Saisons der Kickerliga verwalten", "kicker:season_admin")
        register_admin_link("kicker", "Einstellungen der Kickerliga", "kicker:competition_settings")
