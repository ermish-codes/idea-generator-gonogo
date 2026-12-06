from typing import Literal

from pydantic import BaseModel


class StudentProfile(BaseModel):
    user_id: str
    skills: list[str]
    hours_per_week: int
    weeks_available: int
    team_size: int
    compute: Literal["laptop", "free_gpu", "paid"]
    goal: Literal["startup", "portfolio", "course_project"]
    interests: list[str]