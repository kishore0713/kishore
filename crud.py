from sqlalchemy.orm import Session
import models
import bcrypt
import re
import csv
from io import StringIO
from fastapi import UploadFile
from typing import List, Optional

# ==========================
# USER MANAGEMENT FUNCTIONS
# ==========================

def create_user(
    db: Session,
    username: str,
    email: str,
    password: str,
    phone_number: str,
    role: str = "user"
):
    hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode('utf-8')
    new_user = models.User(
        username=username,
        email=email,
        password=hashed_password,
        phone_number=phone_number,
        role=role
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user

def get_user_by_email(db: Session, email: str):
    return db.query(models.User).filter(models.User.email == email).first()

def authenticate_user(db: Session, email: str, password: str):
    user = get_user_by_email(db, email)
    if user and bcrypt.checkpw(password.encode(), user.password.encode()):
        return user
    return None

# ==========================
# CANDIDATE MANAGEMENT
# ==========================

def extract_years_from_string(exp_str: str):
    if exp_str:
        match = re.search(r"(\d+)\s*year", exp_str.lower())
        if match:
            return int(match.group(1))
    return 0

def search_candidates_advanced(
    db: Session,
    skills_list: List[str],
    location: str = "",
    min_exp: Optional[int] = None,
    max_exp: Optional[int] = None,
    relevant_skill: Optional[str] = None,
    relevant_exp: Optional[int] = None,
    education_keywords: Optional[List[str]] = None,
    notice_period: Optional[str] = None
):
    query = db.query(models.Candidate)

    if location:
        query = query.filter(models.Candidate.location.ilike(f"%{location}%"))

    if notice_period:
        query = query.filter(models.Candidate.notice_period.ilike(f"%{notice_period}%"))

    candidates = query.all()
    filtered = []

    for candidate in candidates:
        if not candidate.skillset:
            continue

        candidate_skills = [s.strip().lower() for s in candidate.skillset.split(',')]
        if not all(skill.lower() in candidate_skills for skill in skills_list):
            continue

        candidate_exp = extract_years_from_string(candidate.it_experience)

        if min_exp is not None and candidate_exp < min_exp:
            continue
        if max_exp is not None and candidate_exp > max_exp:
            continue

        # Check relevant experience (optional)
        if relevant_skill and relevant_exp is not None:
            if candidate.relevant_experience:
                pattern = re.compile(rf"(\d+)\s*year.*{relevant_skill}", re.IGNORECASE)
                match = pattern.search(candidate.relevant_experience)
                if match:
                    years = int(match.group(1))
                    if years < relevant_exp:
                        continue
                else:
                    continue

        # Check education keywords (optional)
        if education_keywords and candidate.education:
            edu_lower = candidate.education.lower()
            if not any(edu.lower() in edu_lower for edu in education_keywords):
                continue

        filtered.append(candidate)

    return filtered

# ==========================
# CANDIDATE CSV INSERT
# ==========================

def insert_candidates_from_csv(db: Session, file: UploadFile):
    """
    Reads a CSV file and inserts candidates into the database.
    Expected CSV header:
    id,candidate_name,contact,email,location,skillset,it_experience,
    relevant_experience,education,company,notice_period
    """
    content = file.file.read().decode("utf-8")
    csv_reader = csv.DictReader(StringIO(content))

    inserted = []
    for row in csv_reader:
        candidate = models.Candidate(
            candidate_name=row.get("candidate_name", ""),
            contact=row.get("contact", ""),
            email=row.get("email", ""),
            location=row.get("location", ""),
            skillset=row.get("skillset", ""),
            it_experience=row.get("it_experience", ""),
            relevant_experience=row.get("relevant_experience", ""),
            education=row.get("education", ""),
            company=row.get("company", ""),
            notice_period=row.get("notice_period", "")
        )
        db.add(candidate)
        inserted.append(candidate)

    db.commit()
    return {"inserted_count": len(inserted), "message": "Candidates inserted successfully"}
