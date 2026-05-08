import os
import asyncio
import httpx
from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from app.models.recording import Base, SoundRecording, SoundSource, RecordingStatus
from app.services.translation_service import translator
from app.services.ai_service import ai_service
from app.services.harvester_service import harvester_service

app = FastAPI(title="Soundscapes of Abu Dhabi")

# Database Setup
SQLALCHEMY_DATABASE_URL = "sqlite:///./data/soundscapes.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)

# Setup static files and templates
os.makedirs("app/static", exist_ok=True)
os.makedirs("app/templates", exist_ok=True)
os.makedirs("data/recordings", exist_ok=True)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.mount("/data", StaticFiles(directory="data"), name="data")

templates = Jinja2Templates(directory="app/templates")

# Synchronous translation helper for templates
def t_sync(text: str, lang: str):
    if not text or lang == "en": return text
    try:
        return translator.translate_sync(text, lang)
    except:
        return text

# Inject variables into all templates
@app.middleware("http")
async def add_translation_to_request(request: Request, call_next):
    lang = request.cookies.get("preferred_lang", "en")
    request.state.lang = lang
    response = await call_next(request)
    return response

def get_template_context(request: Request, extra: dict = None):
    lang = getattr(request.state, 'lang', 'en')
    context = {
        "current_lang": lang,
        "t": lambda text: t_sync(text, lang)
    }
    if extra:
        context.update(extra)
    return context

@app.get("/set-lang/{lang}")
async def set_lang(request: Request, lang: str):
    referer = request.headers.get("referer", "/")
    response = RedirectResponse(url=referer, status_code=303)
    response.set_cookie(key="preferred_lang", value=lang)
    return response

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    db = SessionLocal()
    stats = {
        "collected": db.query(SoundRecording).filter(SoundRecording.status == RecordingStatus.APPROVED).count(),
        "pending": db.query(SoundRecording).filter(SoundRecording.status == RecordingStatus.PENDING).count(),
        "missing_metadata": db.query(SoundRecording).filter(SoundRecording.description == "").count(),
        "ethical_review": db.query(SoundRecording).filter(SoundRecording.voices_present == "true").count()
    }
    recent = db.query(SoundRecording).order_by(SoundRecording.created_at.desc()).limit(5).all()
    categories = db.query(SoundRecording.category, func.count(SoundRecording.id)).group_by(SoundRecording.category).all()
    db.close()
    return templates.TemplateResponse(request, "index.html", get_template_context(request, {
        "stats": stats, "recent_recordings": recent, "category_stats": {c: count for c, count in categories},
        "temp": 28
    }))

@app.post("/upload")
async def handle_upload(
    title: str = Form(...), description: str = Form(""), location_name: str = Form(""),
    latitude: float = Form(None), longitude: float = Form(None), category: str = Form("urban"),
    voices_present: str = Form("no"), consent_obtained: str = Form("na"),
    access_level: str = Form("private"), audio_file: UploadFile = File(...),
    date_recorded: str = Form(None), cultural_context: str = Form("")
):
    db = SessionLocal()
    try:
        from datetime import datetime
        try:
            dt = datetime.strptime(date_recorded, '%Y-%m-%d') if date_recorded else datetime.utcnow()
        except ValueError:
            dt = datetime.utcnow()

        # Always run AI to improve metadata in the background
        sug = await ai_service.suggest_metadata(title, description)
        
        # If user title/desc are very short, use AI suggestions
        final_title = title if len(title) > 20 else sug.get("archival_title", title)
        final_desc = description if len(description) > 50 else sug.get("expanded_description", description)
        
        # Infer location if missing
        final_location = location_name
        if not final_location or final_location.lower() == "unknown":
            final_location = sug.get("suggested_location", "Abu Dhabi")

        file_path = f"data/recordings/{audio_file.filename}"
        with open(file_path, "wb") as b: b.write(await audio_file.read())
        
        rec = SoundRecording(
            title=final_title, 
            description=final_desc, 
            location_name=final_location,
            latitude=latitude, longitude=longitude, 
            category=sug.get("suggested_categories", [category])[0].lower() if isinstance(sug.get("suggested_categories"), list) and sug.get("suggested_categories") else category,
            voices_present=voices_present, consent_obtained=consent_obtained,
            access_level=access_level, file_path=file_path,
            date_recorded=dt, cultural_context=cultural_context,
            source=SoundSource.STUDENT, status=RecordingStatus.PENDING,
            ai_tags=", ".join(sug.get("keywords", [])),
            ai_ethical_flags=", ".join(sug.get("ethical_flags", [])) if isinstance(sug.get("ethical_flags"), list) else ""
        )
        db.add(rec); db.commit()
    finally: db.close()
    return RedirectResponse(url="/review", status_code=303)

@app.post("/ai/suggest-metadata")
async def suggest_metadata(request: Request):
    form = await request.form()
    sug = await ai_service.suggest_metadata(form.get("title", ""), form.get("description", ""))
    return templates.TemplateResponse(request, "partials/ai_suggestions.html", get_template_context(request, {"suggestions": sug}))

@app.get("/upload", response_class=HTMLResponse)
async def upload_page(request: Request):
    return templates.TemplateResponse(request, "upload.html", get_template_context(request))

@app.get("/harvest", response_class=HTMLResponse)
async def harvest_page(request: Request):
    return templates.TemplateResponse(request, "harvest.html", get_template_context(request))

@app.post("/harvest")
async def handle_harvest(request: Request):
    form = await request.form()
    res = await harvester_service.harvest_from_url(form.get("url"))
    if not res.get("success"):
        return templates.TemplateResponse(request, "partials/error.html", get_template_context(request, {"message": res.get('error')}))
    return templates.TemplateResponse(request, "partials/harvest_result.html", get_template_context(request, {"result": res}))

@app.post("/harvest/confirm")
async def confirm_harvest(request: Request):
    form = await request.form()
    title, desc = form.get("title"), form.get("description")
    sug = await ai_service.suggest_metadata(title, desc)
    db = SessionLocal()
    try:
        rec = SoundRecording(
            title=sug.get("archival_title", title),
            description=sug.get("expanded_description", desc),
            location_name=sug.get("suggested_location", form.get("location_name", "Abu Dhabi")),
            file_path=form.get("file_path"), original_url=form.get("url"),
            source=SoundSource.HARVESTED, status=RecordingStatus.PENDING,
            category=sug.get("suggested_categories", ["urban"])[0].lower() if isinstance(sug.get("suggested_categories"), list) else "urban",
            ai_tags=", ".join(sug.get("keywords", [])),
            ai_ethical_flags=", ".join(sug.get("ethical_flags", [])) if isinstance(sug.get("ethical_flags"), list) else ""
        )
        db.add(rec); db.commit()
    finally: db.close()
    return HTMLResponse('''
        <div class="p-6 bg-green-50 border border-green-100 rounded-xl flex items-center gap-4 animate-in zoom-in duration-300">
            <div class="w-10 h-10 rounded-full bg-green-500 flex items-center justify-center text-white">
                <i data-lucide="check-circle-2" class="w-6 h-6"></i>
            </div>
            <div>
                <p class="text-sm font-bold text-green-800">Recording Archived</p>
                <p class="text-xs text-green-600">Successfully added to the review queue.</p>
            </div>
            <script>lucide.createIcons();</script>
        </div>
    ''')

@app.get("/review", response_class=HTMLResponse)
async def review_page(request: Request):
    db = SessionLocal()
    recs = db.query(SoundRecording).filter(SoundRecording.status == RecordingStatus.PENDING).all()
    db.close()
    return templates.TemplateResponse(request, "review.html", get_template_context(request, {"recordings": recs}))

@app.get("/recording/{recording_id}", response_class=HTMLResponse)
async def recording_details(request: Request, recording_id: int):
    db = SessionLocal()
    rec = db.query(SoundRecording).filter(SoundRecording.id == recording_id).first()
    db.close()
    if not rec:
        return RedirectResponse(url="/explorer")
    return templates.TemplateResponse(request, "recording_details.html", get_template_context(request, {"recording": rec}))

@app.post("/review/{recording_id}/approve")
async def approve_recording(request: Request, recording_id: int):
    db = SessionLocal()
    rec = db.query(SoundRecording).filter(SoundRecording.id == recording_id).first()
    if rec: rec.status = RecordingStatus.APPROVED; db.commit()
    db.close()
    return templates.TemplateResponse(request, "partials/review_success.html", get_template_context(request))

@app.post("/review/{recording_id}/reject")
async def reject_recording(request: Request, recording_id: int):
    db = SessionLocal()
    rec = db.query(SoundRecording).filter(SoundRecording.id == recording_id).first()
    if rec: rec.status = RecordingStatus.REJECTED; db.commit()
    db.close()
    return HTMLResponse("")

@app.get("/explorer", response_class=HTMLResponse)
async def explorer_page(request: Request):
    db = SessionLocal()
    recs = db.query(SoundRecording).order_by(SoundRecording.created_at.desc()).all()
    db.close()
    return templates.TemplateResponse(request, "explorer.html", get_template_context(request, {"recordings": recs}))

@app.get("/api/map-data")
async def map_data():
    db = SessionLocal()
    recs = db.query(SoundRecording).all()
    import random
    res = [{"id": r.id, "title": r.title, "lat": r.latitude or (24.45 + (random.random()-0.5)*0.1), "lng": r.longitude or (54.37 + (random.random()-0.5)*0.1), "category": r.category, "file_path": r.file_path} for r in recs]
    db.close()
    return res

@app.get("/map", response_class=HTMLResponse)
async def map_page(request: Request):
    return templates.TemplateResponse(request, "map.html", get_template_context(request))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
