"""A single Flask application serves the API and bundled studio."""

import argparse
import os
from pathlib import Path
from threading import Lock

from flask import Flask

from ..llm.providers import resolve_provider
from .advisor import advisor
from .cache import BatchCache
from .drive import cloud
from .llm_config import setup_llm_config
from .palette_advisor import setup_palette_advisor
from .routes import studio
from .stacking import batch

STATIC = Path(__file__).with_name("static")


def create_app(
    *, config_dir: Path | None = None, llm_provider: str | None = None
) -> Flask:
    application = Flask(__name__, static_folder="static", static_url_path="")
    application.config.update(
        MAX_CONTENT_LENGTH=192 * 1024**2,
        MAX_BATCH_BYTES=12 * 1024**3,
        LLM_CONFIG_DIR=Path(config_dir).absolute()
        if config_dir is not None
        else Path.cwd() / "config",
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
    )
    application.extensions["llm_provider"] = resolve_provider(
        llm_provider
        if llm_provider is not None
        else os.environ.get("STARLEAF_LLM_PROVIDER", "deepseek")
    )
    application.extensions["render_lock"] = Lock()
    application.extensions["stack_cache"] = BatchCache(
        application.extensions["render_lock"]
    )
    application.register_blueprint(studio)
    application.extensions["advisor_lock"] = Lock()
    setup_llm_config(application)
    application.register_blueprint(advisor)
    setup_palette_advisor(application)
    application.register_blueprint(batch)
    application.extensions["drive_lock"] = Lock()
    application.register_blueprint(cloud)
    return application


app = create_app()


def main():
    parser = argparse.ArgumentParser(description="拾星 · Starleaf — local FITS studio")
    parser.add_argument("--port", type=int, default=8765)
    app.run(host="127.0.0.1", port=parser.parse_args().port, debug=False)
