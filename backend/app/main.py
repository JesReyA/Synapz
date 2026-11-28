from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.db import close_pool
from app.routers import adaptive, classrooms, feyn, games, lessons, materials, reports


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    close_pool()  # cierra el pool de PostgreSQL al apagar


app = FastAPI(
    title="Synapz & Feyn API",
    description="Backend adaptativo impulsado por Feyn AI",
    version="1.0.0",
    lifespan=lifespan,
)

# Configuración de CORS para permitir solicitudes desde el frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include la ruta de feyn
app.include_router(feyn.router)
app.include_router(adaptive.router)
app.include_router(classrooms.me_router)
app.include_router(classrooms.router)
app.include_router(materials.router)
app.include_router(lessons.router)
app.include_router(games.router)
app.include_router(games.bonus_router)
app.include_router(reports.router)
app.include_router(reports.teacher_router)


@app.get("/")
def read_root():
    return {"status": "ok", "message": "Synapz is running!"}

@app.api_route("/health", methods=["GET", "HEAD"])
def health_check():
  return {"status": "ok"}
