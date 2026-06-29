"""Vendor-match proxy (FEATURES #124).

The Studio "Select Vendor" dropdown needs the external vendor catalog, but the
vendor API requires an `X-API-KEY`. Calling it directly from the browser would
ship that live key in the SPA bundle (a real leak — it once was hardcoded in
the frontend). Instead the browser hits this same-origin, cookie-authenticated
proxy, which calls the vendor API server-side with the key from env
(`VENDOR_MATCH_API_URL` / `VENDOR_MATCH_API_KEY`).
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from webapp import models
from webapp.auth import get_current_user
from webapp.deliverables.vendor_match_client import fetch_vendor_catalog, vendor_api_configured

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["vendor"])


class VendorMatchRequest(BaseModel):
    instType: str


@router.post("/vendor-match")
def vendor_match(
    req: VendorMatchRequest,
    current_user: models.User = Depends(get_current_user),
):
    """Proxy a vendor-catalog lookup. Returns the raw vendor API response
    (`{success, instType, data:[...]}`) so the dropdown can list every product.

    503 if the vendor API isn't configured for this environment; 502 if it is
    configured but the upstream call failed.
    """
    code = (req.instType or "").strip()
    if not code:
        raise HTTPException(status_code=422, detail="instType is required")
    if not vendor_api_configured():
        raise HTTPException(status_code=503, detail="Vendor match API not configured for this environment")
    data = fetch_vendor_catalog(code)
    if data is None:
        raise HTTPException(status_code=502, detail="Vendor match API call failed")
    return data
