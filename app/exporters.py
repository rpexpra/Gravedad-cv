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
    Genera un PDF de una sola columna, limpio y 100% compatible con sistemas ATS.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title=f"CV - {content.get('datos_personales', {}).get('nombre', 'Profesional')}",
    )

    navy = colors.HexColor("#0B2545")
    accent = colors.HexColor("#1D4ED8")
    slate = colors.HexColor("#334155")
    muted = colors.HexColor("#475569")

    base = getSampleStyleSheet()
    st_name = ParagraphStyle(
        "CVName",
        parent=base["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=23,
        textColor=navy,
        spaceAfter=2,
        alignment=TA_LEFT,
    )
    st_title = ParagraphStyle(
        "CVTitle",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=accent,
        spaceAfter=4,
    )
    st_contact = ParagraphStyle(
        "CVContact",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=muted,
        spaceAfter=10,
    )
    st_section = ParagraphStyle(
        "CVSection",
        parent=base["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        textColor=navy,
        spaceBefore=11,
        spaceAfter=2,
    )
    st_body = ParagraphStyle(
        "CVBody",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9.6,
        leading=13.4,
        textColor=slate,
        spaceAfter=4,
    )
    st_role = ParagraphStyle(
        "CVRole",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=5,
        spaceAfter=1,
    )
    st_meta = ParagraphStyle(
        "CVMeta",
        parent=base["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.8,
        leading=11.5,
        textColor=muted,
        spaceAfter=3,
    )
    st_bullet = ParagraphStyle(
        "CVBullet",
        parent=base["Normal"],
        fontName="Helvetica",
        fontSize=9.4,
        leading=12.8,
        textColor=slate,
        leftIndent=14,
        firstLineIndent=-8,
        spaceAfter=2.2,
    )

    story: List[Any] = []
    dp = content.get("datos_personales") or {}
    nombre = (dp.get("nombre") or "CURRÍCULUM VITAE").strip()
    story.append(Paragraph(_esc(nombre), st_name))

    titulo = (dp.get("titulo_profesional") or "").strip()
    if titulo:
        story.append(Paragraph(_esc(titulo), st_title))

    contact = _contact_line(dp)
    if contact:
        story.append(Paragraph(_esc(contact), st_contact))

    story.append(HRFlowable(width="100%", thickness=1.2, color=navy, spaceBefore=0, spaceAfter=6))

    def add_section_header(title: str) -> None:
        story.append(Paragraph(_esc(title.upper()), st_section))
        story.append(HRFlowable(width="100%", thickness=0.6, color=accent, spaceBefore=0, spaceAfter=5))

    resumen = (content.get("resumen") or "").strip()
    if resumen:
        add_section_header("Resumen Profesional")
        story.append(Paragraph(_esc(resumen), st_body))

    experiencias = content.get("experiencias") or []
    if experiencias:
        add_section_header("Experiencia Laboral")
        for exp in experiencias:
            puesto = (exp.get("puesto") or "").strip()
            empresa = (exp.get("empresa") or "").strip()
            header = f"{puesto} — {empresa}" if puesto and empresa else (puesto or empresa)
            if header:
                story.append(Paragraph(_esc(header), st_role))
            date_parts = [p for p in [exp.get("fecha_inicio", ""), exp.get("fecha_fin", "")] if p and p.strip()]
            meta_parts = []
            if date_parts:
                meta_parts.append(" – ".join(date_parts))
            if (exp.get("ubicacion") or "").strip():
                meta_parts.append(exp["ubicacion"].strip())
            if meta_parts:
                story.append(Paragraph(_esc("  |  ".join(meta_parts)), st_meta))
            for tarea in exp.get("tareas") or []:
                t_clean = str(tarea).strip()
                if t_clean:
                    story.append(Paragraph(f"•  {_esc(t_clean)}", st_bullet))
            story.append(Spacer(1, 3))

    habilidades = [str(s).strip() for s in (content.get("habilidades") or []) if str(s).strip()]
    if habilidades:
        add_section_header("Habilidades")
        story.append(Paragraph(_esc("  •  ".join(habilidades)), st_body))

    educacion = content.get("educacion") or []
    if educacion:
        add_section_header("Educación")
        for edu in educacion:
            titulo_edu = (edu.get("titulo") or "").strip()
            inst = (edu.get("institucion") or "").strip()
            head = f"{titulo_edu} — {inst}" if titulo_edu and inst else (titulo_edu or inst)
            if head:
                story.append(Paragraph(_esc(head), st_role))
            dates = " – ".join(p.strip() for p in [edu.get("fecha_inicio", ""), edu.get("fecha_fin", "")] if p and p.strip())
            detalle = (edu.get("detalle") or "").strip()
            meta = "  |  ".join(p for p in [dates, detalle] if p)
            if meta:
                story.append(Paragraph(_esc(meta), st_meta))

    certs = [str(c).strip() for c in (content.get("certificaciones") or []) if str(c).strip()]
    if certs:
        add_section_header("Certificaciones y Cursos")
        for cert in certs:
            story.append(Paragraph(f"•  {_esc(cert)}", st_bullet))

    idiomas = content.get("idiomas") or []
    if idiomas:
        add_section_header("Idiomas")
        lang_strs = [
            f"{i.get('idioma', '').strip()} ({i.get('nivel', '').strip()})"
            if (i.get("nivel") or "").strip()
            else i.get("idioma", "").strip()
            for i in idiomas
            if (i.get("idioma") or "").strip()
        ]
        if lang_strs:
            story.append(Paragraph(_esc("  •  ".join(lang_strs)), st_body))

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


def _add_run_font(run, name: str = "Calibri", size_pt: float = 10, bold: bool = False, italic: bool = False, color: RGBColor | None = None) -> None:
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
    Genera un Word (.docx) limpio, editable y 100% compatible con sistemas ATS.
    """
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.55)
        section.bottom_margin = Inches(0.55)
        section.left_margin = Inches(0.65)
        section.right_margin = Inches(0.65)

    navy = RGBColor(0x0B, 0x25, 0x45)
    accent = RGBColor(0x1D, 0x4E, 0xD8)
    slate = RGBColor(0x33, 0x41, 0x55)
    muted = RGBColor(0x47, 0x55, 0x69)
    dark = RGBColor(0x0F, 0x17, 0x2A)

    dp = content.get("datos_personales") or {}
    p_name = doc.add_paragraph()
    p_name.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_name.paragraph_format.space_after = Pt(1)
    r_name = p_name.add_run((dp.get("nombre") or "CURRÍCULUM VITAE").strip())
    _add_run_font(r_name, size_pt=20, bold=True, color=navy)

    if (dp.get("titulo_profesional") or "").strip():
        p_title = doc.add_paragraph()
        p_title.paragraph_format.space_after = Pt(3)
        r_title = p_title.add_run(dp["titulo_profesional"].strip())
        _add_run_font(r_title, size_pt=11, bold=True, color=accent)

    contact = _contact_line(dp)
    p_contact = doc.add_paragraph()
    p_contact.paragraph_format.space_after = Pt(8)
    if contact:
        r_contact = p_contact.add_run(contact)
        _add_run_font(r_contact, size_pt=9, color=muted)
    _set_paragraph_bottom_border(p_contact, color_hex="0B2545", sz="10")

    def add_section(title: str) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(title.upper())
        _add_run_font(r, size_pt=10.5, bold=True, color=navy)
        _set_paragraph_bottom_border(p, color_hex="1D4ED8", sz="6")

    resumen = (content.get("resumen") or "").strip()
    if resumen:
        add_section("Resumen Profesional")
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(resumen)
        _add_run_font(r, size_pt=9.8, color=slate)

    experiencias = content.get("experiencias") or []
    if experiencias:
        add_section("Experiencia Laboral")
        for exp in experiencias:
            puesto = (exp.get("puesto") or "").strip()
            empresa = (exp.get("empresa") or "").strip()
            head = f"{puesto} — {empresa}" if puesto and empresa else (puesto or empresa)
            if head:
                p_role = doc.add_paragraph()
                p_role.paragraph_format.space_before = Pt(5)
                p_role.paragraph_format.space_after = Pt(1)
                r_role = p_role.add_run(head)
                _add_run_font(r_role, size_pt=10.2, bold=True, color=dark)
            date_parts = [p.strip() for p in [exp.get("fecha_inicio", ""), exp.get("fecha_fin", "")] if p and p.strip()]
            meta_parts = []
            if date_parts:
                meta_parts.append(" – ".join(date_parts))
            if (exp.get("ubicacion") or "").strip():
                meta_parts.append(exp["ubicacion"].strip())
            if meta_parts:
                p_meta = doc.add_paragraph()
                p_meta.paragraph_format.space_after = Pt(2)
                r_meta = p_meta.add_run("  |  ".join(meta_parts))
                _add_run_font(r_meta, size_pt=9, italic=True, color=muted)
            for tarea in exp.get("tareas") or []:
                t_clean = str(tarea).strip()
                if t_clean:
                    pb = doc.add_paragraph(style="List Bullet")
                    pb.paragraph_format.space_after = Pt(1.8)
                    pb.paragraph_format.line_spacing = 1.12
                    rb = pb.add_run(t_clean)
                    _add_run_font(rb, size_pt=9.6, color=slate)

    habilidades = [str(s).strip() for s in (content.get("habilidades") or []) if str(s).strip()]
    if habilidades:
        add_section("Habilidades")
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.18
        r = p.add_run("  •  ".join(habilidades))
        _add_run_font(r, size_pt=9.8, color=slate)

    educacion = content.get("educacion") or []
    if educacion:
        add_section("Educación")
        for edu in educacion:
            titulo_edu = (edu.get("titulo") or "").strip()
            inst = (edu.get("institucion") or "").strip()
            head = f"{titulo_edu} — {inst}" if titulo_edu and inst else (titulo_edu or inst)
            if head:
                p_e = doc.add_paragraph()
                p_e.paragraph_format.space_before = Pt(4)
                p_e.paragraph_format.space_after = Pt(1)
                r_e = p_e.add_run(head)
                _add_run_font(r_e, size_pt=10, bold=True, color=dark)
            dates = " – ".join(p.strip() for p in [edu.get("fecha_inicio", ""), edu.get("fecha_fin", "")] if p and p.strip())
            detalle = (edu.get("detalle") or "").strip()
            meta = "  |  ".join(p for p in [dates, detalle] if p)
            if meta:
                p_m = doc.add_paragraph()
                p_m.paragraph_format.space_after = Pt(2)
                r_m = p_m.add_run(meta)
                _add_run_font(r_m, size_pt=9, italic=True, color=muted)

    certs = [str(c).strip() for c in (content.get("certificaciones") or []) if str(c).strip()]
    if certs:
        add_section("Certificaciones y Cursos")
        for cert in certs:
            pb = doc.add_paragraph(style="List Bullet")
            pb.paragraph_format.space_after = Pt(1.8)
            rb = pb.add_run(cert)
            _add_run_font(rb, size_pt=9.6, color=slate)

    idiomas = content.get("idiomas") or []
    if idiomas:
        add_section("Idiomas")
        lang_strs = [
            f"{i.get('idioma', '').strip()} ({i.get('nivel', '').strip()})"
            if (i.get("nivel") or "").strip()
            else i.get("idioma", "").strip()
            for i in idiomas
            if (i.get("idioma") or "").strip()
        ]
        if lang_strs:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            r = p.add_run("  •  ".join(lang_strs))
            _add_run_font(r, size_pt=9.8, color=slate)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
