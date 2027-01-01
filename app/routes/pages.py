from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.routes.account import login_enabled
from app.routes.search import templates

router = APIRouter()


@router.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="privacy.html",
        context={"login_enabled": login_enabled()},
    )
