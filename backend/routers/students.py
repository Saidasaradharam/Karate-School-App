from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from database import get_db
from models.models import (
    User, Student, UserRole, ActiveBeltGrade, FeeRecord,
    OfflinePaymentRequest, Attendance, PromotionRequest,
    Notification, RolePromotion, Photo, BranchRequest, AdminBranch
)
from auth.dependencies import get_current_user, require_admin, require_super_admin, get_admin_branch_ids
from pydantic import BaseModel
from typing import Optional
import secrets
import string
from utils.sanitize import sanitize

router = APIRouter(prefix="/students", tags=["Students"])

class StudentCreate(BaseModel):
    full_name: str
    dob: str
    parent_name: str
    address: str
    contact: str
    belt_grade: str
    last_graduation_date: Optional[str] = None
    emergency_contact: str

class StudentUpdate(BaseModel):
    full_name: Optional[str] = None
    address: Optional[str] = None
    contact: Optional[str] = None
    belt_grade: Optional[str] = None
    last_graduation_date: Optional[str] = None
    emergency_contact: Optional[str] = None

class UserProfileUpdate(BaseModel):
    profile_picture: Optional[str] = None


def validate_belt_grade(belt_grade: str, db: Session):
    grade = db.query(ActiveBeltGrade).filter(
        ActiveBeltGrade.grade == belt_grade,
        ActiveBeltGrade.is_active == True
    ).first()
    if not grade:
        raise HTTPException(status_code=400, detail=f"Invalid or inactive belt grade: {belt_grade}")

def generate_temporary_password() -> str:
    groups = [
        string.ascii_uppercase,
        string.ascii_lowercase,
        string.digits,
        "!@#$%^&*"
    ]
    required_characters = [secrets.choice(group) for group in groups]
    all_characters = "".join(groups)
    remaining_characters = [
        secrets.choice(all_characters)
        for _ in range(12)
    ]
    password_characters = required_characters + remaining_characters
    secrets.SystemRandom().shuffle(password_characters)
    return "".join(password_characters)

@router.post("/register")
def register_student(data: StudentCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if current_user.role != UserRole.student:
        raise HTTPException(status_code=403, detail="Only students can register a profile")
    existing = db.query(Student).filter(Student.user_id == current_user.id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Student profile already exists")
    validate_belt_grade(data.belt_grade, db)
    student = Student(
        user_id=current_user.id,
        full_name=data.full_name,
        dob=data.dob,
        parent_name=data.parent_name,
        address=data.address,
        contact=data.contact,
        belt_grade=data.belt_grade,
        last_graduation_date=data.last_graduation_date,
        emergency_contact=data.emergency_contact
    )
    db.add(student)
    db.commit()
    db.refresh(student)
    return student

@router.get("/me")
def get_my_profile(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    student = db.query(Student).filter(Student.user_id == current_user.id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found")
    return student

@router.put("/me")
def update_my_profile(data: StudentUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    student = db.query(Student).filter(Student.user_id == current_user.id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found")
    if data.belt_grade:
        validate_belt_grade(data.belt_grade, db)
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(student, field, value)
    db.commit()
    db.refresh(student)
    return student

@router.get("/")
def get_students(
    branch_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    branch_ids = get_admin_branch_ids(db, current_user)
    if branch_id:
        if branch_id not in branch_ids and current_user.role != UserRole.super_admin:
            raise HTTPException(status_code=403, detail="Access denied")
        branch_ids = [branch_id]
    students = db.query(Student).join(User).filter(
        User.branch_id.in_(branch_ids),
        User.role == UserRole.student
    ).all()

    result = []
    for s in students:
        student_user = db.query(User).filter(User.id == s.user_id).first()
        result.append({
            "id": s.id,
            "user_id": s.user_id,
            "full_name": s.full_name,
            "belt_grade": s.belt_grade,
            "contact": s.contact,
            "dob": s.dob,
            "address": s.address,
            "parent_name": s.parent_name,
            "emergency_contact": s.emergency_contact,
            "last_graduation_date": s.last_graduation_date,
            "created_at": str(s.created_at),
            "branch_id": student_user.branch_id if student_user else None
        })
    return result

@router.get("/{student_id}")
def get_student(student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    if current_user.role == UserRole.admin:
        branch_ids = get_admin_branch_ids(db, current_user)
        if student.user.branch_id not in branch_ids:
            raise HTTPException(status_code=403, detail="Access denied")
    return student

@router.put("/{student_id}/password")
def reset_student_password(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    if student.user.role != UserRole.student:
        raise HTTPException(status_code=403, detail="Password resets are only allowed for student accounts")

    if current_user.role == UserRole.admin:
        branch_ids = get_admin_branch_ids(db, current_user)
        if student.user.branch_id not in branch_ids:
            raise HTTPException(status_code=403, detail="Access denied")

    from auth.utils import hash_password

    temporary_password = generate_temporary_password()
    student.user.hashed_password = hash_password(temporary_password)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not reset student password")
    return {
        "message": "Student password reset successfully",
        "temporary_password": temporary_password
    }

@router.delete("/{student_id}")
def delete_student(student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    if current_user.role == UserRole.admin:
        branch_ids = get_admin_branch_ids(db, current_user)
        if student.user.branch_id not in branch_ids:
            raise HTTPException(status_code=403, detail="Access denied")

    user_id = student.user_id

    try:
        db.query(FeeRecord).filter(FeeRecord.student_id == student_id).delete(synchronize_session=False)
        db.query(OfflinePaymentRequest).filter(OfflinePaymentRequest.student_id == student_id).delete(synchronize_session=False)
        db.query(Attendance).filter(Attendance.student_id == student_id).delete(synchronize_session=False)
        db.query(PromotionRequest).filter(PromotionRequest.student_id == student_id).delete(synchronize_session=False)
        db.query(PromotionRequest).filter(PromotionRequest.reviewed_by == user_id).update(
            {PromotionRequest.reviewed_by: None},
            synchronize_session=False
        )
        db.query(ActiveBeltGrade).filter(ActiveBeltGrade.updated_by == user_id).update(
            {ActiveBeltGrade.updated_by: None},
            synchronize_session=False
        )
        db.query(Notification).filter(
            (Notification.user_id == user_id) | (Notification.triggered_by == user_id)
        ).delete(synchronize_session=False)
        db.query(RolePromotion).filter(
            (RolePromotion.user_id == user_id) | (RolePromotion.promoted_by == user_id)
        ).delete(synchronize_session=False)
        db.query(Photo).filter(Photo.uploader_id == user_id).delete(synchronize_session=False)
        db.query(AdminBranch).filter(AdminBranch.admin_id == user_id).delete(synchronize_session=False)
        db.query(BranchRequest).filter(BranchRequest.requested_by == user_id).delete(synchronize_session=False)
        db.query(OfflinePaymentRequest).filter(OfflinePaymentRequest.admin_id == user_id).delete(synchronize_session=False)
        db.query(Attendance).filter(Attendance.marked_by == user_id).delete(synchronize_session=False)

        db.delete(student)
        db.flush()
        db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Student could not be deleted because related records still exist"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not delete student"
        )
    return {"message": "Student deleted"}

@router.put("/me/profile-picture")
def update_profile_picture(data: UserProfileUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if not data.profile_picture:
        raise HTTPException(status_code=400, detail="No profile picture URL provided")
    current_user.profile_picture = data.profile_picture
    db.commit()
    return {"message": "Profile picture updated", "profile_picture": current_user.profile_picture}