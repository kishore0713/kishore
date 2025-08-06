from fastapi import FastAPI, Depends, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from database import SessionLocal, engine
import models
import crud
import pandas as pd
import io

# Create DB tables
models.Base.metadata.create_all(bind=engine)

# FastAPI app
app = FastAPI()
templates = Jinja2Templates(directory="templates")

# DB session dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ---------------- ROUTES ----------------

@app.get("/", response_class=HTMLResponse)
def home():
    return RedirectResponse(url="/login")

# -------- LOGIN PAGE --------
@app.get("/login", response_class=HTMLResponse)
def get_login(request: Request):
    return templates.TemplateResponse("login.html", {
        "request": request,
        "msg": request.query_params.get("msg", ""),
        "error": request.query_params.get("error", "")
    })

@app.post("/login", response_class=HTMLResponse)
def post_login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    user = crud.authenticate_user(db, email, password)
    if user:
        if user.role == "admin":
            return RedirectResponse(url="/signup", status_code=303)
        elif user.role == "user":
            return RedirectResponse(url="/filter", status_code=303)

    return templates.TemplateResponse("login.html", {
        "request": request,
        "msg": "",
        "error": "The entered email or password is incorrect"
    })

# -------- SIGNUP PAGE (admin dashboard + CSV Upload) --------
@app.get("/signup", response_class=HTMLResponse)
def get_signup(request: Request):
    return templates.TemplateResponse("signup.html", {
        "request": request,
        "msg": request.query_params.get("msg", ""),
        "error": request.query_params.get("error", "")
    })

@app.post("/signup", response_class=HTMLResponse)
def post_signup(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    phone_number: str = Form(...),
    db: Session = Depends(get_db)
):
    if crud.get_user_by_email(db, email):
        return templates.TemplateResponse("signup.html", {
            "request": request,
            "msg": "",
            "error": "Email already registered."
        })

    crud.create_user(db, username, email, password, phone_number, role="user")

    return RedirectResponse(url="/login?msg=Signup+successful!+Please+login.", status_code=303)

# -------- CSV Upload Route --------
@app.post("/upload", response_class=HTMLResponse)
async def upload_csv(
    request: Request,
    csv_file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    if not csv_file.filename.endswith('.csv'):
        return templates.TemplateResponse("signup.html", {
            "request": request,
            "error": "Please upload a valid CSV file."
        })

    try:
        result = crud.insert_candidates_from_csv(db, csv_file)  # ✅ updated function name
        return templates.TemplateResponse("signup.html", {
            "request": request,
            "msg": result["message"]
        })
    except Exception as e:
        return templates.TemplateResponse("signup.html", {
            "request": request,
            "error": f"Upload failed: {str(e)}"
        })

# -------- FILTER PAGE --------
@app.get("/filter", response_class=HTMLResponse)
def get_filter(request: Request):
    return templates.TemplateResponse("filter.html", {
        "request": request,
        "results": None,
        "skill": "",
        "location": "",
        "experience": "",
        "search_attempted": False
    })

@app.post("/filter", response_class=HTMLResponse)
def post_filter(
    request: Request,
    skill: str = Form(...),
    location: str = Form(None),
    experience: str = Form(None),
    db: Session = Depends(get_db)
):
    min_exp = None
    max_exp = None
    if experience:
        experience = experience.strip()
        if "-" in experience:
            parts = experience.split("-")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                min_exp = int(parts[0])
                max_exp = int(parts[1])
        elif experience.isdigit():
            min_exp = int(experience)

    skills_list = [s.strip().lower() for s in skill.split(",") if s.strip()]
    results = crud.search_candidates_with_all_skills(db, skills_list, location, min_exp, max_exp)

    return templates.TemplateResponse("filter.html", {
        "request": request,
        "results": results,
        "skill": skill,
        "location": location or "",
        "experience": experience or "",
        "search_attempted": True
    })

# -------- DOWNLOAD EXCEL --------
@app.post("/download_excel")
def download_excel(
    skill: str = Form(...),
    location: str = Form(""),
    experience: str = Form(""),
    db: Session = Depends(get_db)
):
    min_exp = None
    max_exp = None
    if experience:
        experience = experience.strip()
        if "-" in experience:
            parts = experience.split("-")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                min_exp = int(parts[0])
                max_exp = int(parts[1])
        elif experience.isdigit():
            min_exp = int(experience)

    skills_list = [s.strip().lower() for s in skill.split(",") if s.strip()]
    results = crud.search_candidates_with_all_skills(db, skills_list, location, min_exp, max_exp)

    data = [{
        "Name": r.candidate_name,
        "Contact": r.contact,
        "Email": r.email,
        "Location": r.location,
        "Skillset": r.skillset,
        "Experience": r.relevant_experience,
        "IT Exp": r.it_experience,
        "Education": r.education,
        "Company": r.company,
        "Resume": r.resume_links,
        "Comment": r.comments,
        "Clients": r.client,
        "Notice Period": r.notice_period,
    } for r in results]

    df = pd.DataFrame(data)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name="Candidates")
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={"Content-Disposition": "attachment; filename=candidates.xlsx"}
    )

# -------- Upload Excel --------
@app.post("/upload_excel")
def upload_excel(file: UploadFile = File(...), db: Session = Depends(get_db)):
    df = pd.read_excel(file.file)
    for _, row in df.iterrows():
        candidate = models.Candidate(
            candidate_name=row.get("Name", ""),
            contact=row.get("Contact", ""),
            email=row.get("Email", ""),
            location=row.get("Location", ""),
            skillset=row.get("Skillset", ""),
            relevant_experience=row.get("Experience", ""),
            it_experience=row.get("IT Exp", ""),
            education=row.get("Education", ""),
            company=row.get("Company", ""),
            resume_links=row.get("Resume", ""),
            comments=row.get("Comment", ""),
            client=row.get("Clients", ""),
            notice_period=row.get("Notice Period", "")
        )
        db.add(candidate)
    db.commit()
    return RedirectResponse(url="/filter", status_code=303)

# -------- LOGOUT --------
@app.get("/logout", response_class=HTMLResponse)
def logout():
    return RedirectResponse(url="/login")
