from settings import get_settings
from search_settings_store import load_search_settings


_settings = get_settings()
_runtime_search = load_search_settings()

# Backward-compatible exports.
API_USER = _settings.api_user
API_TOKEN = _settings.api_token
API_URL = _settings.api_url
LIMIT = _runtime_search.limit
FETCH_FOR_YESTERDAY = _runtime_search.fetch_for_yesterday
NEDVIGIMOST_TYPE = _runtime_search.nedvigimost_type
CATEGORIES = [category.model_dump() for category in _runtime_search.categories]
REGIONS_CONFIG = {
    key: value.model_dump() for key, value in _settings.regions_config.items()
}
SCHEDULE_TIMES = _runtime_search.schedule_times or _settings.schedule_times
SMTP_SERVER = _settings.smtp_server
SMTP_PORT = _settings.smtp_port
EMAIL_SENDER = _settings.email_sender
EMAIL_PASSWORD = _settings.email_password
RECIPIENT_EMAIL = ",".join(_runtime_search.recipient_emails) or _settings.recipient_email