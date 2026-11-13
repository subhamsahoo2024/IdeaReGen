from fastapi import APIRouter
from app.api.projects import router as projects_router
from app.api.artifacts import router as artifacts_router
from app.api.messages import router as messages_router
from app.api.documents import router as documents_router
from app.api.chat import router as chat_router
from app.api.literature import router as literature_router
from app.api.reports import router as reports_router
from app.api.ieee import router as ieee_router
from app.api.system import router as system_router
from app.api.graph import router as graph_router

api_router = APIRouter(prefix="/api")

api_router.include_router(projects_router)
api_router.include_router(artifacts_router)
api_router.include_router(messages_router)
api_router.include_router(documents_router)
api_router.include_router(chat_router)
api_router.include_router(literature_router)
api_router.include_router(reports_router)
api_router.include_router(ieee_router)
api_router.include_router(system_router)
api_router.include_router(graph_router)
