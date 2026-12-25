"""`python -m app_api`: the server, on HOST and PORT."""

import uvicorn

from core_config import Config

if __name__ == "__main__":
    uvicorn.run("app_api.main:app", host=Config.HOST, port=Config.PORT)
