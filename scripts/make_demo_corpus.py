#!/usr/bin/env python3
"""Build the fictional Nour Financial Group demonstration corpus.

The corpus is intentionally realistic: a policy suite with a cover page,
contents, tables, revision history, an Arabic policy, a mixed-language incident
plan, and supporting Markdown, DOCX, and text documents. Every document is
synthetic and contains no real customer, employee, or company data.

Outputs are committed under ``samples/corpus`` so a clone can be seeded without
running this script. Re-run it after editing the content below.

Usage:
    .venv/bin/python scripts/make_demo_corpus.py
    .venv/bin/python scripts/make_demo_corpus.py --output-dir samples/corpus
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "samples" / "corpus"

BRAND = "Nour Financial Group"
BRAND_AR = "مجموعة نور المالية"
DISCLAIMER = "Fictional demonstration document. Nour Financial Group is not a real company."

_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")

_FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "C:/Windows/Fonts/arialuni.ttf",
    "C:/Windows/Fonts/arial.ttf",
)

TEAL = "#0f766e"
INK = "#18231f"
MUTED = "#64748b"
LINE = "#d6d3c8"
PAPER = "#fbfaf6"


# --------------------------------------------------------------------------- #
# Content helpers
# --------------------------------------------------------------------------- #
def p(text: str) -> tuple[str, str]:
    return ("p", text)


def ul(*items: str) -> tuple[str, list[str]]:
    return ("ul", list(items))


def table(headers: list[str], rows: list[list[str]]) -> tuple[str, list[str], list[list[str]]]:
    return ("table", headers, rows)


def callout(text: str) -> tuple[str, str]:
    return ("callout", text)


@dataclass
class Section:
    heading: str
    blocks: list[tuple] = field(default_factory=list)


@dataclass
class PdfSpec:
    filename: str
    title: str
    title_ar: str
    doc_id: str
    version: str
    effective: str
    owner: str
    classification: str
    language: str
    sections: list[Section]
    subject: str


def _direction(text: str, default: str = "ltr") -> str:
    return "rtl" if _ARABIC_RE.search(text) else default


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def _render_blocks(blocks: list[tuple], *, rtl: bool) -> str:
    parts: list[str] = []
    for block in blocks:
        kind = block[0]
        if kind == "p":
            text = block[1]
            direction = "rtl" if _ARABIC_RE.search(text) else ("ltr" if not rtl else "rtl")
            align = "right" if direction == "rtl" else "left"
            parts.append(
                f'<p dir="{direction}" style="text-align:{align}; margin:0 0 9px 0;">'
                f"{_escape(text)}</p>"
            )
        elif kind == "ul":
            items = "".join(
                f'<li style="margin:0 0 5px 0;">{_escape(item)}</li>' for item in block[1]
            )
            direction = "rtl" if rtl else "ltr"
            align = "right" if rtl else "left"
            parts.append(
                f'<ul dir="{direction}" style="margin:4px 0 11px 0; padding-inline-start:20px; '
                f'text-align:{align};">{items}</ul>'
            )
        elif kind == "callout":
            text = block[1]
            direction = "rtl" if _ARABIC_RE.search(text) else ("ltr" if not rtl else "rtl")
            align = "right" if direction == "rtl" else "left"
            parts.append(
                f'<div dir="{direction}" style="background:#eef7f4; border-inline-start:4px solid {TEAL}; '
                f'padding:8px 11px; margin:9px 0 12px 0; text-align:{align};">{_escape(text)}</div>'
            )
        elif kind == "table":
            _, headers, rows = block
            # PyMuPDF lays tables out left-to-right even inside an RTL block.
            # Reverse the cells so the first logical column appears on the right.
            if rtl:
                headers = list(reversed(headers))
                rows = [list(reversed(row)) for row in rows]
            head = "".join(
                f'<th style="background:{TEAL}; color:#ffffff; text-align:{'right' if rtl else 'left'}; '
                f'padding:5px 7px; border:1px solid {LINE}; font-size:8.6pt;">{_escape(cell)}</th>'
                for cell in headers
            )
            body = "".join(
                "<tr>"
                + "".join(
                    f'<td style="text-align:{'right' if rtl else 'left'}; padding:5px 7px; '
                    f'border:1px solid {LINE}; font-size:8.4pt;">{_escape(cell)}</td>'
                    for cell in row
                )
                + "</tr>"
                for row in rows
            )
            parts.append(
                f'<table dir="{"rtl" if rtl else "ltr"}" style="width:100%; border-collapse:collapse; '
                f'margin:6px 0 12px 0;">'
                f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
            )
    return "\n".join(parts)


def _page_furniture(page: pymupdf.Page, spec: PdfSpec, page_number: int, total: int) -> None:
    page.draw_line(
        pymupdf.Point(48, 44), pymupdf.Point(547, 44), color=(0.84, 0.83, 0.78), width=0.6
    )
    page.draw_line(
        pymupdf.Point(48, 802), pymupdf.Point(547, 802), color=(0.84, 0.83, 0.78), width=0.6
    )
    header = f"{BRAND}  ·  {spec.doc_id}  ·  {spec.classification}"
    page.insert_text((48, 36), header, fontsize=7.4, color=(0.39, 0.45, 0.43))
    page.insert_text((547 - 72, 36), f"v{spec.version}", fontsize=7.4, color=(0.39, 0.45, 0.43))
    page.insert_text(
        (48, 815), "Fictional demonstration document · Synthetic data", fontsize=7.0, color=(0.55, 0.58, 0.55)
    )
    page.insert_text(
        (547 - 38, 815), f"{page_number} / {total}", fontsize=7.4, color=(0.39, 0.45, 0.43)
    )


def _cover_html(spec: PdfSpec) -> str:
    rtl = spec.language == "ar"
    align = "right" if rtl else "left"
    direction = "rtl" if rtl else "ltr"
    if rtl:
        meta_rows = [
            ("رقم الوثيقة", spec.doc_id),
            ("الإصدار", spec.version),
            ("تاريخ السريان", spec.effective),
            ("مالك السياسة", spec.owner),
            ("التصنيف", spec.classification),
            ("دورة المراجعة", "سنوياً أو بعد أي تغيير جوهري"),
        ]
        intro = (
            "تحدد هذه الوثيقة الضوابط والمسؤوليات ومتطلبات المراجعة التي تسري على جميع كيانات "
            "المجموعة، وهي موجهة إلى المراجعين ومالكي الضوابط وفرق الضمان."
        )
        eyebrow = "سياسة مؤسسية · داخلي"
        disclaimer = (
            "وثيقة توضيحية خيالية. مجموعة نور المالية ليست شركة حقيقية. "
            "لا تُستخدم هذه الوثيقة كمشورة قانونية أو تنظيمية."
        )
    else:
        meta_rows = [
            ("Document ID", spec.doc_id),
            ("Version", spec.version),
            ("Effective date", spec.effective),
            ("Policy owner", spec.owner),
            ("Classification", spec.classification),
            ("Review cycle", "Annual, or after a material change"),
        ]
        intro = (
            "This document sets out the controls, responsibilities, and review requirements that "
            "apply across the group. It is part of the Nour Financial Group policy suite and is "
            "written for reviewers, control owners, and assurance teams."
        )
        eyebrow = "Corporate policy · Internal"
        disclaimer = DISCLAIMER

    # PyMuPDF does not reorder table cells for RTL. Put the value first so it
    # renders on the left and the label on the right, matching Arabic reading order.
    cells = [(v, k) if rtl else (k, v) for k, v in meta_rows]
    rows = "".join(
        f'<tr><td style="padding:5px 9px; border-bottom:1px solid {LINE}; '
        f'text-align:{"right" if rtl else "left"};">{_escape(first)}</td>'
        f'<td style="padding:5px 9px; color:{MUTED}; border-bottom:1px solid {LINE}; '
        f'text-align:{"right" if rtl else "left"};">{_escape(second)}</td></tr>'
        for first, second in cells
    )
    return f"""
    <div dir="{direction}" style="text-align:{align}; color:{INK};">
      <div style="font-size:9pt; letter-spacing:2.2px; color:{TEAL}; text-transform:uppercase;">
        {BRAND} · {BRAND_AR}
      </div>
      <div style="margin-top:56px; font-size:10pt; color:{MUTED};">{eyebrow}</div>
      <h1 style="font-size:29pt; line-height:1.18; margin:12px 0 8px 0;">{_escape(spec.title)}</h1>
      <div style="font-size:15pt; color:{TEAL}; margin-bottom:26px; text-align:{"right" if rtl else "left"};">
        {_escape(spec.title_ar)}
      </div>
      <div style="width:88px; height:3px; background:{TEAL}; margin:0 0 26px 0;"></div>
      <p dir="{direction}" style="font-size:11pt; line-height:1.65; color:#374151; max-width:430px;">
        {_escape(intro)}
      </p>
      <table dir="{direction}" style="width:100%; border-collapse:collapse; margin-top:28px; font-size:9.2pt;">
        {rows}
      </table>
      <p dir="{direction}" style="margin-top:30px; font-size:8pt; color:{MUTED};">{_escape(disclaimer)}</p>
    </div>
    """


def _toc_html(spec: PdfSpec) -> str:
    rtl = spec.language == "ar"
    align = "right" if rtl else "left"
    direction = "rtl" if rtl else "ltr"
    rows = "".join(
        (
            f'<tr><td style="padding:6px 4px; border-bottom:1px dotted {LINE}; '
            f'text-align:{"left" if rtl else "right"};">{index + 3}</td>'
            f'<td style="padding:6px 4px; border-bottom:1px dotted {LINE};">{_escape(section.heading)}</td></tr>'
            if rtl
            else f'<tr><td style="padding:6px 4px; border-bottom:1px dotted {LINE};">{_escape(section.heading)}</td>'
            f'<td style="padding:6px 4px; border-bottom:1px dotted {LINE}; text-align:right;">{index + 3}</td></tr>'
        )
        for index, section in enumerate(spec.sections)
    )
    return f"""
    <div dir="{direction}" style="text-align:{align}; color:{INK};">
      <div style="font-size:9pt; letter-spacing:2px; color:{TEAL}; text-transform:uppercase;">
        {"المحتويات" if rtl else "Contents"}
      </div>
      <h2 style="font-size:20pt; margin:8px 0 18px 0;">{"المحتويات" if rtl else "Contents"}</h2>
      <table style="width:100%; border-collapse:collapse; font-size:10pt;">{rows}</table>
      <div style="margin-top:26px; padding:10px 12px; background:{PAPER}; border:1px solid {LINE};">
        <div style="font-size:8.5pt; color:{MUTED}; line-height:1.6;">
          {"هذه مجموعة سياسات خيالية أُنشئت لعرض المنتج. الأسماء والأنظمة والنطاقات والأرقام غير حقيقية. لا تُستخدم كمشورة قانونية." if rtl else "This is a synthetic policy suite created for a product demonstration. Names, systems, domains, and figures are fictional. Do not use it as legal or regulatory advice."}
        </div>
      </div>
    </div>
    """


def _section_html(spec: PdfSpec, section: Section) -> str:
    rtl = spec.language == "ar"
    align = "right" if rtl else "left"
    direction = "rtl" if rtl else "ltr"
    return f"""
    <div dir="{direction}" style="text-align:{align}; color:{INK};">
      <div style="font-size:8pt; color:{MUTED}; letter-spacing:1.2px; text-transform:uppercase;">
        {_escape(spec.title)}
      </div>
      <h2 style="font-size:16.5pt; line-height:1.25; margin:7px 0 14px 0;">{_escape(section.heading)}</h2>
      {_render_blocks(section.blocks, rtl=rtl)}
    </div>
    """


def _font() -> tuple[Path, str]:
    for candidate in _FONT_CANDIDATES:
        path = Path(candidate)
        if path.exists():
            return path.parent, path.name
    raise SystemExit(
        "No Unicode Arabic-capable font found. Install Noto Naskh Arabic / Noto Sans Arabic, "
        "or add a font path to _FONT_CANDIDATES."
    )


def build_pdf(spec: PdfSpec, output: Path) -> None:
    font_dir, font_name = _font()
    archive = pymupdf.Archive(str(font_dir))
    css = (
        f'@font-face {{font-family: sanad; src: url("{font_name}");}} '
        "body, p, h1, h2, li, td, th, div {font-family: sanad;}"
    )
    total = len(spec.sections) + 2
    document = pymupdf.open()

    cover = document.new_page(width=595, height=842)
    cover.insert_htmlbox(
        pymupdf.Rect(54, 76, 541, 760), _cover_html(spec), css=css, archive=archive, scale_low=0.8
    )

    toc = document.new_page(width=595, height=842)
    _page_furniture(toc, spec, 2, total)
    toc.insert_htmlbox(
        pymupdf.Rect(52, 62, 543, 792), _toc_html(spec), css=css, archive=archive, scale_low=0.8
    )

    for index, section in enumerate(spec.sections):
        page_number = index + 3
        page = document.new_page(width=595, height=842)
        _page_furniture(page, spec, page_number, total)
        result = page.insert_htmlbox(
            pymupdf.Rect(52, 58, 543, 792),
            _section_html(spec, section),
            css=css,
            archive=archive,
            scale_low=0.72,
        )
        if result[0] < 0:
            print(f"  warning: {spec.filename} page {page_number} overflowed", file=sys.stderr)

    document.set_metadata(
        {
            "title": spec.title,
            "author": BRAND,
            "subject": spec.subject,
            "keywords": "privacy, data protection, compliance, bilingual, synthetic sample",
            "creator": "Sanad demo corpus generator",
        }
    )
    document.subset_fonts()
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output), garbage=4, deflate=True, clean=True)
    document.close()


# --------------------------------------------------------------------------- #
# 1. English data protection policy
# --------------------------------------------------------------------------- #
POLICY_EN = PdfSpec(
    filename="nour_data_protection_policy_en.pdf",
    title="Data Protection Policy",
    title_ar="سياسة حماية البيانات",
    doc_id="NFG-PRV-001",
    version="3.2",
    effective="1 March 2026",
    owner="Chief Privacy Officer",
    classification="Internal",
    language="en",
    subject="Group-wide personal data protection controls, retention, and breach response",
    sections=[
        Section(
            "1. Purpose and Scope",
            [
                p(
                    "Nour Financial Group (NFG) processes personal data to provide banking, "
                    "payments, and wealth services. This policy defines the minimum controls that "
                    "protect that data and the responsibilities of the people who handle it."
                ),
                p(
                    "The policy applies to every NFG entity, employee, contractor, and vendor that "
                    "processes personal data on the group's behalf. It covers paper records, "
                    "production systems, test environments, backups, mobile devices, and cloud "
                    "services, regardless of where the data is stored."
                ),
                ul(
                    "It applies to customer, prospective customer, employee, and vendor contact data.",
                    "It does not apply to fully anonymised data that cannot be re-identified.",
                    "Local law or a stricter contractual obligation takes precedence where it conflicts with this policy.",
                ),
                callout(
                    "Policy owner: the Chief Privacy Officer (CPO). Day-to-day interpretation and "
                    "data subject requests are handled by the Data Protection Office."
                ),
            ],
        ),
        Section(
            "2. Definitions",
            [
                table(
                    ["Term", "Meaning in this policy"],
                    [
                        ["Personal data", "Any information relating to an identified or identifiable individual."],
                        ["Sensitive personal data", "Health, biometric, financial account, national ID, and precise location data."],
                        ["Processing", "Any operation performed on personal data, including collection, storage, use, disclosure, and deletion."],
                        ["Data subject", "The individual to whom personal data relates."],
                        ["Controller", "The NFG entity that decides why and how personal data is processed."],
                        ["Processor", "A vendor or service provider that processes personal data on NFG's instructions."],
                        ["Personal data breach", "A confirmed or suspected loss, theft, alteration, or unauthorised disclosure of personal data."],
                        ["Supervisory authority", "The competent privacy regulator in the relevant jurisdiction."],
                    ],
                ),
                p(
                    "Where a term is defined by applicable law, the legal definition prevails. The "
                    "Data Protection Office maintains the authoritative glossary."
                ),
            ],
        ),
        Section(
            "3. Roles and Responsibilities",
            [
                table(
                    ["Role", "Accountability"],
                    [
                        ["Board Risk Committee", "Approves the privacy risk appetite and receives quarterly reporting."],
                        ["Chief Privacy Officer", "Owns this policy, approves high-risk processing, and signs off on transfers."],
                        ["Data Protection Officer", "Advises on compliance, handles data subject requests, and maintains the breach register."],
                        ["Chief Information Security Officer", "Owns technical security controls, incident response, and access reviews."],
                        ["Data Owners", "Classify data, approve access, and confirm retention and disposal."],
                        ["All staff", "Complete training, report incidents within one hour, and handle data only for approved purposes."],
                        ["Third-Party Risk", "Assesses vendors, maintains the processor register, and tracks remediation."],
                    ],
                ),
                p(
                    "The Data Protection Officer can be contacted at privacy@nour.example. The "
                    "mailbox is monitored during business hours, and the security hotline is "
                    "available 24 hours a day for suspected incidents."
                ),
            ],
        ),
        Section(
            "4. Lawful Basis and Consent",
            [
                p(
                    "Every processing activity must have a documented lawful basis: consent, "
                    "performance of a contract, a legal obligation, vital interests, a public task, "
                    "or legitimate interests. A legitimate interests assessment is required before "
                    "relying on that basis."
                ),
                ul(
                    "Consent must be freely given, specific, informed, and unambiguous.",
                    "Pre-ticked boxes, bundled consent, and silence are not valid consent.",
                    "Consent records must identify the version of the notice shown and the time of collection.",
                    "Withdrawal must be as easy as giving consent and must stop future processing within five business days.",
                ),
                p(
                    "Sensitive personal data may be processed only with explicit consent, a legal "
                    "obligation, or another condition approved in writing by the CPO."
                ),
            ],
        ),
        Section(
            "5. Privacy by Design and Default",
            [
                p(
                    "Privacy requirements must be considered before a new product, process, vendor, "
                    "or data flow is approved. Teams must complete a data protection impact "
                    "assessment (DPIA) for high-risk processing."
                ),
                ul(
                    "A DPIA is mandatory for large-scale sensitive data, systematic monitoring, profiling with legal effects, and cross-border transfers.",
                    "The CPO must approve the DPIA before production launch, and approval must be recorded in the privacy register.",
                    "Only the minimum personal data needed for the stated purpose may be collected.",
                    "Production data must not be copied into test or analytics environments without masking.",
                    "Retention periods must be configured in the system that holds the data, not left to manual cleanup.",
                ),
            ],
        ),
        Section(
            "6. Data Subject Rights",
            [
                p(
                    "NFG must respond to a verified data subject request within 30 calendar days. "
                    "The period may be extended by a further 30 days for complex requests, provided "
                    "the individual is told before the first deadline expires."
                ),
                table(
                    ["Right", "Commitment"],
                    [
                        ["Access", "Provide a copy of the data and the purposes, recipients, and retention period within 30 days."],
                        ["Rectification", "Correct inaccurate data within 30 days and notify recipients where required."],
                        ["Erasure", "Delete data within 30 days unless a legal retention obligation applies."],
                        ["Portability", "Provide a structured, commonly used machine-readable export within 30 days."],
                        ["Objection", "Stop processing for direct marketing immediately and assess other objections within 30 days."],
                    ],
                ),
                p(
                    "Identity must be verified before data is disclosed. The first request is free of "
                    "charge; manifestly unfounded or excessive requests may be refused with a written reason."
                ),
            ],
        ),
        Section(
            "7. Security Controls",
            [
                p(
                    "Personal data must be protected with controls proportionate to its sensitivity. "
                    "The following minimum standards apply to all production systems and supporting "
                    "infrastructure."
                ),
                table(
                    ["Control", "Requirement"],
                    [
                        ["Encryption at rest", "AES-256 or an approved equivalent for databases, object storage, backups, and portable media."],
                        ["Encryption in transit", "TLS 1.3 for external connections; TLS 1.2 is permitted only with an approved exception."],
                        ["Multi-factor authentication", "Mandatory for all administrative, remote, and privileged accounts."],
                        ["Access reviews", "Quarterly recertification of privileged access and annual review of all other access."],
                        ["Password standard", "At least 14 characters for workforce accounts; breached-password screening is required."],
                        ["Penetration testing", "Independent external penetration test at least annually and after major architecture changes."],
                        ["Vulnerability remediation", "Critical findings within 15 days; high findings within 30 days; medium findings within 90 days."],
                        ["Logging", "Security and access logs retained for 12 months and protected from modification."],
                        ["Key management", "Encryption keys rotated at least annually and stored in an approved key management service."],
                    ],
                ),
            ],
        ),
        Section(
            "8. Breach Notification",
            [
                p(
                    "A suspected or confirmed personal data breach must be reported to the Data "
                    "Protection Officer and the Chief Information Security Officer within one hour "
                    "of discovery. The incident response team must preserve evidence and begin a "
                    "containment assessment immediately."
                ),
                p(
                    "Where a breach is notifiable, NFG must notify the competent supervisory "
                    "authority within 72 hours of becoming aware of it. If the notification is "
                    "incomplete, it must be submitted within 72 hours and updated without undue "
                    "delay. A reasoned explanation is required when the 72-hour deadline is missed."
                ),
                ul(
                    "Affected individuals must be informed without undue delay when the breach is likely to result in a high risk to their rights.",
                    "The notification must describe the nature of the breach, the likely consequences, the measures taken, and the contact point.",
                    "A processor must notify NFG within 24 hours of becoming aware of a breach affecting NFG data.",
                    "Every breach, including non-notifiable events, must be recorded in the breach register.",
                ),
            ],
        ),
        Section(
            "9. Retention and Disposal",
            [
                p(
                    "Personal data must be kept only for the period needed for the stated purpose, "
                    "a legal obligation, or the defence of a legal claim. The records retention "
                    "schedule sets the detailed periods; the table below summarises the most common "
                    "categories."
                ),
                table(
                    ["Record type", "Retention period", "Retention trigger"],
                    [
                        ["Customer KYC and identity records", "5 years", "End of the customer relationship"],
                        ["Transaction and payment records", "10 years", "Transaction date"],
                        ["CCTV footage", "30 days", "Recording date"],
                        ["Job applicant records", "24 months", "Application decision"],
                        ["Employee records", "7 years", "End of employment"],
                        ["Access and security logs", "12 months", "Log date"],
                        ["Marketing consent records", "24 months", "Consent withdrawal"],
                        ["Backup copies", "35 days", "Backup creation"],
                        ["Incident records", "7 years", "Incident closure"],
                    ],
                ),
                p(
                    "At the end of the retention period, data must be destroyed securely using "
                    "NIST SP 800-88 methods or an approved managed service. A disposal certificate "
                    "must be retained for audit. Legal holds suspend deletion until the hold is released."
                ),
            ],
        ),
        Section(
            "10. Cross-Border Transfers",
            [
                p(
                    "Personal data may be transferred outside the Kingdom only when the transfer is "
                    "necessary for an approved purpose and an appropriate safeguard is in place. "
                    "Transfers to a country without an adequacy decision require standard "
                    "contractual clauses and a transfer impact assessment."
                ),
                ul(
                    "A transfer impact assessment must consider the sensitivity of the data, the destination's legal regime, and the recipient's security controls.",
                    "The CPO must approve the transfer in writing before the first transfer.",
                    "The transfer must be recorded in the cross-border transfer register, including the destination and safeguard.",
                    "Processors must flow the same obligations to their subprocessors and notify NFG before changing a subprocessor.",
                    "A transfer must be suspended if the safeguard is no longer effective or a regulator orders suspension.",
                ),
                callout(
                    "Emergency transfers still require CPO approval. If prior approval is impossible, "
                    "the CPO must be notified within 24 hours and the assessment completed within five business days."
                ),
            ],
        ),
        Section(
            "11. Vendor and Processor Management",
            [
                p(
                    "No vendor may receive personal data before a data processing agreement (DPA) "
                    "is signed. Vendors are tiered by data sensitivity, access level, and business "
                    "criticality; high-risk vendors require enhanced due diligence."
                ),
                ul(
                    "A security assessment is required before onboarding and after a material change in scope.",
                    "High-risk vendors must be audited annually, and the audit report must be reviewed by Third-Party Risk.",
                    "Subprocessors require prior written approval and must be listed in the DPA.",
                    "Vendors must notify NFG of a personal data breach within 24 hours.",
                    "On termination, the vendor must return or delete NFG data within 30 days and provide written certification.",
                ),
                p(
                    "Vendors that fail a critical control must remediate within the agreed period or "
                    "be suspended. The CPO and CISO jointly approve exceptions."
                ),
            ],
        ),
        Section(
            "12. Training and Awareness",
            [
                p(
                    "All employees and contractors must complete privacy and data handling training "
                    "within 30 days of joining and annually thereafter. Completion is tracked by "
                    "Human Resources and reported to the Board Risk Committee."
                ),
                ul(
                    "The annual completion target is 90% for the workforce and 100% for staff with privileged access.",
                    "Incident responders complete a role-specific exercise twice a year.",
                    "Phishing simulations are run quarterly, with additional coaching for repeat clickers.",
                    "Training records are retained for the duration of employment plus seven years.",
                ),
            ],
        ),
        Section(
            "13. Monitoring, Audit, and Exceptions",
            [
                p(
                    "The Data Protection Office performs an annual privacy audit and reports "
                    "quarterly on control effectiveness, incidents, requests, and remediation. "
                    "Internal Audit may perform independent reviews."
                ),
                ul(
                    "Control owners must provide evidence of operation when requested.",
                    "Exceptions must be documented, time-bound, and approved by the CPO and CISO.",
                    "Exceptions are reviewed every six months and expire automatically unless renewed.",
                    "No exception may be granted for the encryption of production data at rest.",
                ),
                p(
                    "Material findings are escalated to the Board Risk Committee. Repeated or "
                    "unremediated findings may lead to disciplinary action or contract termination."
                ),
            ],
        ),
        Section(
            "14. Incident Response Integration",
            [
                p(
                    "This policy operates with the Incident Response Plan (NFG-SEC-014). A privacy "
                    "incident is escalated to the Data Protection Officer as soon as personal data "
                    "is suspected to be involved."
                ),
                ul(
                    "The incident response team maintains the decision log, evidence register, and notification timeline.",
                    "A post-incident review must be completed within 10 business days of closure.",
                    "Tabletop exercises are held twice a year and include a privacy notification scenario.",
                    "Lessons learned must be converted into tracked actions with an owner and due date.",
                ),
                p(
                    "The CPO may instruct the incident commander to pause containment actions that "
                    "would destroy evidence needed for a regulatory notification."
                ),
            ],
        ),
        Section(
            "15. Policy Governance and Revision History",
            [
                p(
                    "The CPO reviews this policy at least annually and after a material change in "
                    "law, technology, or business operations. Changes are communicated to all staff "
                    "and reflected in the privacy training."
                ),
                table(
                    ["Version", "Date", "Change"],
                    [
                        ["3.0", "12 January 2025", "Introduced vendor tiering and 24-hour breach notification."],
                        ["3.1", "18 August 2025", "Added backup retention and disposal certification."],
                        ["3.2", "1 March 2026", "Clarified transfer impact assessments and quarterly privileged access reviews."],
                    ],
                ),
                p(
                    "Questions about this policy should be sent to privacy@nour.example. The "
                    "controlled copy is maintained by the Data Protection Office."
                ),
            ],
        ),
    ],
)


# --------------------------------------------------------------------------- #
# 2. Arabic data protection policy
# --------------------------------------------------------------------------- #
POLICY_AR = PdfSpec(
    filename="nour_siyasat_himayat_aldata_ar.pdf",
    title="سياسة حماية البيانات",
    title_ar="Data Protection Policy",
    doc_id="NFG-PRV-001-AR",
    version="3.2",
    effective="مارس 2026",
    owner="مسؤول حماية البيانات",
    classification="داخلي",
    language="ar",
    subject="ضوابط حماية البيانات الشخصية والاحتفاظ بها والإبلاغ عن الاختراق",
    sections=[
        Section(
            "المادة الأولى — الغرض والنطاق",
            [
                p(
                    "تهدف هذه السياسة إلى تحديد الحد الأدنى من الضوابط اللازمة لحماية البيانات "
                    "الشخصية التي تعالجها مجموعة نور المالية، وتوضيح مسؤوليات الموظفين والموردين "
                    "الذين يتعاملون مع هذه البيانات."
                ),
                p(
                    "تسري السياسة على جميع كيانات المجموعة والموظفين والمتعاقدين والموردين، وعلى "
                    "البيانات الورقية والإلكترونية والنسخ الاحتياطية والخدمات السحابية أينما كانت "
                    "مخزنة."
                ),
                ul(
                    "تشمل البيانات الشخصية بيانات العملاء والمتقدمين للوظائف والموظفين وجهات الاتصال.",
                    "لا تسري السياسة على البيانات المجهولة بالكامل التي لا يمكن إعادة تعريفها.",
                    "تسري الأنظمة المحلية الأكثر صرامة عند التعارض مع هذه السياسة.",
                ),
                callout(
                    "مالك السياسة هو مسؤول حماية البيانات. يتولى مكتب حماية البيانات تفسير "
                    "السياسة ومعالجة طلبات أصحاب البيانات."
                ),
            ],
        ),
        Section(
            "المادة الثانية — التعريفات",
            [
                table(
                    ["المصطلح", "المعنى في هذه السياسة"],
                    [
                        ["البيانات الشخصية", "أي معلومات تتعلق بشخص طبيعي محدد أو قابل للتحديد."],
                        ["البيانات الحساسة", "بيانات الصحة والسمات الحيوية والحسابات المالية والهوية الوطنية والموقع الدقيق."],
                        ["المعالجة", "أي عملية على البيانات الشخصية مثل الجمع والتخزين والاستخدام والإفصاح والحذف."],
                        ["صاحب البيانات", "الشخص الطبيعي الذي تتعلق به البيانات الشخصية."],
                        ["المراقب", "كيان المجموعة الذي يحدد أغراض المعالجة ووسائلها."],
                        ["المعالج", "المورد الذي يعالج البيانات الشخصية بناءً على تعليمات المجموعة."],
                        ["اختراق البيانات", "فقد أو سرقة أو تغيير أو إفصاح غير مصرح به عن بيانات شخصية."],
                    ],
                ),
                p(
                    "تسري التعريفات الواردة في الأنظمة المعمول بها عند وجود اختلاف، ويحتفظ مكتب "
                    "حماية البيانات بالقاموس المعتمد للمصطلحات."
                ),
            ],
        ),
        Section(
            "المادة الثالثة — الأدوار والمسؤوليات",
            [
                table(
                    ["الدور", "المسؤولية"],
                    [
                        ["لجنة المخاطر في مجلس الإدارة", "اعتماد تحمل المخاطر واستلام تقارير ربع سنوية."],
                        ["مسؤول حماية البيانات", "ملكية السياسة والموافقة على المعالجة عالية المخاطر والنقل."],
                        ["مكتب حماية البيانات", "تقديم المشورة ومعالجة الطلبات وحفظ سجل الاختراقات."],
                        ["مسؤول أمن المعلومات", "ملكية الضوابط التقنية والاستجابة للحوادث ومراجعات الوصول."],
                        ["مالكو البيانات", "تصنيف البيانات والموافقة على الوصول وتأكيد الاحتفاظ والإتلاف."],
                        ["جميع الموظفين", "إكمال التدريب والإبلاغ عن الحوادث خلال ساعة واحدة."],
                    ],
                ),
                p(
                    "يمكن التواصل مع مكتب حماية البيانات عبر privacy@nour.example، ويتوفر خط "
                    "الأمن على مدار الساعة للإبلاغ عن الحوادث المشتبه بها."
                ),
            ],
        ),
        Section(
            "المادة الرابعة — الأساس القانوني والموافقة",
            [
                p(
                    "يجب أن يكون لكل عملية معالجة أساس قانوني موثق، مثل الموافقة أو تنفيذ عقد أو "
                    "التزام قانوني أو مصلحة مشروعة. ويجب إجراء تقييم للمصلحة المشروعة قبل الاعتماد "
                    "عليها."
                ),
                ul(
                    "يجب أن تكون الموافقة حرة ومحددة ومستنيرة وغير قابلة للتأويل.",
                    "لا تعتبر الخانات المحددة مسبقاً أو الموافقة المجمعة أو الصمت موافقة صحيحة.",
                    "يجب حفظ سجل يوضح نسخة الإشعار وتاريخ جمع الموافقة.",
                    "يجب أن يكون سحب الموافقة سهلاً مثل منحها، وأن يوقف المعالجة المستقبلية خلال خمسة أيام عمل.",
                ),
                p(
                    "لا تجوز معالجة البيانات الحساسة إلا بموافقة صريحة أو التزام قانوني أو شرط "
                    "يوافق عليه مسؤول حماية البيانات كتابياً."
                ),
            ],
        ),
        Section(
            "المادة الخامسة — الخصوصية حسب التصميم",
            [
                p(
                    "يجب مراعاة متطلبات الخصوصية قبل اعتماد أي منتج أو عملية أو مورد أو تدفق "
                    "بيانات جديد. ويجب إجراء تقييم أثر حماية البيانات للمعالجة عالية المخاطر."
                ),
                ul(
                    "التقييم إلزامي للبيانات الحساسة واسعة النطاق والمراقبة المنهجية والنقل عبر الحدود.",
                    "يجب أن يوافق مسؤول حماية البيانات على التقييم قبل الإطلاق الإنتاجي.",
                    "لا يجوز جمع سوى الحد الأدنى من البيانات اللازمة للغرض المحدد.",
                    "لا يجوز نسخ بيانات الإنتاج إلى بيئات الاختبار دون إخفاء الهوية.",
                    "يجب ضبط مدد الاحتفاظ في النظام نفسه وعدم تركها للحذف اليدوي.",
                ),
            ],
        ),
        Section(
            "المادة السادسة — حقوق أصحاب البيانات",
            [
                p(
                    "يجب الرد على طلب صاحب البيانات بعد التحقق من هويته خلال ثلاثين يوماً تقويمياً. "
                    "يجوز تمديد المدة ثلاثين يوماً إضافية للطلبات المعقدة بشرط إبلاغ صاحب البيانات قبل "
                    "انتهاء المهلة الأولى."
                ),
                table(
                    ["الحق", "الالتزام"],
                    [
                        ["الوصول", "تقديم نسخة من البيانات والأغراض والجهات المستلمة ومدة الاحتفاظ خلال ثلاثين يوماً."],
                        ["التصحيح", "تصحيح البيانات غير الدقيقة خلال ثلاثين يوماً وإبلاغ الجهات المستلمة عند الحاجة."],
                        ["الحذف", "حذف البيانات خلال ثلاثين يوماً ما لم يوجد التزام قانوني بالاحتفاظ."],
                        ["قابلية النقل", "تقديم تصدير مقروء آلياً خلال ثلاثين يوماً."],
                        ["الاعتراض", "إيقاف المعالجة للتسويق المباشر فوراً وتقييم الاعتراضات الأخرى خلال ثلاثين يوماً."],
                    ],
                ),
                p(
                    "يكون الطلب الأول مجانياً. ويجوز رفض الطلبات الواضحة الكيدية أو المفرطة "
                    "بأسباب مكتوبة."
                ),
            ],
        ),
        Section(
            "المادة السابعة — ضوابط الأمن",
            [
                p(
                    "يجب حماية البيانات الشخصية بضوابط تتناسب مع حساسيتها. وتسري الحدود الدنيا "
                    "التالية على جميع الأنظمة الإنتاجية والبنية الداعمة."
                ),
                table(
                    ["الضابط", "المتطلب"],
                    [
                        ["التشفير عند التخزين", "استخدام AES-256 أو ما يعادله لقواعد البيانات والتخزين والنسخ الاحتياطي والوسائط."],
                        ["التشفير أثناء النقل", "استخدام TLS 1.3 للاتصالات الخارجية، ولا يسمح بـ TLS 1.2 إلا بموافقة استثناء."],
                        ["المصادقة متعددة العوامل", "إلزامية لجميع الحسابات الإدارية والبعيدة والمميزة."],
                        ["مراجعة الوصول", "إعادة اعتماد الوصول المميز كل ثلاثة أشهر ومراجعة بقية الوصول سنوياً."],
                        ["كلمة المرور", "أربعة عشر حرفاً على الأقل لحسابات الموظفين مع فحص كلمات المرور المسربة."],
                        ["اختبار الاختراق", "اختبار خارجي مستقل سنوياً على الأقل وبعد أي تغيير معماري كبير."],
                        ["معالجة الثغرات", "الثغرات الحرجة خلال خمسة عشر يوماً والعاملة خلال ثلاثين يوماً والمتوسطة خلال تسعين يوماً."],
                        ["السجلات", "الاحتفاظ بسجلات الأمن والوصول اثني عشر شهراً وحمايتها من التعديل."],
                    ],
                ),
            ],
        ),
        Section(
            "المادة الثامنة — الإبلاغ عن الاختراق",
            [
                p(
                    "يجب إبلاغ مكتب حماية البيانات ومسؤول أمن المعلومات خلال ساعة واحدة من اكتشاف "
                    "أي اختراق مشتبه به أو مؤكد، مع الحفاظ على الأدلة وبدء تقييم الاحتواء فوراً."
                ),
                p(
                    "عندما يكون الاختراق قابلاً للإبلاغ، يجب إبلاغ الجهة الرقابية المختصة خلال "
                    "اثنتين وسبعين ساعة من العلم به. وإذا كان الإشعار غير مكتمل، فيجب تقديمه خلال "
                    "اثنتين وسبعين ساعة واستكماله دون تأخير غير مبرر."
                ),
                ul(
                    "يجب إبلاغ الأفراد المتأثرين دون تأخير غير مبرر عند وجود خطر مرتفع على حقوقهم.",
                    "يجب أن يوضح الإشعار طبيعة الاختراق وآثاره المحتملة والتدابير المتخذة وجهة الاتصال.",
                    "يجب على المعالج إبلاغ المجموعة خلال أربع وعشرين ساعة من علمه بأي اختراق يمس بياناتها.",
                    "يجب تسجيل كل اختراق، بما في ذلك الحوادث غير القابلة للإبلاغ، في سجل الاختراقات.",
                ),
            ],
        ),
        Section(
            "المادة التاسعة — الاحتفاظ والإتلاف",
            [
                p(
                    "لا يجوز الاحتفاظ بالبيانات الشخصية بعد انتهاء الغرض أو الالتزام القانوني أو "
                    "الحاجة للدفاع عن مطالبة قانونية. ويحدد جدول الاحتفاظ المدد التفصيلية، وتوضح "
                    "الجدول التالي الفئات الأكثر شيوعاً."
                ),
                table(
                    ["نوع السجل", "مدة الاحتفاظ", "بداية المدة"],
                    [
                        ["سجلات اعرف عميلك", "خمس سنوات", "انتهاء علاقة العميل"],
                        ["سجلات المعاملات والمدفوعات", "عشر سنوات", "تاريخ المعاملة"],
                        ["تسجيلات كاميرات المراقبة", "ثلاثين يوماً", "تاريخ التسجيل"],
                        ["سجلات المتقدمين للوظائف", "أربعة وعشرين شهراً", "قرار التوظيف"],
                        ["سجلات الموظفين", "سبع سنوات", "انتهاء الخدمة"],
                        ["سجلات الوصول والأمن", "اثني عشر شهراً", "تاريخ السجل"],
                        ["سجلات الموافقة التسويقية", "أربعة وعشرين شهراً", "سحب الموافقة"],
                        ["النسخ الاحتياطية", "خمسة وثلاثين يوماً", "تاريخ النسخ"],
                        ["سجلات الحوادث", "سبع سنوات", "إغلاق الحادث"],
                    ],
                ),
                p(
                    "عند انتهاء المدة يجب إتلاف البيانات بطريقة آمنة وفق NIST SP 800-88 أو خدمة "
                    "معتمدة، مع الاحتفاظ بشهادة الإتلاف للتدقيق. وتوقف أوامر الحجز القانوني "
                    "الإتلاف حتى رفع الحجز."
                ),
            ],
        ),
        Section(
            "المادة العاشرة — نقل البيانات خارج المملكة",
            [
                p(
                    "لا يجوز نقل البيانات الشخصية خارج المملكة إلا لغرض معتمد وبوجود ضمانة مناسبة. "
                    "ويتطلب النقل إلى دولة لا تتمتع بقرار كفاية بنوداً تعاقدية قياسية وتقييماً لأثر "
                    "النقل."
                ),
                ul(
                    "يجب أن يراعي تقييم أثر النقل حساسية البيانات والنظام القانوني في الدولة المستقبلة وضوابط المورد.",
                    "يجب الحصول على موافقة خطية مسبقة من مسؤول حماية البيانات قبل أول نقل.",
                    "يجب تسجيل النقل في سجل النقل عبر الحدود مع الدولة والضمانة المستخدمة.",
                    "يجب أن يفرض المورد الالتزامات نفسها على المعالجين الفرعيين ويبلغ المجموعة قبل أي تغيير.",
                    "يجب تعليق النقل إذا أصبحت الضمانة غير فعالة أو أمرت الجهة الرقابية بذلك.",
                ),
                callout(
                    "تتطلب حالات النقل الطارئة موافقة مسؤول حماية البيانات أيضاً. وإذا تعذر الحصول "
                    "عليها مسبقاً فيجب إبلاغه خلال أربع وعشرين ساعة واستكمال التقييم خلال خمسة أيام عمل."
                ),
            ],
        ),
        Section(
            "المادة الحادية عشرة — إدارة الموردين والتدريب",
            [
                p(
                    "لا يجوز أن يستلم أي مورد بيانات شخصية قبل توقيع اتفاقية معالجة البيانات. "
                    "ويتم تصنيف الموردين حسب حساسية البيانات ومستوى الوصول والأهمية التشغيلية، "
                    "وتخضع الموردون عالية المخاطر لتدقيق معزز."
                ),
                ul(
                    "يجب إجراء تقييم أمني قبل التعاقد وبعد أي تغيير جوهري في النطاق.",
                    "يجب تدقيق الموردين عالية المخاطر سنوياً ومراجعة تقرير التدقيق من قبل إدارة مخاطر الأطراف الثالثة.",
                    "تتطلب المعالجون الفرعيون موافقة كتابية مسبقة وإدراجهم في الاتفاقية.",
                    "يجب أن يبلغ المورد المجموعة عن أي اختراق خلال أربع وعشرين ساعة.",
                    "عند انتهاء العقد يجب إعادة البيانات أو حذفها خلال ثلاثين يوماً وتقديم شهادة مكتوبة.",
                ),
                p(
                    "يكمل جميع الموظفين والمتعاقدين تدريب الخصوصية خلال ثلاثين يوماً من الالتحاق "
                    "وسنوياً بعد ذلك. وتستهدف المجموعة نسبة إكمال تسعين بالمائة على الأقل، ومائة "
                    "بالمائة لمن لديهم وصول مميز."
                ),
            ],
        ),
    ],
)


# --------------------------------------------------------------------------- #
# 3. Mixed-language incident response plan
# --------------------------------------------------------------------------- #
INCIDENT = PdfSpec(
    filename="nour_incident_response_plan_mixed.pdf",
    title="Incident Response Plan",
    title_ar="خطة الاستجابة للحوادث",
    doc_id="NFG-SEC-014",
    version="2.1",
    effective="15 April 2026",
    owner="Chief Information Security Officer",
    classification="Confidential",
    language="mixed",
    subject="Security and privacy incident response, severity, notification, and testing",
    sections=[
        Section(
            "1. Purpose and Scope",
            [
                p(
                    "This plan defines how Nour Financial Group detects, contains, investigates, and "
                    "recovers from security and privacy incidents. It covers incidents affecting "
                    "production services, customer data, employee data, and third-party connections."
                ),
                p(
                    "تحدد هذه الخطة كيفية اكتشاف الحوادث الأمنية وحصرها والتحقيق فيها والتعافي منها، "
                    "وتشمل الحوادث التي تؤثر على الخدمات الإنتاجية وبيانات العملاء والموظفين "
                    "واتصالات الأطراف الثالثة."
                ),
                callout(
                    "One incident commander is appointed for every SEV-1 and SEV-2 incident. The "
                    "commander owns the decision log; the Data Protection Officer owns the privacy "
                    "assessment and notification decision."
                ),
            ],
        ),
        Section(
            "2. Severity Classification",
            [
                p(
                    "Severity is assigned during triage and may be raised as facts emerge. When in "
                    "doubt, the higher severity applies until the incident is assessed."
                ),
                table(
                    ["Severity", "Examples", "Acknowledge", "Escalate"],
                    [
                        ["SEV-1 Critical", "Confirmed breach of more than 10,000 records; ransomware in production; core payments unavailable.", "15 minutes", "CISO and DPO immediately; executive bridge within 1 hour."],
                        ["SEV-2 High", "Suspected personal data breach; privileged account compromise; single production system unavailable.", "30 minutes", "CISO within 1 hour; DPO same day."],
                        ["SEV-3 Medium", "Malware on one endpoint; phishing campaign with limited clicks; lost encrypted laptop.", "2 hours", "Security manager and asset owner."],
                        ["SEV-4 Low", "Policy violation without data exposure; failed phishing attempt; minor control gap.", "1 business day", "Team lead and ticketing queue."],
                    ],
                ),
                p(
                    "تصنف الحوادث إلى أربعة مستويات. ويجب رفع التصنيف عند ظهور معلومات جديدة، "
                    "وفي حال الشك يطبق المستوى الأعلى حتى استكمال التقييم."
                ),
            ],
        ),
        Section(
            "3. Roles and Responsibilities",
            [
                table(
                    ["Role", "Responsibility"],
                    [
                        ["Incident Commander", "Runs the response, approves actions, and maintains the decision log."],
                        ["CISO", "Owns the plan, declares severity, and briefs the executive team."],
                        ["Data Protection Officer", "Assesses privacy impact and decides whether notification is required."],
                        ["Legal Counsel", "Advises on privilege, law enforcement contact, and contractual notices."],
                        ["Communications Lead", "Prepares approved internal and external statements."],
                        ["IT Operations", "Executes containment, recovery, and evidence preservation."],
                        ["Human Resources", "Supports employee-related incidents and disciplinary steps."],
                    ],
                ),
                p(
                    "يقود مسؤول الحادث عملية الاستجابة ويحتفظ بسجل القرارات. ويتولى مسؤول حماية "
                    "البيانات تقييم الأثر على الخصوصية وقرار الإبلاغ، بينما يتولى المستشار القانوني "
                    "التنسيق مع الجهات المختصة."
                ),
            ],
        ),
        Section(
            "4. Detection and Triage",
            [
                p(
                    "Incidents may be reported through the 24-hour security hotline, the phishing "
                    "mailbox, monitoring alerts, vendor notifications, or employee reports. Every "
                    "report creates a ticket, even when it is later closed as a false positive."
                ),
                ul(
                    "The on-call analyst acknowledges a SEV-1 within 15 minutes and a SEV-2 within 30 minutes.",
                    "Triage records the affected systems, data categories, time of discovery, and initial scope.",
                    "The analyst checks whether personal data is involved; if yes, the DPO is paged immediately.",
                    "The incident commander opens a secure bridge and starts the decision log.",
                    "No one may delete logs or rebuild a system before the evidence lead approves.",
                ),
                p(
                    "يجب على المحلل المناوب تأكيد استلام حوادث المستوى الأول خلال خمس عشرة دقيقة "
                    "والمستوى الثاني خلال ثلاثين دقيقة، وتوثيق الأنظمة والبيانات المتأثرة ووقت الاكتشاف."
                ),
            ],
        ),
        Section(
            "5. Containment and Eradication",
            [
                p(
                    "Containment must limit spread without destroying evidence. The team chooses the "
                    "least disruptive action that protects customers and data, and records why each "
                    "action was taken."
                ),
                ul(
                    "Isolate affected endpoints and revoke compromised credentials.",
                    "Block malicious infrastructure at the network and email layers.",
                    "Preserve volatile evidence before shutting down or reimaging a system.",
                    "Apply the root-cause fix and verify it in a controlled environment.",
                    "Do not restore from backup until the restore point is confirmed clean.",
                ),
                p(
                    "يجب عزل الأجهزة المتأثرة وإلغاء الحسابات المخترقة، مع الحفاظ على الأدلة قبل "
                    "إعادة تصوير الأنظمة أو استعادتها من النسخ الاحتياطي."
                ),
            ],
        ),
        Section(
            "6. Evidence Preservation",
            [
                p(
                    "The evidence lead maintains a chain-of-custody register for every item collected. "
                    "Evidence must be stored in a restricted location with integrity hashes recorded "
                    "at collection and transfer."
                ),
                table(
                    ["Evidence type", "Collection method", "Retention"],
                    [
                        ["Disk or endpoint", "Forensic image with write blocker", "7 years"],
                        ["Memory", "Volatile memory capture", "7 years"],
                        ["Logs", "Export with hash manifest", "7 years"],
                        ["Email or documents", "Read-only export", "7 years"],
                        ["Interview notes", "Signed and dated record", "7 years"],
                    ],
                ),
                p(
                    "تحفظ الأدلة في موقع مقيد مع تسجيل بصمة السلامة عند الجمع والنقل، ويستمر "
                    "الاحتفاظ بها سبع سنوات أو حتى انتهاء أي إجراء قانوني."
                ),
            ],
        ),
        Section(
            "7. Regulatory and Individual Notification",
            [
                p(
                    "The DPO decides whether an incident is a notifiable personal data breach. The "
                    "decision and its rationale are recorded even when no notification is made."
                ),
                ul(
                    "Notify the competent supervisory authority within 72 hours of becoming aware of a notifiable breach.",
                    "If the 72-hour deadline is missed, submit the notification immediately with a reasoned explanation.",
                    "Notify affected individuals without undue delay when the breach is likely to result in a high risk.",
                    "Notify law enforcement when a criminal offence is suspected and Legal Counsel agrees.",
                    "Notify regulators in other jurisdictions when local law requires it.",
                ),
                p(
                    "يجب إبلاغ الجهة الرقابية المختصة خلال اثنتين وسبعين ساعة من العلم بالاختراق القابل "
                    "للإبلاغ، وإبلاغ الأفراد المتأثرين دون تأخير غير مبرر عند وجود خطر مرتفع."
                ),
            ],
        ),
        Section(
            "8. Communication",
            [
                p(
                    "Only the Communications Lead or an approved spokesperson may speak for NFG. "
                    "Statements must be factual, approved by the CISO, DPO, and Legal Counsel, and "
                    "published in Arabic and English when the audience requires both."
                ),
                ul(
                    "Do not speculate about the cause, scope, or attribution.",
                    "Do not publish customer names or unnecessary personal data.",
                    "Keep the regulator, affected customers, and staff aligned on the same facts.",
                    "Record every external communication in the incident file.",
                ),
                p(
                    "لا يجوز التحدث باسم المجموعة إلا للمتحدث المعتمد. ويجب أن تكون البيانات "
                    "دقيقة وخالية من التكهن، وأن تعتمدها إدارة الاتصال والمسؤول القانوني."
                ),
            ],
        ),
        Section(
            "9. Post-Incident Review",
            [
                p(
                    "A post-incident review is completed within 10 business days of closure. The "
                    "review is blameless, evidence-based, and focused on control gaps rather than "
                    "individual blame."
                ),
                table(
                    ["Output", "Owner", "Deadline"],
                    [
                        ["Timeline and root cause", "Incident Commander", "5 business days"],
                        ["Privacy impact summary", "DPO", "5 business days"],
                        ["Corrective action plan", "Control owners", "10 business days"],
                        ["Board summary", "CISO", "Next quarterly meeting"],
                        ["Training update", "Security Awareness Lead", "30 days"],
                    ],
                ),
                p(
                    "تُستكمل مراجعة ما بعد الحادث خلال عشرة أيام عمل من الإغلاق، وتُحوّل الدروس "
                    "المستفادة إلى إجراءات تصحيحية لها مالك وتاريخ استحقاق."
                ),
            ],
        ),
        Section(
            "10. Testing and Maintenance",
            [
                p(
                    "The plan is tested at least twice a year through a tabletop exercise and once a "
                    "year through a full simulation that includes the executive team and the DPO."
                ),
                ul(
                    "Backup restoration is tested quarterly.",
                    "Contact lists are reviewed monthly and after every personnel change.",
                    "Lessons from tests are tracked like real incidents.",
                    "The plan is reviewed annually and after a material change in systems or regulation.",
                ),
                p(
                    "تختبر الخطة مرتين سنوياً على الأقل من خلال تمرين مكتبي، ومرة سنوياً من خلال "
                    "محاكاة كاملة تشمل الإدارة التنفيذية ومسؤول حماية البيانات."
                ),
            ],
        ),
        Section(
            "11. Appendix — Escalation Contacts",
            [
                table(
                    ["Function", "Contact", "Availability"],
                    [
                        ["Security hotline", "+966 11 000 0000 (fictional)", "24/7"],
                        ["CISO", "ciso@nour.example", "24/7"],
                        ["Data Protection Officer", "privacy@nour.example", "Business hours; on-call for SEV-1"],
                        ["Legal Counsel", "legal@nour.example", "Business hours; on-call for SEV-1"],
                        ["Communications", "comms@nour.example", "Business hours"],
                        ["IT Service Desk", "servicedesk@nour.example", "24/7"],
                    ],
                ),
                p(
                    "This appendix is fictional and must be replaced with the current contact list "
                    "before use in a real environment. Review the list monthly."
                ),
            ],
        ),
    ],
)


# --------------------------------------------------------------------------- #
# 4. Markdown retention schedule
# --------------------------------------------------------------------------- #
RETENTION_MD = """# Records Retention Schedule

**Nour Financial Group · NFG-PRV-006 · Version 4.0**

- **Effective date:** 1 February 2026
- **Owner:** Chief Privacy Officer
- **Applies to:** all group entities, shared services, and approved processors
- **Review cycle:** annual

This schedule sets the minimum retention period for records that contain personal data. A longer period may apply when a legal hold, investigation, or regulatory request is active. When two periods conflict, the longer period applies.

## How to use this schedule

1. Identify the record category and the event that starts the retention clock.
2. Confirm that no legal hold or open investigation applies.
3. Retain the record in the approved system for the stated period.
4. Dispose of the record securely at the end of the period and record the disposal.

## Retention periods

| Record category | Examples | Retention period | Clock starts |
| --- | --- | --- | --- |
| Customer identity (KYC) | Passport copy, national ID, proof of address, beneficial owner records | 5 years | End of the customer relationship |
| Transaction records | Payments, transfers, statements, reconciliation files | 10 years | Transaction date |
| Tax records | Invoices, withholding records, VAT returns | 10 years | End of the tax year |
| CCTV footage | Branch, ATM, and headquarters cameras | 30 days | Recording date |
| Access and security logs | VPN, badge, administrator, and database audit logs | 12 months | Log date |
| Job applicant records | CVs, interview notes, assessment results | 24 months | Application decision |
| Employee records | Contract, performance, disciplinary, and exit records | 7 years | End of employment |
| Payroll records | Salary, deductions, benefits, and bank instructions | 10 years | End of the tax year |
| Occupational health records | Medical clearances, accommodations, fitness notes | 10 years | End of employment |
| Marketing consent | Opt-in evidence, preference history, withdrawal records | 24 months | Consent withdrawal |
| Customer complaints | Complaint file, investigation notes, resolution | 5 years | Complaint closure |
| Vendor contracts | Master agreement, DPA, security schedule, audit reports | 10 years | Contract expiry |
| Incident records | Decision log, evidence register, notification file | 7 years | Incident closure |
| Backup copies | Database and file backups, snapshot copies | 35 days | Backup creation |
| Website analytics | Pseudonymous event data and campaign attribution | 14 months | Event date |
| Call recordings | Customer service and complaint calls | 12 months | Call date |

## Legal holds

A legal hold suspends deletion for any record that may be relevant to litigation, an investigation, or a regulatory request. The Legal team issues the hold in writing, and the Data Protection Office notifies the affected record owners. Deletion resumes only after Legal releases the hold in writing.

## Disposal standard

- Electronic records must be deleted so they cannot be recovered through normal tools.
- Paper records must be cross-cut shredded or destroyed by an approved vendor.
- Storage media must be sanitised using NIST SP 800-88 methods.
- The disposal log must record the record category, date, method, and approver.
- Disposal certificates are retained for seven years.

## Responsibilities

| Role | Responsibility |
| --- | --- |
| Data Owners | Confirm the retention period and approve disposal. |
| Data Protection Office | Maintains this schedule and interprets exceptions. |
| Records Management | Runs the annual disposal campaign and keeps the disposal log. |
| Legal | Issues and releases legal holds. |
| Internal Audit | Samples retention and disposal evidence annually. |

## Review history

| Version | Date | Change |
| --- | --- | --- |
| 3.0 | 10 June 2024 | Added vendor and incident categories. |
| 3.5 | 14 September 2025 | Reduced backup retention from 90 to 35 days. |
| 4.0 | 1 February 2026 | Added analytics and call recording; clarified legal holds. |

> Fictional demonstration document. Nour Financial Group is not a real company.
"""


# --------------------------------------------------------------------------- #
# 5. DOCX vendor assessment
# --------------------------------------------------------------------------- #
def build_vendor_docx(output: Path) -> None:
    from docx import Document as DocxDocument
    from docx.shared import Pt

    doc = DocxDocument()
    styles = doc.styles
    styles["Normal"].font.name = "Calibri"
    styles["Normal"].font.size = Pt(10.5)

    doc.add_heading("Vendor Risk Assessment", level=0)
    doc.add_paragraph("Nour Financial Group · NFG-VRM-021 · Version 1.3")

    summary = doc.add_table(rows=1, cols=2)
    summary.style = "Table Grid"
    summary.rows[0].cells[0].text = "Field"
    summary.rows[0].cells[1].text = "Assessment"
    for key, value in [
        ("Vendor", "Atlas Cloud Services"),
        ("Service", "Customer analytics and segmentation platform"),
        ("Risk tier", "High"),
        ("Assessment date", "18 May 2026"),
        ("Next reassessment", "18 May 2027"),
        ("Assessor", "Third-Party Risk, Nour Financial Group"),
        ("Decision", "Conditional approval — remediation required before production data"),
    ]:
        row = summary.add_row().cells
        row[0].text = key
        row[1].text = value

    doc.add_heading("1. Scope and data categories", level=1)
    doc.add_paragraph(
        "Atlas Cloud Services hosts a customer analytics platform used by the retail banking "
        "and wealth divisions. The platform receives customer identifiers, account balances, "
        "transaction summaries, and marketing preferences. It does not receive full payment "
        "card numbers or national ID images."
    )
    doc.add_paragraph(
        "Processing locations are Riyadh (primary), Dubai (support), and Frankfurt (analytics "
        "logs). The Frankfurt processing is the subject of a separate transfer impact assessment."
    )

    doc.add_heading("2. Security controls reviewed", level=1)
    controls = doc.add_table(rows=1, cols=2)
    controls.style = "Table Grid"
    controls.rows[0].cells[0].text = "Control"
    controls.rows[0].cells[1].text = "Evidence"
    for key, value in [
        ("Encryption at rest", "AES-256 with customer-managed keys in the Riyadh region."),
        ("Encryption in transit", "TLS 1.3 for all external and service-to-service connections."),
        ("Multi-factor authentication", "Enforced for all administrative and remote access."),
        ("Independent assurance", "SOC 2 Type II report covering the period ended 31 December 2025; ISO/IEC 27001 certificate valid to 30 November 2026."),
        ("Penetration testing", "Independent external test completed in February 2026; two medium findings closed."),
        ("Vulnerability management", "Critical findings remediated within 15 days; high findings within 30 days."),
        ("Logging and monitoring", "Centralised logging with 12-month retention and 24/7 monitoring."),
        ("Business continuity", "Recovery time objective of four hours for the analytics platform; restore test completed in March 2026."),
    ]:
        row = controls.add_row().cells
        row[0].text = key
        row[1].text = value

    doc.add_heading("3. Subprocessors", level=1)
    subprocessors = doc.add_table(rows=1, cols=3)
    subprocessors.style = "Table Grid"
    subprocessors.rows[0].cells[0].text = "Subprocessor"
    subprocessors.rows[0].cells[1].text = "Purpose"
    subprocessors.rows[0].cells[2].text = "Location"
    for row_values in [
        ("Atlas Storage EU GmbH", "Encrypted analytics log storage", "Germany"),
        ("Gulf Support Partners", "Tier-2 customer support", "United Arab Emirates"),
        ("SecureMail Ltd", "Transactional email delivery", "United Kingdom"),
    ]:
        row = subprocessors.add_row().cells
        for index, value in enumerate(row_values):
            row[index].text = value

    doc.add_heading("4. Findings", level=1)
    findings = doc.add_table(rows=1, cols=3)
    findings.style = "Table Grid"
    findings.rows[0].cells[0].text = "Finding"
    findings.rows[0].cells[1].text = "Severity"
    findings.rows[0].cells[2].text = "Required action"
    for row_values in [
        ("Subprocessor notice period is 15 days; the NFG contract requires 30 days.", "High", "Amend the DPA to require 30 days' notice before adding or changing a subprocessor."),
        ("Analytics logs are processed in Frankfurt without a completed transfer impact assessment.", "High", "Complete the transfer impact assessment and obtain CPO written approval before go-live."),
        ("Customer deletion certification is issued within 45 days.", "Medium", "Reduce the deletion certification period to 30 days."),
        ("Incident notification is contractually set at 24 hours.", "Compliant", "No action; verify during the annual audit."),
        ("Annual independent audit right is included in the contract.", "Compliant", "No action; schedule the first audit for Q1 2027."),
    ]:
        row = findings.add_row().cells
        for index, value in enumerate(row_values):
            row[index].text = value

    doc.add_heading("5. Risk rating and decision", level=1)
    doc.add_paragraph(
        "The vendor is rated High risk because it processes a large volume of customer data, "
        "supports a business-critical analytics service, and has two open high-severity findings. "
        "The risk rating remains High until both findings are closed and verified."
    )
    doc.add_paragraph(
        "Conditional approval is granted for a limited pilot with pseudonymised data only. "
        "Production personal data may not be sent until the CPO confirms that the DPA amendment, "
        "transfer impact assessment, and deletion-period change are complete."
    )

    doc.add_heading("6. Approval and reassessment", level=1)
    approval = doc.add_table(rows=1, cols=2)
    approval.style = "Table Grid"
    approval.rows[0].cells[0].text = "Approval"
    approval.rows[0].cells[1].text = "Record"
    for key, value in [
        ("Business owner", "Head of Retail Analytics"),
        ("Privacy approval", "Chief Privacy Officer — conditional, 18 May 2026"),
        ("Security approval", "CISO — conditional, 18 May 2026"),
        ("Reassessment", "Annual, and after any material change in scope or a confirmed incident"),
        ("Contract reference", "NFG-VRM-021 / Atlas Cloud Services DPA"),
    ]:
        row = approval.add_row().cells
        row[0].text = key
        row[1].text = value

    doc.add_page_break()
    doc.add_paragraph(
        "Fictional demonstration document. Nour Financial Group and Atlas Cloud Services are "
        "not real companies. Do not use this assessment as legal or security advice."
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output))


# --------------------------------------------------------------------------- #
# 6. Arabic employee privacy notice
# --------------------------------------------------------------------------- #
EMPLOYEE_NOTICE_AR = """إشعار خصوصية الموظفين
مجموعة نور المالية · NFG-HR-009 · الإصدار 2.0
تاريخ السريان: ١ أبريل ٢٠٢٦

\f
المادة ١ — مقدمة
يشرح هذا الإشعار كيفية جمع مجموعة نور المالية لبيانات الموظفين والمتعاقدين واستخدامها وحمايتها. ويشكل جزءاً من سياسة حماية البيانات في المجموعة. ويمكن الحصول على نسخة كاملة من السياسة من مكتب حماية البيانات.

\f
المادة ٢ — البيانات التي نجمعها
نجمع بيانات التعريف مثل الاسم ورقم الهوية الوطنية وتاريخ الميلاد ومعلومات الاتصال. ونجمع بيانات العمل مثل المسمى الوظيفي والقسم والمدير والتقييمات. ونجمع بيانات الرواتب والحضور والإجازات والمزايا. وقد نجمع بيانات طبية محدودة عند الحاجة إلى ترتيبات عمل أو إجازة مرضية.

\f
المادة ٣ — أغراض المعالجة
نعالج بيانات الموظفين لإدارة علاقة العمل ودفع الرواتب وإدارة المزايا والامتثال للأنظمة الضريبية والعملية. ونستخدم البيانات أيضاً في التحقيقات الداخلية وإدارة الأداء والتخطيط للقوى العاملة. ولا نستخدم بيانات الموظفين في التسويق دون موافقة منفصلة.

\f
المادة ٤ — المشاركة
نشارك البيانات مع معالجي الرواتب والمزايا ومقدمي الخدمات الطبية والجهات الحكومية عند وجود التزام قانوني. ويجب أن يوقع كل معالج اتفاقية معالجة بيانات تتضمن ضوابط الأمن والسرية ومدد الاحتفاظ. ولا نبيع بيانات الموظفين.

\f
المادة ٥ — مدة الاحتفاظ
نحتفظ بسجلات الموظفين لمدة سبع سنوات بعد انتهاء الخدمة. ونحتفظ بسجلات الحضور والإجازات لمدة ٢٤ شهراً. وتحفظ تسجيلات كاميرات المراقبة ٣٠ يوماً. وتحفظ السجلات الطبية ١٠ سنوات بعد انتهاء الخدمة. وتحذف البيانات التي لا يوجد لها أساس قانوني أو تشغيلي.

\f
المادة ٦ — المراقبة
تراقب المجموعة أجهزة الحاسوب والشبكات المملوكة لها لحماية الأنظمة والبيانات. ولا تراقب الحسابات الشخصية أو المحادثات الخاصة على أجهزة الموظفين الشخصية. ويتم إشعار الموظفين قبل أي مراقبة إضافية، وتُستخدم نتائج المراقبة للأغراض الأمنية فقط.

\f
المادة ٧ — حقوقك
يحق لك طلب نسخة من بياناتك وتصحيحها أو حذفها عندما يسمح القانون. ويجب الرد على طلبك خلال ٣٠ يوماً تقويمياً بعد التحقق من هويتك. ويمكنك الاعتراض على معالجة معينة أو سحب موافقتك عندما تكون الموافقة هي الأساس القانوني.

\f
المادة ٨ — التواصل
للاستفسار عن هذا الإشعار أو تقديم طلب، تواصل مع مكتب حماية البيانات على privacy@nour.example. ولمعالجة شكوى تتعلق ببيانات الموظفين، يمكن التواصل مع إدارة الموارد البشرية على hr@nour.example.

ملاحظة: هذه وثيقة توضيحية خيالية. مجموعة نور المالية ليست شركة حقيقية، ولا تحتوي هذه الوثيقة على بيانات حقيقية.
"""


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #
def build_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for spec in (POLICY_EN, POLICY_AR, INCIDENT):
        target = output_dir / spec.filename
        build_pdf(spec, target)
        written.append(target)

    retention = output_dir / "nour_records_retention_schedule.md"
    retention.write_text(RETENTION_MD, encoding="utf-8")
    written.append(retention)

    vendor = output_dir / "nour_vendor_risk_assessment.docx"
    build_vendor_docx(vendor)
    written.append(vendor)

    employee = output_dir / "nour_employee_privacy_notice_ar.txt"
    employee.write_text(EMPLOYEE_NOTICE_AR, encoding="utf-8")
    written.append(employee)

    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        written = build_all(args.output_dir)
    except SystemExit as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for path in written:
        size = path.stat().st_size
        print(f"Wrote {path.relative_to(PROJECT_ROOT)} ({size / 1024:.1f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
