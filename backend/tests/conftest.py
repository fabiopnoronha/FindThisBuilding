import os
import tempfile

sandbox = tempfile.TemporaryDirectory()
os.environ.update(
    STORAGE_DIR=sandbox.name,
    DATABASE_URL="sqlite:///" + sandbox.name + "/test.db",
    APP_TOKEN="",
    APP_ORIGIN="",
    OCR_LANG="eng",
    POSTAL_LOOKUP="0",
    TAVILY_KEYLESS="0",
)
for name in (
    "OPENAI_API_KEY",
    "TAVILY_API_KEY",
    "BRAVE_API_KEY",
    "NOMINATIM_CONTACT",
    "GOOGLE_MAPS_API_KEY",
    "REFERENCE_DIR",
):
    os.environ[name] = ""
