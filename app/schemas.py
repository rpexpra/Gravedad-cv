from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class PersonalInfo(BaseModel):
    nombre: str = ""
    titulo_profesional: str = ""
    correo: str = ""
    telefono: str = ""
    ubicacion: str = ""
    linkedin: str = ""
    portafolio: str = ""


class SkillCategory(BaseModel):
    categoria: str = ""
    habilidades: List[str] = Field(default_factory=list)


class ExperienceItem(BaseModel):
    id: str = ""
    empresa: str = ""
    puesto: str = ""
    fecha_inicio: str = ""
    fecha_fin: str = ""
    ubicacion: str = ""
    tareas: List[str] = Field(default_factory=list)


class ProjectItem(BaseModel):
    id: str = ""
    nombre: str = ""
    empresa: str = ""
    anio: str = ""
    logros: List[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    id: str = ""
    institucion: str = ""
    titulo: str = ""
    fecha_inicio: str = ""
    fecha_fin: str = ""
    detalle: str = ""


class LanguageItem(BaseModel):
    idioma: str = ""
    nivel: str = ""


class MasterProfile(BaseModel):
    resumen: str = ""
    datos_personales: PersonalInfo = Field(default_factory=PersonalInfo)
    experiencias: List[ExperienceItem] = Field(default_factory=list)
    proyectos: List[ProjectItem] = Field(default_factory=list)
    educacion: List[EducationItem] = Field(default_factory=list)
    habilidades: List[str] = Field(default_factory=list)
    habilidades_categorizadas: List[SkillCategory] = Field(default_factory=list)
    certificaciones: List[str] = Field(default_factory=list)
    idiomas: List[LanguageItem] = Field(default_factory=list)
    texto_original: str = ""
    nombre_archivo_origen: str = ""
    updated_at: Optional[str] = None


class JobInput(BaseModel):
    titulo_puesto: str
    empresa: str = ""
    descripcion: str


class ATSAnalysis(BaseModel):
    puntaje_total: int = 0
    puntaje_palabras_clave: int = 0
    puntaje_resumen: int = 0
    puntaje_experiencia: int = 0
    puntaje_formato: int = 0
    palabras_encontradas: List[str] = Field(default_factory=list)
    palabras_faltantes: List[str] = Field(default_factory=list)
    palabras_objetivo: List[str] = Field(default_factory=list)
    sugerencias: List[str] = Field(default_factory=list)
    resumen_cambios: List[str] = Field(default_factory=list)
    usado_gemini: bool = False
    nota_motor: str = ""


class AdaptedCVContent(BaseModel):
    resumen: str = ""
    datos_personales: PersonalInfo = Field(default_factory=PersonalInfo)
    experiencias: List[ExperienceItem] = Field(default_factory=list)
    proyectos: List[ProjectItem] = Field(default_factory=list)
    educacion: List[EducationItem] = Field(default_factory=list)
    habilidades: List[str] = Field(default_factory=list)
    habilidades_categorizadas: List[SkillCategory] = Field(default_factory=list)
    certificaciones: List[str] = Field(default_factory=list)
    idiomas: List[LanguageItem] = Field(default_factory=list)


class AdaptedCVUpdate(BaseModel):
    titulo_puesto: str
    empresa: str = ""
    descripcion_puesto: str
    contenido: AdaptedCVContent


class SettingsUpdate(BaseModel):
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    clear_api_key: bool = False
