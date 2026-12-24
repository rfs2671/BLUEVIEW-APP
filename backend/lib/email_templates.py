"""MR.9 — Email templates for the renewal notification system.

Five trigger types ship in this module, each as a pure function that
returns {subject, html, text} given a context dict. Templates are
operator-friendly (plain language, no MR.X jargon) and follow the
visual conventions of the existing inline templates in
permit_renewal._send_health_check_alert and server._send_renewal_alert
(card-style HTML, gray-on-white, brand footer).

Why Python functions, not a templates/emails/ directory of .html files:
  • The existing code keeps email HTML as inline f-strings — no Jinja2,
    no template loader, no separate file format. Honoring that
    convention keeps the diff minimal and dodges a dependency add.
  • Pure functions are trivial to unit-test without a renderer or
    fixture filesystem.
  • The 5 templates share enough structure (header, body, action
    button, footer) to factor out a shared `_card(...)` helper. A
    Jinja directory would make that factoring awkward.

Each template takes a context dict with these standard keys:
  recipient_name        — string, "Hi <name>," opener
  project_name          — string
  project_address       — string
  permit_job_number     — string (e.g. "B00736930")
  permit_work_type      — string (e.g. "Plumbing")
  current_expiration    — string (formatted date, e.g. "Jun 15, 2026")
  action_link           — full URL to the renewal-detail page

Trigger-specific keys layered on top:
  T-30 / T-14 / T-7  — days_until_expiry: int
  stuck              — days_stuck: int
  completed          — new_expiration: string
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Tuple


# ── Shared rendering ────────────────────────────────────────────────

_FONT_STACK = (
    "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Oxygen,"
    "Ubuntu,Cantarell,sans-serif"
)


def _e(value: Any) -> str:
    """A value as text inside the HTML body. Every name, address and title
    here is typed by a user, and these emails go out as LeveLog: unescaped, a
    project called `<a href=...>` is a working link in a customer's inbox."""
    return escape(str(value))


def _card(
    *,
    header_color: str,
    header_emoji: str,
    header_title: str,
    header_subtitle: str,
    body_html: str,
    # OPTIONAL. A template whose recipients have no account gets no button —
    # see render_project_daily_report. Supply both or neither; neither renders
    # the card with no action at all, which is the point.
    action_label: str = "",
    action_url: str = "",
) -> str:
    """Shared HTML wrapper. All templates produce a card with a
    colored header, body content, primary action button, and the
    LeveLog footer. Renders well in Gmail/Outlook/iOS Mail (tested
    visually against the existing _send_health_check_alert template
    which uses the same shell).

    Escapes everything but `body_html`, which is markup: its author escapes."""
    action_block = (
        f'<div style="text-align:center;margin-top:24px;">'
        f'<a href="{_e(action_url)}"'
        f' style="display:inline-block;background:#3b82f6;color:#fff;'
        f'padding:12px 24px;border-radius:6px;text-decoration:none;'
        f'font-size:14px;font-weight:600;">{_e(action_label)}</a></div>'
    ) if (action_label and action_url) else ""

    return f"""
<div style="font-family:{_FONT_STACK};max-width:600px;margin:0 auto;">
  <div style="background:{header_color};color:white;padding:20px 24px;border-radius:8px 8px 0 0;">
    <h1 style="margin:0;font-size:18px;">{header_emoji} {_e(header_title)}</h1>
    <p style="margin:4px 0 0;opacity:0.9;font-size:14px;">{_e(header_subtitle)}</p>
  </div>
  <div style="background:#fff;border:1px solid #e5e7eb;border-top:none;padding:24px;border-radius:0 0 8px 8px;">
    {body_html}
    {action_block}
  </div>
  <p style="text-align:center;font-size:10px;color:#cbd5e1;margin-top:16px;letter-spacing:2px;">
    LEVELOG COMPLIANCE
  </p>
</div>
""".strip()


# ── The detail rows ─────────────────────────────────────────────────────────
#
# A TABLE ROW, NOT A FLEX BOX. This rendered as "Project588 Thomas S Boyland
# Street" — the label and the value with nothing between them — on the
# operator's mail client, and on every row of every one of these templates.
#
# The cause was `display:flex; justify-content:space-between`. Flexbox is not
# supported by Outlook's Word rendering engine and is unreliable across the
# rest, so the two spans simply fell back to inline and ran together. The
# report renderer already knows this and says so — generate_combined_report's
# docstring: "table layout, zero flexbox".
#
# So: a two-cell row, the label column fixed and top-aligned so a long value
# wraps beside it rather than under it, and real horizontal padding between
# them. `_ROW_OPEN`/`_ROW_CLOSE` wrap the callers, because a <tr> outside a
# <table> is not rendered at all.
#
# TYPOGRAPHY ONLY — every string these templates say is unchanged.
_ROW_OPEN = (
    '<table cellpadding="0" cellspacing="0" border="0" width="100%" '
    'role="presentation" style="background:#f9fafb;border-radius:6px;'
    'margin:16px 0;border-collapse:separate;">'
)
_ROW_CLOSE = '</table>'


def _detail_row(label: str, value: str) -> str:
    return (
        '<tr>'
        f'<td width="38%" valign="top" style="padding:8px 12px 8px 16px;'
        f'border-bottom:1px solid #f3f4f6;font-size:12px;color:#6b7280;'
        f'white-space:nowrap;">{_e(label)}</td>'
        f'<td valign="top" align="right" style="padding:8px 16px 8px 12px;'
        f'border-bottom:1px solid #f3f4f6;font-size:13px;color:#111827;'
        f'font-weight:500;">{_e(value)}</td>'
        '</tr>'
    )


def _common_details_block(ctx: Dict[str, Any]) -> str:
    """Shared "permit details" block — same across all 5 templates."""
    return (
        _ROW_OPEN
        + _detail_row("Project", ctx.get("project_name") or "—")
        + _detail_row("Address", ctx.get("project_address") or "—")
        + _detail_row("Job Number", ctx.get("permit_job_number") or "—")
        + _detail_row("Work Type", ctx.get("permit_work_type") or "—")
        + _detail_row("Current Expiration", ctx.get("current_expiration") or "—")
        + _ROW_CLOSE
    )


def _greeting(ctx: Dict[str, Any]) -> str:
    name = (ctx.get("recipient_name") or "").strip()
    return f"<p style=\"margin:0 0 16px;font-size:14px;color:#374151;\">Hi {_e(name or 'there')},</p>"


# ── Trigger templates ──────────────────────────────────────────────
#
# Each function returns (subject, html, text). The text fallback is
# rendered for clients that don't support HTML; both are sent in the
# same Resend send call so the email client picks based on capabilities.

def render_t_minus_30(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    project = ctx.get("project_name") or "—"
    job = ctx.get("permit_job_number") or "—"
    days = ctx.get("days_until_expiry", 30)
    subject = f"Renewal due in {days} days: {project} — {job}"
    body = (
        _greeting(ctx)
        + f'<p style="margin:0 0 16px;font-size:14px;color:#374151;line-height:1.5;">'
          f'A permit on <b>{_e(project)}</b> is due for renewal in <b>{_e(days)} days</b>. '
          f'No action is required yet — this is an early-warning notice so you '
          f'have time to plan the filing window.'
          f'</p>'
        + _common_details_block(ctx)
        + '<p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">'
          'Click below to review the permit and start the renewal when ready.'
          '</p>'
    )
    html = _card(
        header_color="#3b82f6",
        header_emoji="📅",
        header_title="Renewal Due in 30 Days",
        header_subtitle="Early-warning notice",
        body_html=body,
        action_label="Review Permit",
        action_url=ctx.get("action_link") or "#",
    )
    text = (
        f"Hi {ctx.get('recipient_name') or 'there'},\n\n"
        f"A permit on {project} is due for renewal in {days} days.\n\n"
        f"Project: {project}\n"
        f"Address: {ctx.get('project_address') or '—'}\n"
        f"Job Number: {job}\n"
        f"Work Type: {ctx.get('permit_work_type') or '—'}\n"
        f"Current Expiration: {ctx.get('current_expiration') or '—'}\n\n"
        f"Review the permit: {ctx.get('action_link') or '(no link)'}\n\n"
        f"— LeveLog Compliance"
    )
    return subject, html, text


def render_t_minus_14(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    project = ctx.get("project_name") or "—"
    job = ctx.get("permit_job_number") or "—"
    days = ctx.get("days_until_expiry", 14)
    subject = f"Renewal due in {days} days: {project} — {job}"
    body = (
        _greeting(ctx)
        + f'<p style="margin:0 0 16px;font-size:14px;color:#374151;line-height:1.5;">'
          f'A permit on <b>{_e(project)}</b> expires in <b>{_e(days)} days</b>. '
          f'If you have not started the renewal, now is a good time. '
          f'DOB processing typically takes 5–10 business days, so filing '
          f'today still gives a comfortable buffer.'
          f'</p>'
        + _common_details_block(ctx)
        + '<p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">'
          'Click below to file the renewal through LeveLog — '
          'the agent will submit on DOB NOW under the licensee\'s credentials.'
          '</p>'
    )
    html = _card(
        header_color="#f59e0b",
        header_emoji="⚠️",
        header_title="Renewal Due in 14 Days",
        header_subtitle="Time to file",
        body_html=body,
        action_label="File Renewal",
        action_url=ctx.get("action_link") or "#",
    )
    text = (
        f"Hi {ctx.get('recipient_name') or 'there'},\n\n"
        f"A permit on {project} expires in {days} days. "
        f"DOB processing typically takes 5-10 business days, so filing "
        f"today still gives a comfortable buffer.\n\n"
        f"Project: {project}\n"
        f"Address: {ctx.get('project_address') or '—'}\n"
        f"Job Number: {job}\n"
        f"Work Type: {ctx.get('permit_work_type') or '—'}\n"
        f"Current Expiration: {ctx.get('current_expiration') or '—'}\n\n"
        f"File the renewal: {ctx.get('action_link') or '(no link)'}\n\n"
        f"— LeveLog Compliance"
    )
    return subject, html, text


def render_t_minus_7(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    project = ctx.get("project_name") or "—"
    job = ctx.get("permit_job_number") or "—"
    days = ctx.get("days_until_expiry", 7)
    subject = f"URGENT: Renewal due in {days} days: {project} — {job}"
    body = (
        _greeting(ctx)
        + f'<div style="background:#fef2f2;border:1px solid #fecaca;'
          f'border-radius:6px;padding:12px 16px;margin-bottom:16px;">'
          f'<p style="margin:0;font-size:14px;color:#991b1b;font-weight:600;">'
          f'⚠️ This permit expires in {days} days.'
          f'</p>'
          f'<p style="margin:6px 0 0;font-size:13px;color:#7f1d1d;line-height:1.5;">'
          f'If the permit lapses before renewal, the project may incur '
          f'stop-work or fee penalties. File now to leave time for DOB '
          f'processing.'
          f'</p>'
          f'</div>'
        + _common_details_block(ctx)
        + '<p style="margin:0;font-size:13px;color:#374151;line-height:1.5;">'
          '<b>File today.</b> The LeveLog agent submits within minutes; '
          'DOB processing follows.'
          '</p>'
    )
    html = _card(
        header_color="#dc2626",
        header_emoji="🚨",
        header_title=f"URGENT: {days}-Day Renewal Window",
        header_subtitle="File today to avoid lapse",
        body_html=body,
        action_label="File Renewal Now",
        action_url=ctx.get("action_link") or "#",
    )
    text = (
        f"URGENT — {days}-day renewal window\n\n"
        f"Hi {ctx.get('recipient_name') or 'there'},\n\n"
        f"This permit expires in {days} days. If it lapses before renewal, "
        f"the project may incur stop-work or fee penalties.\n\n"
        f"Project: {project}\n"
        f"Address: {ctx.get('project_address') or '—'}\n"
        f"Job Number: {job}\n"
        f"Work Type: {ctx.get('permit_work_type') or '—'}\n"
        f"Current Expiration: {ctx.get('current_expiration') or '—'}\n\n"
        f"File now: {ctx.get('action_link') or '(no link)'}\n\n"
        f"— LeveLog Compliance"
    )
    return subject, html, text


def render_stuck(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    project = ctx.get("project_name") or "—"
    job = ctx.get("permit_job_number") or "—"
    days_stuck = ctx.get("days_stuck", 14)
    subject = f"Filing stuck at DOB (>{days_stuck} days): {project} — {job}"
    body = (
        _greeting(ctx)
        + f'<p style="margin:0 0 16px;font-size:14px;color:#374151;line-height:1.5;">'
          f'A renewal you filed for <b>{_e(project)}</b> has been waiting on DOB for '
          f'<b>{_e(days_stuck)} days</b> — longer than the typical 5–10 business '
          f'day processing window. The LeveLog agent has done its part; this '
          f'delay is on DOB\'s side.'
          f'</p>'
        + _common_details_block(ctx)
        + '<p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">'
          'Recommended action: log into DOB NOW directly and check the filing '
          'status. If DOB is requesting additional information, respond '
          'through their portal.'
          '</p>'
    )
    html = _card(
        header_color="#f59e0b",
        header_emoji="⏳",
        header_title="Filing Stuck at DOB",
        header_subtitle=f"{days_stuck} days awaiting approval",
        body_html=body,
        action_label="Open Filing Status",
        action_url=ctx.get("action_link") or "#",
    )
    text = (
        f"Hi {ctx.get('recipient_name') or 'there'},\n\n"
        f"A renewal you filed for {project} has been waiting on DOB for "
        f"{days_stuck} days — longer than the typical 5-10 business day "
        f"processing window.\n\n"
        f"Project: {project}\n"
        f"Address: {ctx.get('project_address') or '—'}\n"
        f"Job Number: {job}\n\n"
        f"Recommended action: log into DOB NOW directly and check the filing "
        f"status.\n\n"
        f"Open filing status: {ctx.get('action_link') or '(no link)'}\n\n"
        f"— LeveLog Compliance"
    )
    return subject, html, text


def render_completed(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    project = ctx.get("project_name") or "—"
    job = ctx.get("permit_job_number") or "—"
    new_exp = ctx.get("new_expiration") or "—"
    subject = f"Renewed: {project} — {job} now expires {new_exp}"
    body = (
        _greeting(ctx)
        + f'<div style="background:#ecfdf5;border:1px solid #a7f3d0;'
          f'border-radius:6px;padding:12px 16px;margin-bottom:16px;">'
          f'<p style="margin:0;font-size:14px;color:#065f46;font-weight:600;">'
          f'✅ Renewal confirmed by DOB.'
          f'</p>'
          f'<p style="margin:6px 0 0;font-size:13px;color:#047857;line-height:1.5;">'
          f'New expiration: <b>{_e(new_exp)}</b>. No further action required.'
          f'</p>'
          f'</div>'
        + _common_details_block(ctx)
        + f'<p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">'
          f'The permit record has been updated automatically. You\'ll get '
          f'another reminder roughly 30 days before the next renewal window.'
          f'</p>'
    )
    html = _card(
        header_color="#10b981",
        header_emoji="✅",
        header_title="Permit Renewed",
        header_subtitle=f"New expiration: {new_exp}",
        body_html=body,
        action_label="View Permit",
        action_url=ctx.get("action_link") or "#",
    )
    text = (
        f"Hi {ctx.get('recipient_name') or 'there'},\n\n"
        f"Renewal confirmed by DOB.\n\n"
        f"Project: {project}\n"
        f"Address: {ctx.get('project_address') or '—'}\n"
        f"Job Number: {job}\n"
        f"New Expiration: {new_exp}\n\n"
        f"No further action required. The permit record has been updated "
        f"automatically.\n\n"
        f"View permit: {ctx.get('action_link') or '(no link)'}\n\n"
        f"— LeveLog Compliance"
    )
    return subject, html, text


def render_project_daily_report(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    """The daily compliance report NOTIFICATION — not the report itself.

    Deliverability fix: this email used to carry generate_combined_report()'s
    full 680px branded document as its HTML body — a nested-table card shell,
    a letter-spaced wordmark header, one remote <img> plus one outbound link
    per site photo, and a two-line "open in HTML" text stub. Gmail read that
    shape as bulk and filed it under Promotions, so compliance reports were
    only findable by searching. The permit-renewal triggers in this module
    reach the inbox from the same domain and sender, so the template was the
    variable — this makes the daily report structurally identical to them.

    The full document still ships, as a PDF attachment (or, when rendering
    fails, as a link) — which is also what moves the branded layout, the
    remote images, and the per-photo links out of the message body.
    """
    project = ctx.get("project_name") or "—"
    date = ctx.get("report_date") or "—"
    logs = int(ctx.get("logbook_count") or 0)
    workers = int(ctx.get("worker_count") or 0)
    attached = bool(ctx.get("attached"))
    link = ctx.get("action_link") or "#"

    # Subject is deliberately unchanged from the pre-fix scheduler: it already
    # read transactional, and churning it would reset sender reputation.
    subject = f"Daily Report - {project} - {date}"

    def _plural(n: int, word: str) -> str:
        return f"{n} {word}" if n == 1 else f"{n} {word}s"

    summary = (
        f"{_plural(logs, 'compliance log')} and "
        f"{_plural(workers, 'worker check-in')} recorded."
    )
    # NO PERMIT-EXPIRY LINE. This template used to carry "N permits on
    # this project expire within 30 days", counted from permit_renewals
    # rows — which are keyed on a dob_logs _id rather than a permit
    # identity, so one permit produced many rows and the count
    # multiplied with them. A customer's report asserted "3 permits
    # expiring" off three rows for one permit, each carrying a null
    # job_number.
    #
    # It is not replaced with a zero. Zero is also an assertion, and we
    # cannot make it — we do not know how many permits are expiring,
    # only that the number we were printing was not it.
    #
    # This renderer must not read `expiring_permits` from ctx at all, so
    # a caller that still passes the key cannot resurrect the claim.
    # test_daily_report_no_permit_claim pins the absence of the STRINGS,
    # not the variable, so a re-add fails CI in any spelling.
    #
    # See docs/audits/permit-expiry-claim-2026-08-27.md.

    delivery_html = (
        "The full report is attached as a PDF."
        if attached else
        "The full report is available in LeveLog."
    )

    details = (
        _ROW_OPEN
        + _detail_row("Project", project)
        + _detail_row("Address", ctx.get("project_address") or "—")
        + _detail_row("Date", date)
        + _detail_row("Compliance logs", str(logs))
        + _detail_row("Worker check-ins", str(workers))
        + _ROW_CLOSE
    )

    body = (
        _greeting(ctx)
        + f'<p style="margin:0 0 16px;font-size:14px;color:#374151;line-height:1.5;">'
          f'Daily report for <b>{_e(project)}</b> on <b>{_e(date)}</b>. {summary}'
          f'</p>'
        + details
        + f'<p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">'
          f'{delivery_html}'
          f'</p>'
    )

    html = _card(
        header_color="#0A1929",
        header_emoji="📋",
        header_title="Daily Construction Report",
        header_subtitle=f"{project} — {date}",
        body_html=body,
        # NO CALL TO ACTION. This template's recipients come from
        # project.report_email_list — an arbitrary list an admin types, never
        # derived from user accounts (server.py update_report_settings). An
        # investor or a bank on that list has no login, so "View in LeveLog"
        # sends them to a wall. Nothing in this path looks a recipient up in
        # `users`, so the system cannot tell them apart, and a per-recipient
        # lookup is not worth adding to keep a button.
        #
        # What they actually need is attached: the PDF rides on the same email.
    )

    text = (
        f"Hi {ctx.get('recipient_name') or 'there'},\n\n"
        f"Daily report for {project} on {date}.\n\n"
        f"{summary}\n"
        + f"\n"
        f"Project: {project}\n"
        f"Address: {ctx.get('project_address') or '—'}\n"
        f"Date: {date}\n"
        f"Compliance logs: {logs}\n"
        f"Worker check-ins: {workers}\n"
        + f"\n"
        f"{'The full report is attached as a PDF.' if attached else 'The full report is available in LeveLog.'}\n"
        f"— LeveLog Compliance"
    )
    return subject, html, text


def render_project_progress_report(ctx: Dict[str, Any]) -> Tuple[str, str, str]:
    """A progress report (lib/progress_report.py) by email: the short message
    -- the same lines the WhatsApp one carries -- and the PDF attached (or,
    when it is too large, the no-login link). Same shape as the daily report
    notification, so it reaches the inbox the same way."""
    title = ctx.get("title") or "Progress report"
    lines = [str(x) for x in ctx.get("lines") or [] if str(x).strip()]
    attached = bool(ctx.get("attached"))
    link = ctx.get("link") or ""
    subject = title
    body = (
        _greeting(ctx)
        + "".join(f'<p style="margin:0 0 6px;font-size:14px;color:#374151;line-height:1.5;">'
                  f'{escape(l)}</p>' for l in lines)
        + (f'<p style="margin:16px 0 0;font-size:13px;color:#6b7280;line-height:1.5;">'
           + ("The full report is attached as a PDF." if attached else
              (f'Full report (PDF): <a href="{escape(link)}">{escape(link)}</a>' if link
               else "The full report is in LeveLog under Project → Reports."))
           + '</p>')
    )
    # Its recipients are the job's admins and PMs (users): the button opens
    # the report -- its no-login link, else the job's Reports in the app.
    url = link or ctx.get("action_link") or ""
    html = _card(header_color="#1F3A5F", header_emoji="📊", header_title="Construction Progress Report",
                 header_subtitle=title, body_html=body,
                 action_label="Open the report" if url else "", action_url=url)
    text = (f"Hi {ctx.get('recipient_name') or 'there'},\n\n" + "\n".join(lines) + "\n\n"
            + ("The full report is attached as a PDF." if attached else
               (f"Full report (PDF): {link}" if link else "The full report is in LeveLog under Project → Reports."))
            + "\n\n— LeveLog")
    return subject, html, text


# ── Trigger registry ───────────────────────────────────────────────

TRIGGER_RENDERERS = {
    "renewal_t_minus_30":  render_t_minus_30,
    "renewal_t_minus_14":  render_t_minus_14,
    "renewal_t_minus_7":   render_t_minus_7,
    "filing_stuck":        render_stuck,
    "renewal_completed":   render_completed,
    "project_daily_report": render_project_daily_report,
    "project_progress_report": render_project_progress_report,
}

VALID_TRIGGER_TYPES = frozenset(TRIGGER_RENDERERS.keys())


def render_for_trigger(trigger_type: str, context: Dict[str, Any]) -> Tuple[str, str, str]:
    """Dispatch entry point. Raises KeyError on unknown trigger_type
    so a typo'd caller gets a loud failure rather than silent skip."""
    return TRIGGER_RENDERERS[trigger_type](context)
