"""Local frontend API exposing only the permitted workstation archive."""
from fastapi import FastAPI

from apex.api.routers.workstation import router

app = FastAPI(title="APEX Development Workstation", version="1.0")
app.include_router(router)
