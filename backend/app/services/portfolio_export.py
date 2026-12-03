"""Portfolio-level audit export: JSON (audit-ready) and PDF (human-readable)."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Invoice


def _fmt_amount(value: Decimal | int | float | str | None) -> str:
    """Format a monetary amount as a two-decimal string without floating-point drift."""
    dec = Decimal(str(value)) if value is not None else Decimal("0")
    return f"{dec.quantize(Decimal('0.01'))}"


def _esc(value: object) -> str:
    """Escape dynamic text for ReportLab Paragraph XML markup."""
    if value is None:
        return "—"
    text = str(value).strip()
    return escape(text) if text else "—"


def _norm_filter(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def collect(
    db: Session,
    status: str | None = None,
    vendor: str | None = None,
) -> dict:
    """Collect the filtered invoice register and decision trails for export."""
    status_filter = _norm_filter(status)
    vendor_filter = _norm_filter(vendor)

    stmt = select(Invoice).order_by(
        Invoice.created_at.asc(),
        Invoice.invoice_number.asc(),
        Invoice.id.asc(),
    )
    if status_filter is not None:
        stmt = stmt.where(Invoice.status == status_filter)
    if vendor_filter is not None:
        stmt = stmt.where(func.lower(Invoice.vendor_name) == vendor_filter.lower())

    invoices = list(db.execute(stmt).scalars())
    invoice_ids = [inv.id for inv in invoices]

    trails_by_invoice: dict[str, list[AuditLog]] = defaultdict(list)
    if invoice_ids:
        audit_rows = db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id.in_(invoice_ids))
            .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
        ).scalars()
        for row in audit_rows:
            trails_by_invoice[row.invoice_id].append(row)

    total_amount = Decimal("0.00")
    status_counts: Counter[str] = Counter()
    currency_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    rule_counts: Counter[str] = Counter()
    agent_counts: Counter[str] = Counter()

    invoice_items: list[dict] = []
    for inv in invoices:
        amount_dec = Decimal(str(inv.amount or 0)).quantize(Decimal("0.01"))
        currency = inv.currency or "USD"
        total_amount += amount_dec
        status_counts[inv.status] += 1
        currency_totals[currency] += amount_dec

        trail = trails_by_invoice.get(inv.id, [])
        primary_rule: str | None = None
        audit_actions: list[str] = []
        decision_trail: list[dict] = []

        for entry in trail:
            audit_actions.append(entry.action)
            agent_counts[entry.agent_name] += 1
            if entry.rule_fired:
                primary_rule = entry.rule_fired
                rule_counts[entry.rule_fired] += 1

            decision_trail.append(
                {
                    "at": entry.created_at.isoformat() if entry.created_at else None,
                    "agent": entry.agent_name,
                    "action": entry.action,
                    "rule_fired": entry.rule_fired,
                    "confidence": entry.confidence,
                    "reasoning": entry.reasoning,
                    "duration_ms": entry.duration_ms,
                }
            )

        invoice_items.append(
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "vendor_name": inv.vendor_name,
                "amount": _fmt_amount(amount_dec),
                "currency": currency,
                "status": inv.status,
                "confidence": inv.confidence_score,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
                "primary_rule": primary_rule,
                "audit_entry_count": len(trail),
                "audit_actions": audit_actions,
                "decision_trail": decision_trail,
            }
        )

    rules_fired = [
        {"rule": rule, "count": count}
        for rule, count in sorted(rule_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    agents = [
        {"agent": agent, "count": count}
        for agent, count in sorted(agent_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {
        "product": "InvoiceFlow",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "filters": {
            "status": status_filter,
            "vendor": vendor_filter,
        },
        "totals": {
            "invoice_count": len(invoice_items),
            "total_amount": _fmt_amount(total_amount),
            "by_status": {k: status_counts[k] for k in sorted(status_counts)},
            "by_currency": {
                k: _fmt_amount(currency_totals[k]) for k in sorted(currency_totals)
            },
        },
        "invoices": invoice_items,
        "rules_fired": rules_fired,
        "agents": agents,
    }


def to_json(payload: dict) -> bytes:
    """Serialize the portfolio export payload to UTF-8 JSON bytes."""
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str).encode("utf-8")


def _styled_table(rows: list[list], col_widths: list[float], *, repeat_rows: int = 1) -> Table:
    table = Table(rows, colWidths=col_widths, repeatRows=repeat_rows)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def to_pdf(payload: dict) -> bytes:
    """Render the portfolio export payload as a letter-portrait PDF."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        title="InvoiceFlow — Portfolio Audit Register",
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PortfolioTitle", parent=styles["Title"], fontSize=18, leading=22, spaceAfter=4
    )
    subtitle_style = ParagraphStyle(
        "PortfolioSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#4b5563"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "PortfolioSection",
        parent=styles["Heading2"],
        fontSize=12,
        leading=15,
        spaceBefore=12,
        spaceAfter=6,
    )
    sub_section_style = ParagraphStyle(
        "PortfolioSubSection",
        parent=styles["Heading3"],
        fontSize=10,
        leading=13,
        spaceBefore=8,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle("PortfolioCell", parent=styles["Normal"], fontSize=9, leading=11)
    head_style = ParagraphStyle(
        "PortfolioHead",
        parent=styles["Normal"],
        fontSize=9,
        leading=11,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    filters = payload.get("filters") or {}
    totals = payload.get("totals") or {}
    invoices = payload.get("invoices") or []
    rules_fired = payload.get("rules_fired") or []

    filter_parts = []
    if filters.get("status"):
        filter_parts.append(f"status={filters['status']}")
    if filters.get("vendor"):
        filter_parts.append(f"vendor={filters['vendor']}")
    filter_summary = ", ".join(filter_parts) if filter_parts else "none (full portfolio)"

    # Cover block
    story: list = [
        Paragraph(f"{_esc(payload.get('product', 'InvoiceFlow'))} — Portfolio Audit Register", title_style),
        Paragraph(
            f"Generated (UTC): {_esc(payload.get('generated_at'))} &nbsp;|&nbsp; "
            f"Filters: {_esc(filter_summary)}",
            subtitle_style,
        ),
    ]

    by_status = totals.get("by_status") or {}
    by_currency = totals.get("by_currency") or {}
    status_str = ", ".join(f"{k}: {v}" for k, v in by_status.items()) or "—"
    currency_str = ", ".join(f"{k} {v}" for k, v in by_currency.items()) or "—"

    totals_rows = [
        [Paragraph("Portfolio Summary", head_style), Paragraph("Value", head_style)],
        [Paragraph("Invoices", cell_style), Paragraph(_esc(totals.get("invoice_count", 0)), cell_style)],
        [Paragraph("Total Amount", cell_style), Paragraph(_esc(totals.get("total_amount", "0.00")), cell_style)],
        [Paragraph("By Currency", cell_style), Paragraph(_esc(currency_str), cell_style)],
        [Paragraph("By Status", cell_style), Paragraph(_esc(status_str), cell_style)],
    ]
    story.append(_styled_table(totals_rows, [2.0 * inch, 5.0 * inch]))
    story.append(Spacer(1, 8))

    # Register table
    story.append(Paragraph("Invoice Register", section_style))
    if not invoices:
        story.append(
            Paragraph("No invoices matched the selected filters.", cell_style)
        )
    else:
        reg_rows = [
            [
                Paragraph("Number", head_style),
                Paragraph("Vendor", head_style),
                Paragraph("Amount", head_style),
                Paragraph("Status", head_style),
                Paragraph("Primary Rule", head_style),
                Paragraph("Conf.", head_style),
            ]
        ]
        for inv in invoices:
            conf = inv.get("confidence")
            conf_str = f"{float(conf):.2f}" if conf is not None else "—"
            amt_str = f"{inv.get('currency', 'USD')} {inv.get('amount', '0.00')}"
            reg_rows.append(
                [
                    Paragraph(_esc(inv.get("invoice_number") or inv.get("id")), cell_style),
                    Paragraph(_esc(inv.get("vendor_name") or "Unread document"), cell_style),
                    Paragraph(_esc(amt_str), cell_style),
                    Paragraph(_esc(inv.get("status")), cell_style),
                    Paragraph(_esc(inv.get("primary_rule")), cell_style),
                    Paragraph(_esc(conf_str), cell_style),
                ]
            )
        story.append(
            _styled_table(
                reg_rows,
                [1.05 * inch, 1.7 * inch, 1.05 * inch, 1.1 * inch, 1.45 * inch, 0.65 * inch],
            )
        )

    # Rules fired table
    story.append(Paragraph("Rules Fired", section_style))
    if not rules_fired:
        story.append(Paragraph("No rules fired in the filtered register.", cell_style))
    else:
        rule_rows = [[Paragraph("Rule", head_style), Paragraph("Count", head_style)]]
        for row in rules_fired:
            rule_rows.append(
                [
                    Paragraph(_esc(row.get("rule")), cell_style),
                    Paragraph(_esc(row.get("count")), cell_style),
                ]
            )
        story.append(_styled_table(rule_rows, [5.5 * inch, 1.5 * inch]))

    # Per-invoice appendix
    if invoices:
        story.append(Paragraph("Appendix: Per-Invoice Decision Trails", section_style))
        for inv in invoices:
            inv_num = inv.get("invoice_number") or inv.get("id")
            vendor_name = inv.get("vendor_name") or "Unread document"
            amt_str = f"{inv.get('currency', 'USD')} {inv.get('amount', '0.00')}"
            story.append(
                Paragraph(
                    f"{_esc(inv_num)} — {_esc(vendor_name)} "
                    f"({_esc(amt_str)}, {_esc(inv.get('status'))}, "
                    f"primary rule: {_esc(inv.get('primary_rule'))})",
                    sub_section_style,
                )
            )
            trail = inv.get("decision_trail") or []
            if not trail:
                story.append(Paragraph("No audit entries recorded.", cell_style))
                continue
            trail_rows = [
                [
                    Paragraph("Time (UTC)", head_style),
                    Paragraph("Agent", head_style),
                    Paragraph("Action", head_style),
                    Paragraph("Rule Fired", head_style),
                    Paragraph("Conf.", head_style),
                    Paragraph("Reasoning", head_style),
                ]
            ]
            for entry in trail:
                at_val = str(entry.get("at") or "")
                time_short = at_val[11:19] if len(at_val) >= 19 else at_val
                e_conf = entry.get("confidence")
                e_conf_str = f"{float(e_conf):.2f}" if e_conf is not None else "—"
                trail_rows.append(
                    [
                        Paragraph(_esc(time_short), cell_style),
                        Paragraph(_esc(entry.get("agent")), cell_style),
                        Paragraph(_esc(entry.get("action")), cell_style),
                        Paragraph(_esc(entry.get("rule_fired")), cell_style),
                        Paragraph(_esc(e_conf_str), cell_style),
                        Paragraph(_esc(entry.get("reasoning")), cell_style),
                    ]
                )
            story.append(
                _styled_table(
                    trail_rows,
                    [0.75 * inch, 0.85 * inch, 1.0 * inch, 1.1 * inch, 0.55 * inch, 2.75 * inch],
                )
            )

    doc.build(story)
    return buf.getvalue()
