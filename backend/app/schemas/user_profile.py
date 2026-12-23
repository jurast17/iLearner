from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AcademicLanguageOption = Literal["uk", "en"]
ProfileCitationStyle = Literal["dstu-8302-2015", "apa-7", "mla", "chicago", "harvard"]
AvatarColorOption = Literal["aqua", "emerald", "cyan", "violet", "amber", "coral"]


class UserProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str
    institution: str
    faculty_group: str
    default_academic_language: AcademicLanguageOption
    default_citation_style: ProfileCitationStyle
    avatar_initials: str
    avatar_color: AvatarColorOption
    updated_at: datetime


class UserProfileUpdate(BaseModel):
    display_name: str = Field(default="", max_length=120)
    institution: str = Field(default="", max_length=255)
    faculty_group: str = Field(default="", max_length=255)
    default_academic_language: AcademicLanguageOption = "uk"
    default_citation_style: ProfileCitationStyle = "dstu-8302-2015"
    avatar_initials: str = Field(default="", max_length=4)
    avatar_color: AvatarColorOption = "aqua"
