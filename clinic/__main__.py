"""Run the development server: ``python -m clinic``."""
import os

from .web import create_app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=False)
