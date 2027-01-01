from __future__ import annotations

import io
import re
from typing import Any, Dict, List

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer


def safe_filename(text: str, fallback: str = "CV_ATS") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ _-]+", "", text or "").strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:60] or fallback


def _contact_line(dp: Dict[str, Any]) -> str:
    parts = [
        dp.get("ubicacion", ""),
        dp.get("telefono", ""),
        dp.get("correo", ""),
        dp.get("linkedin", ""),
        dp.get("portafolio", ""),
    ]
    return "  |  ".join(p.strip() for p in parts if p and p.strip())


def _esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def export_cv_to_pdf(content: Dict[str, Any]) -> bytes:
    """
    Genera un PDF ejecutivo de una sola columna, limpio y 100% compatible con sistemas ATS.
    Incluye Habilidades Técnicas categorizadas y Proyectos Destacados.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.52 * inch,
        bottomMargin=0.52 * inch,
        title=f"CV - {content.get('datos_personales', {}).get('nombre', 'Profesional')}",
    )

    navy = colors.HexColor("#0B2545")
    accent = colors.HexColor("#1D4ED8")
    slate = colors.HexColor("#1E293B")
    muted = colors.HexColor("#475569")

    base = getSampleStyleSheet()
    st_name = ParagraphStyle(
        "CVName",
        parent=base["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=22,
        textColor=navy,
        spaceAfter=2,
        alignment=TA_LEFT,
    )
    st_title = ParagraphStyle(
        "CVTitle",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13.5,
        textColor=accent,
        spaceAfter=3,
    )
    st_contact = ParagraphStyle(
        "CVContact",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=8.8,
        leading=11.8,
        textColor=muted,
        spaceAfter=8,
    )
    st_section = ParagraphStyle(
        "CVSection",
        parent=base["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.2,
        leading=13,
        textColor=navy,
        spaceBefore=10,
        spaceAfter=2,
    )
    st_body = ParagraphStyle(
        "CVBody",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9.3,
        leading=13,
        textColor=slate,
        spaceAfter=3.5,
    )
    st_skill_cat = ParagraphStyle(
        "CVSkillCat",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9.2,
        leading=12.6,
        textColor=slate,
        spaceAfter=3,
    )
    st_role = ParagraphStyle(
        "CVRole",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.8,
        leading=12.8,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=5,
        spaceAfter=1,
    )
    st_meta = ParagraphStyle(
        "CVMeta",
        parent=base["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.7,
        leading=11.5,
        textColor=muted,
        spaceAfter=2.8,
    )
    st_bullet = ParagraphStyle(
        "CVBullet",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9.2,
        leading=12.6,
        textColor=slate,
        leftIndent=13,
        firstLineIndent=-8,
        spaceAfter=2,
    )

    story: List[Any] = []
    dp = content.get("datos_personales") or {}
    nombre = (dp.get("nombre") or "CURRÍCULUM VITAE").strip()
    story.append(Paragraph(_esc(nombre.upper()), st_name))

    titulo = (dp.get("titulo_profesional") or "").strip()
    if titulo:
        story.append(Paragraph(_esc(titulo), st_title))

    contact = _contact_line(dp)
    if contact:
        story.append(Paragraph(_esc(contact), st_contact))

    story.append(HRFlowable(width="100%", thickness=1.2, color=navy, spaceBefore=0, spaceAfter=5))

    def add_section_header(title: str) -> None:
        story.append(Paragraph(_esc(title.upper()), st_section))
        story.append(HRFlowable(width="100%", thickness=0.6, color=accent, spaceBefore=0, spaceAfter=4))

    resumen = (content.get("resumen") or "").strip()
    if resumen:
        add_section_header("Resumen Profesional")
        story.append(Paragraph(_esc(resumen), st_body))

    cats = content.get("habilidades_categorizadas") or []
    flat_skills = [str(s).strip() for s in (content.get("habilidades") or []) if str(s).strip()]
    if cats:
        add_section_header("Habilidades Técnicas")
        for cat in cats:
            if not isinstance(cat, dict):
                continue
            cname = str(cat.get("categoria") or "").strip()
            citems = [str(s).strip() for s in (cat.get("habilidades") or []) if str(s).strip()]
            if not citems:
                continue
            prefix = f"<b>{_esc(cname)}:</b> " if cname else ""
            story.append(Paragraph(f"{prefix}{_esc(' · '.join(citems))}", st_skill_cat))
    elif flat_skills:
        add_section_header("Habilidades Técnicas")
        story.append(Paragraph(_esc(" · ".join(flat_skills)), st_body))

    experiencias = content.get("experiencias") or []
    if experiencias:
        add_section_header("Experiencia Profesional")
        for exp in experiencias:
            puesto = (exp.get("puesto") or "").strip()
            if puesto:
                story.append(Paragraph(_esc(puesto), st_role))
            empresa = (exp.get("empresa") or "").strip()
            ubic = (exp.get("ubicacion") or "").strip()
            dates = " – ".join(p.strip() for p in [exp.get("fecha_inicio", ""), exp.get("fecha_fin", "")] if p and p.strip())
            emp_loc = f"{empresa} — {ubic}" if empresa and ubic else (empresa or ubic)
            meta = "  |  ".join(p for p in [emp_loc, dates] if p)
            if meta:
                story.append(Paragraph(_esc(meta), st_meta))
            for tarea in exp.get("tareas") or []:
                t_clean = str(tarea).strip()
                if t_clean:
                    story.append(Paragraph(f"•  {_esc(t_clean)}", st_bullet))
            story.append(Spacer(1, 2.5))

    proyectos = content.get("proyectos") or []
    if proyectos:
        add_section_header("Proyectos Destacados")
        for proj in proyectos:
            parts = [
                (proj.get("nombre") or "").strip(),
                (proj.get("empresa") or "").strip(),
                (proj.get("anio") or "").strip(),
            ]
            head = "  |  ".join(p for p in parts if p)
            if head:
                story.append(Paragraph(_esc(head), st_role))
            for logro in proj.get("logros") or []:
                l_clean = str(logro).strip()
                if l_clean:
                    story.append(Paragraph(f"•  {_esc(l_clean)}", st_bullet))
            story.append(Spacer(1, 2))

    educacion = content.get("educacion") or []
    if educacion:
        add_section_header("Educación")
        for edu in educacion:
            titulo_edu = (edu.get("titulo") or "").strip()
            if titulo_edu:
                story.append(Paragraph(_esc(titulo_edu), st_role))
            inst = (edu.get("institucion") or "").strip()
            dates = " – ".join(p.strip() for p in [edu.get("fecha_inicio", ""), edu.get("fecha_fin", "")] if p and p.strip())
            detalle = (edu.get("detalle") or "").strip()
            meta = "  |  ".join(p for p in [inst, dates, detalle] if p)
            if meta:
                story.append(Paragraph(_esc(meta), st_meta))

    certs = [str(c).strip() for c in (content.get("certificaciones") or []) if str(c).strip()]
    if certs:
        add_section_header("Certificaciones")
        for cert in certs:
            story.append(Paragraph(f"•  {_esc(cert)}", st_bullet))

    idiomas = content.get("idiomas") or []
    if idiomas:
        add_section_header("Idiomas")
        for i in idiomas:
            idioma = (i.get("idioma") or "").strip()
            nivel = (i.get("nivel") or "").strip()
            if not idioma:
                continue
            label = f"•  <b>{_esc(idioma)}:</b> {_esc(nivel)}" if nivel else f"•  {_esc(idioma)}"
            story.append(Paragraph(label, st_bullet))

    doc.build(story)
    return buf.getvalue()


def _set_paragraph_bottom_border(paragraph, color_hex: str = "1D4ED8", sz: str = "6") -> None:
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="3" w:color="{color_hex}"/>'
        f"</w:pBdr>"
    )
    pPr.append(pBdr)


def _add_run_font(
    run,
    name: str = "Calibri",
    size_pt: float = 10,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor | None = None,
) -> None:
    run.font.name = name
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), name)
    rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def export_cv_to_docx(content: Dict[str, Any]) -> bytes:
    """
    Genera un Word (.docx) ejecutivo, editable y 100% compatible con sistemas ATS.
    Incluye Habilidades Técnicas categorizadas y Proyectos Destacados.
    """
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.52)
        section.bottom_margin = Inches(0.52)
        section.left_margin = Inches(0.6)
        section.right_margin = Inches(0.6)

    navy = RGBColor(0x0B, 0x25, 0x45)
    accent = RGBColor(0x1D, 0x4E, 0xD8)
    slate = RGBColor(0x1E, 0x29, 0x3B)
    muted = RGBColor(0x47, 0x55, 0x69)
    dark = RGBColor(0x0F, 0x17, 0x2A)

    dp = content.get("datos_personales") or {}
    p_name = doc.add_paragraph()
    p_name.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_name.paragraph_format.space_after = Pt(1)
    r_name = p_name.add_run((dp.get("nombre") or "CURRÍCULUM VITAE").strip().upper())
    _add_run_font(r_name, size_pt=19, bold=True, color=navy)

    if (dp.get("titulo_profesional") or "").strip():
        p_title = doc.add_paragraph()
        p_title.paragraph_format.space_after = Pt(2)
        r_title = p_title.add_run(dp["titulo_profesional"].strip())
        _add_run_font(r_title, size_pt=10.6, bold=True, color=accent)

    contact = _contact_line(dp)
    p_contact = doc.add_paragraph()
    p_contact.paragraph_format.space_after = Pt(7)
    if contact:
        r_contact = p_contact.add_run(contact)
        _add_run_font(r_contact, size_pt=8.9, color=muted)
    _set_paragraph_bottom_border(p_contact, color_hex="0B2545", sz="10")

    def add_section(title: str) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(9)
        p.paragraph_format.space_after = Pt(3.5)
        r = p.add_run(title.upper())
        _add_run_font(r, size_pt=10.2, bold=True, color=navy)
        _set_paragraph_bottom_border(p, color_hex="1D4ED8", sz="6")

    resumen = (content.get("resumen") or "").strip()
    if resumen:
        add_section("Resumen Profesional")
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(resumen)
        _add_run_font(r, size_pt=9.5, color=slate)

    cats = content.get("habilidades_categorizadas") or []
    flat_skills = [str(s).strip() for s in (content.get("habilidades") or []) if str(s).strip()]
    if cats:
        add_section("Habilidades Técnicas")
        for cat in cats:
            if not isinstance(cat, dict):
                continue
            cname = str(cat.get("categoria") or "").strip()
            citems = [str(s).strip() for s in (cat.get("habilidades") or []) if str(s).strip()]
            if not citems:
                continue
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2.4)
            p.paragraph_format.line_spacing = 1.14
            if cname:
                rc = p.add_run(f"{cname}: ")
                _add_run_font(rc, size_pt=9.4, bold=True, color=dark)
            ri = p.add_run(" · ".join(citems))
            _add_run_font(ri, size_pt=9.4, color=slate)
    elif flat_skills:
        add_section("Habilidades Técnicas")
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.16
        r = p.add_run(" · ".join(flat_skills))
        _add_run_font(r, size_pt=9.5, color=slate)

    experiencias = content.get("experiencias") or []
    if experiencias:
        add_section("Experiencia Profesional")
        for exp in experiencias:
            puesto = (exp.get("puesto") or "").strip()
            if puesto:
                p_role = doc.add_paragraph()
                p_role.paragraph_format.space_before = Pt(4.5)
                p_role.paragraph_format.space_after = Pt(1)
                r_role = p_role.add_run(puesto)
                _add_run_font(r_role, size_pt=10, bold=True, color=dark)
            empresa = (exp.get("empresa") or "").strip()
            ubic = (exp.get("ubicacion") or "").strip()
            dates = " – ".join(p.strip() for p in [exp.get("fecha_inicio", ""), exp.get("fecha_fin", "")] if p and p.strip())
            emp_loc = f"{empresa} — {ubic}" if empresa and ubic else (empresa or ubic)
            meta = "  |  ".join(p for p in [emp_loc, dates] if p)
            if meta:
                p_meta = doc.add_paragraph()
                p_meta.paragraph_format.space_after = Pt(2)
                r_meta = p_meta.add_run(meta)
                _add_run_font(r_meta, size_pt=8.9, italic=True, color=muted)
            for tarea in exp.get("tareas") or []:
                t_clean = str(tarea).strip()
                if t_clean:
                    pb = doc.add_paragraph(style="List Bullet")
                    pb.paragraph_format.space_after = Pt(1.6)
                    pb.paragraph_format.line_spacing = 1.12
                    rb = pb.add_run(t_clean)
                    _add_run_font(rb, size_pt=9.3, color=slate)

    proyectos = content.get("proyectos") or []
    if proyectos:
        add_section("Proyectos Destacados")
        for proj in proyectos:
            parts = [
                (proj.get("nombre") or "").strip(),
                (proj.get("empresa") or "").strip(),
                (proj.get("anio") or "").strip(),
            ]
            head = "  |  ".join(p for p in parts if p)
            if head:
                p_pr = doc.add_paragraph()
                p_pr.paragraph_format.space_before = Pt(4)
                p_pr.paragraph_format.space_after = Pt(1.2)
                r_pr = p_pr.add_run(head)
                _add_run_font(r_pr, size_pt=9.8, bold=True, color=dark)
            for logro in proj.get("logros") or []:
                l_clean = str(logro).strip()
                if l_clean:
                    pb = doc.add_paragraph(style="List Bullet")
                    pb.paragraph_format.space_after = Pt(1.5)
                    pb.paragraph_format.line_spacing = 1.12
                    rb = pb.add_run(l_clean)
                    _add_run_font(rb, size_pt=9.3, color=slate)

    educacion = content.get("educacion") or []
    if educacion:
        add_section("Educación")
        for edu in educacion:
            titulo_edu = (edu.get("titulo") or "").strip()
            if titulo_edu:
                p_e = doc.add_paragraph()
                p_e.paragraph_format.space_before = Pt(3.5)
                p_e.paragraph_format.space_after = Pt(1)
                r_e = p_e.add_run(titulo_edu)
                _add_run_font(r_e, size_pt=9.8, bold=True, color=dark)
            inst = (edu.get("institucion") or "").strip()
            dates = " – ".join(p.strip() for p in [edu.get("fecha_inicio", ""), edu.get("fecha_fin", "")] if p and p.strip())
            detalle = (edu.get("detalle") or "").strip()
            meta = "  |  ".join(p for p in [inst, dates, detalle] if p)
            if meta:
                p_m = doc.add_paragraph()
                p_m.paragraph_format.space_after = Pt(2)
                r_m = p_m.add_run(meta)
                _add_run_font(r_m, size_pt=8.9, italic=True, color=muted)

    certs = [str(c).strip() for c in (content.get("certificaciones") or []) if str(c).strip()]
    if certs:
        add_section("Certificaciones")
        for cert in certs:
            pb = doc.add_paragraph(style="List Bullet")
            pb.paragraph_format.space_after = Pt(1.5)
            rb = pb.add_run(cert)
            _add_run_font(rb, size_pt=9.3, color=slate)

    idiomas = content.get("idiomas") or []
    if idiomas:
        add_section("Idiomas")
        for i in idiomas:
            idioma = (i.get("idioma") or "").strip()
            nivel = (i.get("nivel") or "").strip()
            if not idioma:
                continue
            pb = doc.add_paragraph(style="List Bullet")
            pb.paragraph_format.space_after = Pt(1.4)
            if nivel:
                r1 = pb.add_run(f"{idioma}: ")
                _add_run_font(r1, size_pt=9.3, bold=True, color=dark)
                r2 = pb.add_run(nivel)
                _add_run_font(r2, size_pt=9.3, color=slate)
            else:
                r1 = pb.add_run(idioma)
                _add_run_font(r1, size_pt=9.3, color=slate)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
