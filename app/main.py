import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from .database import engine, Base
from .api import exams, upload, generator

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="쌍둥이 문항 생성기",
    description="Claude Sonnet 기반 영어 문법 쌍둥이 문항 자동 생성 시스템",
    version="2.0.0"
)

_default_origins = (
    "http://localhost:3000,http://localhost:5173,"
    "http://127.0.0.1:3000,http://127.0.0.1:5173"
)
_origins_env = os.getenv("CORS_ORIGINS", _default_origins)
_allowed_origins = [o.strip() for o in _origins_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Length", "Content-Type"],
)

app.include_router(exams.router)
app.include_router(upload.router)
app.include_router(generator.router)


@app.get("/")
def root():
    return {"message": "쌍둥이 문항 생성기 API v2.0", "docs": "/docs"}


@app.get("/health")
def health():
    return {"status": "ok"}
