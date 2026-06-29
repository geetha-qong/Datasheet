"""Per-bbox OCR tagging via Vision API.

Strategy:
  Instrument symbol circles (inst_field, inst_bpcs, inst_sis) contain the
  engineering tag printed INSIDE the circle split across 2-3 lines:
      62
      PDIT
      151022
  → tag = 62-PDIT-151022

  We OCR these circles directly with a tight crop (no wide padding that would
  pull in neighbouring instruments).  The matched entity_id is assigned to
  that very detection — no propagation to another bbox.

  Valve symbols (valve_bv, valve_db, valve_bf, valve_ck, valve_gl, valve_gt,
  valve_cv, valve_gen …) carry their tag printed OUTSIDE the symbol — beside,
  above, or below it.  We send the full tile image once per tile that has >=1
  valve detection, ask the model to return ALL engineering tags with their
  pixel centres, then proximity-match each valve centre to the nearest returned
  tag within _VALVE_TAG_PROXIMITY_PX.  Falls back to FIFO entity_id if no tag
  is close enough.

Endpoint: GET /api/v1/jobs/{job_id}/detections-tagged
"""

import base64
import io
import json
import logging
import os
import re
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from openai import OpenAI
from PIL import Image
from sqlalchemy.orm import Session

from webapp import models
from webapp.auth import get_current_user, get_user_from_api_key
from webapp.config import get_job_dir
from webapp.database import get_db, SessionLocal
from webapp.deliverables.job_loader import JobCanonicalNotFound, load_canonical_for_job
from webapp.routers.api_v1 import _normalize_detection_shape, _attach_entity_ids

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["bbox-ocr"])

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = os.environ.get("OPENROUTER_MODEL", "google/gemini-2.5-flash")

# Instrument circle labels — tag text is printed INSIDE these bboxes
_INSTRUMENT_LABELS = {"inst_field", "inst_bpcs", "inst_sis"}

# Small pad so the circle edge is fully visible but no neighbouring text leaks in
_CROP_PAD = 20

# Accepts both two-segment (AIT-3014, PG-3095A) and three-segment (62-PDIT-151022) tags.
# Optional leading unit prefix: (\d+-)?
# Instrument type: 2-8 uppercase letters
# Number part: one or more digits, optionally followed by 1-2 uppercase letters (AIT-400X, PG-3095A)
_TAG_RE = re.compile(r'^(\d+-)?[A-Z]{2,8}-\d+[A-Z]{0,2}$')

# Max pixel distance (in tile coordinates) between a valve bbox centre and the
# nearest OCR-returned tag centre for the tag to be considered "for this valve".
_VALVE_TAG_PROXIMITY_PX = 250


def _get_api_user(
    current_user: models.User = Depends(get_current_user),
    api_key_user: Optional[models.User] = Depends(get_user_from_api_key),
) -> models.User:
    return api_key_user or current_user


def _openrouter_client() -> Optional[OpenAI]:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        return None
    # Bound each OCR call (default OpenAI client timeout is 600s). The tile/circle
    # OCR calls sometimes fail or stall; without a tight timeout a stalled call
    # would hold a threadpool worker for 10 minutes (FEATURES #120).
    return OpenAI(api_key=key, base_url=OPENROUTER_BASE_URL, timeout=30.0, max_retries=1)


def _find_tile(job_dir: Path, tile_name: str) -> Optional[Path]:
    for base in (job_dir / "tmp", job_dir):
        p = base / tile_name
        if p.exists():
            return p
    return None


def _crop_b64(tile_path: Path, bbox: List[float], pad: int) -> Optional[str]:
    try:
        with Image.open(str(tile_path)) as img:
            W, H = img.size
            x1, y1, x2, y2 = bbox
            cx1 = max(0, int(x1) - pad)
            cy1 = max(0, int(y1) - pad)
            cx2 = min(W, int(x2) + pad)
            cy2 = min(H, int(y2) + pad)
            buf = io.BytesIO()
            img.crop((cx1, cy1, cx2, cy2)).save(buf, format="PNG")
            return base64.standard_b64encode(buf.getvalue()).decode("utf-8")
    except Exception as e:
        logger.warning("crop failed for %s: %s", tile_path.name, e)
        return None


def _ocr_instrument_circle(client: OpenAI, img_b64: str) -> Optional[str]:
    """Read the engineering tag printed inside an instrument circle."""
    try:
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL,
            max_tokens=24,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                    {"type": "text", "text": (
                        "This image shows a single instrument circle from a P&ID engineering drawing. "
                        "Inside the circle, the engineering tag is printed on 2-3 lines like:\n"
                        "  62\n"
                        "  PDIT\n"
                        "  151022\n"
                        "Read the text inside this circle and return the complete tag as: 62-PDIT-151022\n\n"
                        "Other examples: 62-PZA-151023, 62-PZIT-151027, 62-HS-151014, 62-FI-151010\n\n"
                        "Return ONLY the tag string (digits-LETTERS-digits). "
                        "If the text is unclear, return: null"
                    )},
                ],
            }],
        )
        raw = (resp.choices[0].message.content or "").strip().strip('"\'').upper()
        if raw in ("NULL", "NONE", ""):
            return None
        # Normalise spacing/underscores that OCR sometimes inserts
        raw = raw.replace(" ", "-").replace("_", "-")
        while "--" in raw:
            raw = raw.replace("--", "-")
        if not _TAG_RE.match(raw):
            logger.debug("rejected non-tag response: %r", raw)
            return None
        return raw
    except Exception as e:
        logger.warning("Vision API call failed: %s", e)
        return None


def _run_ocr(job: models.Job, detections: list, entities: list) -> list:
    client = _openrouter_client()
    if not client:
        logger.warning("OPENROUTER_API_KEY not set — skipping OCR")
        return detections

    try:
        job_dir = (
            Path(job.output_csv_path).parent
            if getattr(job, "output_csv_path", None)
            else Path(get_job_dir(job))
        )
    except Exception:
        return detections

    # Case-insensitive tag → entity lookup
    tag_to_entity = {e.tag.upper(): e for e in entities if e.tag}

    enriched = []
    ocr_count = 0
    match_count = 0

    for det in detections:
        det = dict(det)
        label = det.get("label", "")

        # Only OCR instrument circles — they contain the tag text inside
        if label not in _INSTRUMENT_LABELS:
            enriched.append(det)
            continue

        bbox = det.get("bbox")
        tile_name = det.get("tile")
        if not bbox or not tile_name or len(bbox) != 4:
            enriched.append(det)
            continue

        tile_path = _find_tile(job_dir, tile_name)
        if not tile_path:
            enriched.append(det)
            continue

        img_b64 = _crop_b64(tile_path, bbox, _CROP_PAD)
        if not img_b64:
            enriched.append(det)
            continue

        ocr_count += 1
        tag = _ocr_instrument_circle(client, img_b64)
        logger.debug("[%s] %s → %s", label, tile_name, tag)

        if tag:
            ent = tag_to_entity.get(tag)
            if ent:
                det["entity_id"] = str(ent.entity_id)
                det["entity_tag"] = ent.tag
                det["entity_class"] = ent.entity_class
                match_count += 1
                logger.info("OCR: %s → %s", tag, ent.tag)
            else:
                # Tag read but not in canonical; expose it so the label still shows
                det["entity_id"] = None
                det["entity_tag"] = tag

        enriched.append(det)

    logger.info(
        "OCR complete: %d instrument circles processed, %d canonical matches",
        ocr_count, match_count,
    )
    return enriched


def _tile_to_b64(tile_path: Path) -> Optional[str]:
    """Encode a full tile PNG as base64 for the Vision API."""
    try:
        with Image.open(str(tile_path)) as img:
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return base64.standard_b64encode(buf.getvalue()).decode("utf-8")
    except Exception as e:
        logger.warning("tile read failed for %s: %s", tile_path.name, e)
        return None


def _ocr_tile_tags(client: OpenAI, tile_b64: str) -> list:
    """Send one Vision API call for a full tile; return [{tag, x, y}, ...].

    Asks the model to find every engineering tag in the tile and report the
    pixel centre of each tag label (not the symbol).
    """
    try:
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL,
            max_tokens=512,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{tile_b64}"}},
                    {"type": "text", "text": (
                        "This is a tile from a P&ID (Piping and Instrumentation Diagram) engineering drawing.\n\n"
                        "Find every engineering tag label visible in the image. "
                        "Engineering tags follow patterns like: 62-BV-151001, 62-GV-151002, 62-CV-151010, "
                        "62-BF-151003. They appear as printed text near valve or equipment symbols "
                        "(beside, above, or below the symbol).\n\n"
                        "For each tag, return its text and the approximate pixel centre (x, y) "
                        "of where the tag TEXT is printed — NOT the centre of the valve symbol itself.\n\n"
                        "Return a JSON object with this exact format:\n"
                        '{"tags": [{"tag": "62-BV-151001", "x": 450, "y": 320}, ...]}\n\n'
                        "Return ALL visible tags. If no tags are visible, return: {\"tags\": []}\n"
                        "Return only the JSON object, no other text."
                    )},
                ],
            }],
        )
        raw = (resp.choices[0].message.content or "{}").strip()
        # Strip markdown code fences if the model wraps in ```json ... ```
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        data = json.loads(raw)
        result = []
        for t in data.get("tags", []):
            tag_str = str(t.get("tag", "")).strip().upper()
            tag_str = tag_str.replace(" ", "-").replace("_", "-")
            while "--" in tag_str:
                tag_str = tag_str.replace("--", "-")
            if tag_str:
                result.append({
                    "tag": tag_str,
                    "x": int(t.get("x", 0)),
                    "y": int(t.get("y", 0)),
                })
        return result
    except Exception as e:
        logger.warning("Tile tags OCR API call failed: %s", e)
        return []


def _run_valve_ocr(job: models.Job, detections: list, entities: list) -> list:
    """Assign entity_ids to valve detections using tile-level OCR + proximity match.

    Groups valve detections by tile, sends one Vision API call per tile to
    extract all engineering tag labels with pixel centres, then matches each
    valve bbox centre to the nearest tag within _VALVE_TAG_PROXIMITY_PX.
    Detections without a close-enough tag keep their FIFO entity_id unchanged.
    """
    client = _openrouter_client()
    if not client:
        return detections

    try:
        job_dir = (
            Path(job.output_csv_path).parent
            if getattr(job, "output_csv_path", None)
            else Path(get_job_dir(job))
        )
    except Exception:
        return detections

    tag_to_entity = {e.tag.upper(): e for e in entities if e.tag}

    # Group valve detection indices by tile
    tile_valve_indices: dict = {}
    for i, det in enumerate(detections):
        if not det.get("label", "").startswith("valve_"):
            continue
        tile_name = det.get("tile")
        if tile_name:
            tile_valve_indices.setdefault(tile_name, []).append(i)

    if not tile_valve_indices:
        return detections

    enriched = [dict(d) for d in detections]
    total_matched = 0

    for tile_name, indices in tile_valve_indices.items():
        tile_path = _find_tile(job_dir, tile_name)
        if not tile_path:
            continue

        tile_b64 = _tile_to_b64(tile_path)
        if not tile_b64:
            continue

        tile_tags = _ocr_tile_tags(client, tile_b64)
        logger.debug("Tile %s: %d valve dets, %d tags from OCR", tile_name, len(indices), len(tile_tags))

        if not tile_tags:
            continue

        for idx in indices:
            det = enriched[idx]
            bbox = det.get("bbox")
            if not bbox or len(bbox) != 4:
                continue

            cx = (bbox[0] + bbox[2]) / 2.0
            cy = (bbox[1] + bbox[3]) / 2.0

            best_tag = None
            best_dist = float("inf")
            for tt in tile_tags:
                dist = ((cx - tt["x"]) ** 2 + (cy - tt["y"]) ** 2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_tag = tt["tag"]

            if best_tag and best_dist <= _VALVE_TAG_PROXIMITY_PX:
                ent = tag_to_entity.get(best_tag)
                if ent:
                    det["entity_id"] = str(ent.entity_id)
                    det["entity_tag"] = ent.tag
                    det["entity_class"] = ent.entity_class
                    total_matched += 1
                    logger.info(
                        "Valve OCR: %s → %s (dist=%.0fpx)",
                        best_tag, ent.tag, best_dist,
                    )
                else:
                    # Tag read but not in canonical — expose it anyway
                    det["entity_id"] = None
                    det["entity_tag"] = best_tag
            # else: keep FIFO entity_id already set by _attach_entity_ids

    logger.info(
        "Valve OCR complete: %d tiles, %d canonical matches",
        len(tile_valve_indices), total_matched,
    )
    return enriched


def _cache_path(job: models.Job) -> Optional[Path]:
    try:
        if getattr(job, "output_csv_path", None):
            return Path(job.output_csv_path).parent / "detections_ocr.json"
        return Path(get_job_dir(job)) / "detections_ocr.json"
    except Exception:
        return None


def _parse_raw_detections(job: models.Job) -> list:
    """Best-effort decode of Job.gpu_detections into a list (empty on any error)."""
    if not job.gpu_detections:
        return []
    try:
        parsed = json.loads(job.gpu_detections)
        return parsed if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def compute_tagged_detections(job: models.Job) -> dict:
    """Run the full OCR pipeline for a job and write the cache. Returns the
    result dict. Always recomputes (it is the background job's whole point) and
    overwrites the cache, so there is no `refresh` flag here.

    This is the EXPENSIVE half (one Vision call per instrument circle + one per
    tile with valves). It runs on the cpu-worker via :func:`run_detections_ocr_rq`,
    NOT inline on the web request — the GET endpoint only enqueues it.
    """
    cache = _cache_path(job)

    raw_dets = _parse_raw_detections(job)
    if not raw_dets:
        result = {"detections": [], "ocr_run": False, "ocr_status": "empty"}
        if cache:
            try:
                cache.write_text(json.dumps(result))
            except Exception as e:
                logger.warning("Failed to write empty OCR cache: %s", e)
        return result

    _normalize_detection_shape(raw_dets)

    entities = []
    if job.output_csv_path:
        try:
            canonical = load_canonical_for_job(job.output_csv_path)
            entities = canonical.entities
        except JobCanonicalNotFound:
            pass

    # Apply standard FIFO matching first (gives valves their entity_ids)
    _attach_entity_ids(raw_dets, entities)

    # Override instrument circles with OCR-accurate tags (circle text inside)
    enriched = _run_ocr(job, raw_dets, entities)

    # Override valve entity_ids using tile-level OCR + proximity matching
    enriched = _run_valve_ocr(job, enriched, entities)

    result = {
        "detections": enriched,
        "ocr_run": True,
        "valve_ocr_run": True,
        "ocr_status": "ready",
    }
    if cache:
        try:
            cache.write_text(json.dumps(result, default=str))
        except Exception as e:
            logger.warning("Failed to write OCR cache: %s", e)

    return result


def run_detections_ocr_rq(job_id: int) -> dict:
    """RQ entry-point (runs on cpu-worker). Loads the job, computes tags, caches.

    Referenced by string path 'webapp.routers.bbox_ocr.run_detections_ocr_rq'
    from :func:`_enqueue_detections_ocr`.
    """
    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).first()
        if not job:
            logger.warning("OCR job %s no longer exists — skipping", job_id)
            return {"detections": [], "ocr_run": False, "ocr_status": "empty"}
        return compute_tagged_detections(job)
    finally:
        db.close()


def _enqueue_detections_ocr(job_id: int) -> None:
    """Enqueue the OCR pipeline on the cpu queue, deduped by a deterministic RQ
    job id so a burst of page-loads collapses to one running job.

    If a *terminal* job (finished/failed/stopped) still holds the id within its
    result_ttl, we delete it first — otherwise enqueuing with the same job_id
    raises "job already exists", which would silently drop an explicit recompute
    (refresh) for up to result_ttl seconds.
    """
    try:
        from webapp.queue import get_cpu_queue
        from rq.job import Job as RQJob
        from rq.exceptions import NoSuchJobError

        q = get_cpu_queue()
        rq_id = f"detections-ocr-{job_id}"
        try:
            existing = RQJob.fetch(rq_id, connection=q.connection)
            status = existing.get_status(refresh=True)
            if status in ("queued", "started", "deferred", "scheduled"):
                logger.info("OCR job %s already %s — not re-enqueuing", job_id, status)
                return
            # Terminal state — free the id so the same-id enqueue below succeeds.
            existing.delete()
        except NoSuchJobError:
            pass

        q.enqueue(
            "webapp.routers.bbox_ocr.run_detections_ocr_rq",
            job_id,
            job_id=rq_id,
            job_timeout=900,
            result_ttl=300,
        )
        logger.info("Enqueued background OCR for job %s", job_id)
    except Exception as e:
        # If the queue is unreachable, don't 500 the page — the client will
        # simply keep its plain (un-OCR'd) detections.
        logger.warning("Failed to enqueue OCR for job %s: %s", job_id, e)


@router.get("/jobs/{job_id}/detections-tagged")
def api_job_detections_tagged(
    job_id: int,
    refresh: bool = False,
    current_user: models.User = Depends(_get_api_user),
    db: Session = Depends(get_db),
):
    """Return OCR-tagged detections if cached; otherwise enqueue the OCR
    pipeline on the cpu-worker and return immediately with ocr_status="pending".

    The OCR work (one Vision call per instrument circle + one per tile) used to
    run inline on this GET, blocking the request for ~40 API calls and able to
    saturate the threadpool under a burst. It now runs in the background
    (FEATURES #122); the client polls this endpoint until ocr_status != "pending".

    Response shape:
      - ocr_status="ready"   → detections include OCR-resolved entity tags.
      - ocr_status="empty"   → job has no detections to OCR (terminal).
      - ocr_status="pending" → background job enqueued/running; poll again.
    """
    job = db.query(models.Job).filter(models.Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.user_id != current_user.id and current_user.role != "super_admin":
        raise HTTPException(status_code=403, detail="Access denied")

    cache = _cache_path(job)
    if cache and cache.exists() and not refresh:
        try:
            cached = json.loads(cache.read_text())
            # Only serve cache if valve OCR has already been run on it;
            # old caches (pre-valve-OCR) lack this key and must be regenerated.
            if cached.get("valve_ocr_run"):
                cached.setdefault("ocr_status", "ready")
                return cached
            # An "empty" terminal cache is also safe to serve as-is.
            if cached.get("ocr_status") == "empty":
                return cached
        except Exception:
            pass

    # Nothing to OCR → answer instantly (and cache the terminal empty result).
    if not _parse_raw_detections(job):
        result = {"detections": [], "ocr_run": False, "ocr_status": "empty"}
        if cache:
            try:
                cache.write_text(json.dumps(result))
            except Exception:
                pass
        return result

    # Heavy work goes to the background worker; client polls until ready.
    # (refresh only matters for the cache-serve decision above; the background
    # job always recomputes and overwrites the cache.)
    _enqueue_detections_ocr(job_id)
    return {"detections": [], "ocr_run": False, "ocr_status": "pending"}
