"""HTTP routes, mounted under /api/v1."""

from fastapi import APIRouter

router = APIRouter(prefix="/transactions", tags=["transactions"])
