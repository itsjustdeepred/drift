"""`python -m undertow` starts the HTTP server on UNDERTOW_PORT (default 8095)."""
import uvicorn

from . import config

if __name__ == "__main__":
    uvicorn.run("undertow.main:app", host="0.0.0.0", port=config.PORT, proxy_headers=True)
