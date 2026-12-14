"""Markdown and PDF rendering for versioned variation drafts."""

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from xml.sax.saxutils import escape

from app.domain.models import VariationDraft


class VariationExporter:
    def to_markdown(self, draft: VariationDraft) -> str:
        return f"# Variation Request\n\nVersion {draft.version}\n\n{draft.body_markdown}\n"

    def to_pdf(self, draft: VariationDraft) -> bytes:
        buffer = BytesIO()
        document = SimpleDocTemplate(buffer, pagesize=A4)
        styles = getSampleStyleSheet()
        story = [Paragraph("Variation Request", styles["Title"]), Paragraph(f"Version {draft.version}", styles["Heading2"]), Spacer(1, 12)]
        for line in draft.body_markdown.splitlines():
            if not line.strip():
                story.append(Spacer(1, 6))
            elif line.startswith("# "):
                story.append(Paragraph(escape(line[2:]), styles["Heading1"]))
            elif line.startswith("## "):
                story.append(Paragraph(escape(line[3:]), styles["Heading2"]))
            else:
                story.append(Paragraph(escape(line), styles["BodyText"]))
        document.build(story)
        return buffer.getvalue()
