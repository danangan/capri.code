"""Constants for conftest.py and tests. A test can't import them from conftest, since
the name resolves to whichever conftest.py loaded first."""

from loom_code.core.config import Config

DEFAULT_MODEL = "default-model"
API_TOKEN = "test-token"
APP_DATA_DIR = Config.model_fields["database_path"].default.parent
