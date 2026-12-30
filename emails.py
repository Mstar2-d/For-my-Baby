"""Designs the HTML and plain-text emails for For My Baby.

Every builder returns {"subject": ..., "html": ..., "text": ...} (or None when
there is nothing worth emailing, such as an edit that changed nothing).

Built with email-safe markup: table layouts, inline styles, solid background
fallbacks for gradients, no external images or fonts required, plus a
plain-text version for clients that prefer text.
"""
import html
import os
from datetime import datetime
from zoneinfo import ZoneInfo

SERIF = "Georgia, 'Times New Roman', Times, serif"
SANS = "'Helvetica Neue', Arial, Helvetica, sans-serif"

ROSE = "#c9376b"
DEEP_PLUM = "#4b1d5f"


def _tz():
    return ZoneInfo(os.environ.get("TIMEZONE", "Asia/Manila").strip() or "Asia/Manila")


def _tz_label():
    name = os.environ.get("TIMEZONE", "Asia/Manila").strip() or "Asia/Manila"
    return "Philippine time" if name == "Asia/Manila" else f"{name} time"


def now_label():
    """e.g. 'Wednesday, December 30, 2026 · 4:35 PM (Philippine time)' — Windows-safe."""
    d = datetime.now(_tz())
    hour = (d.hour % 12) or 12
    ampm = "AM" if d.hour < 12 else "PM"
    clock = f"{hour}:{d.minute:02d} {ampm}"
    return f"{d.strftime('%A, %B')} {d.day}, {d.year} · {clock} ({_tz_label()})"


def e(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _lines(text):
    clean = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "<br>\n".join(e(line) for line in clean.split("\n"))


def _excerpt(text, limit):
    """Returns (excerpt_text, was_cut) trimmed cleanly at a word boundary."""
    clean = (text or "").strip()
    if len(clean) <= limit:
        return clean, False
    cut = clean[:limit]
    space = cut.rfind(" ")
    if space >= int(limit * 0.6):
        cut = cut[:space]
    return cut.rstrip(" ,.;:—-") + "…", True


def _one_line(text, limit):
    flat = " ".join((text or "").split())
    return _excerpt(flat, limit)[0]


def _pill(text, bg, fg):
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td bgcolor="{bg}" style="border-radius:999px;padding:6px 13px;'
        f"font-family:{SANS};font-size:11px;font-weight:bold;letter-spacing:1.3px;"
        f'line-height:1;color:{fg};text-transform:uppercase;">{e(text)}</td></tr></table>'
    )


def _details_table(rows):
    """rows: list of (label, plain_text_value)."""
    body_rows = []
    total = len(rows)
    for idx, (label, value) in enumerate(rows):
        border = "border-bottom:1px solid #f3e2eb;" if idx < total - 1 else ""
        bg = "#fdf5f8" if idx % 2 == 0 else "#ffffff"
        body_rows.append(
            f'<tr>'
            f'<td valign="top" bgcolor="{bg}" style="width:37%;padding:11px 12px 11px 15px;{border}'
            f'font-family:{SANS};font-size:11px;font-weight:bold;letter-spacing:.6px;'
            f'line-height:1.4;color:#8a6579;text-transform:uppercase;">{e(label)}</td>'
            f'<td valign="top" bgcolor="{bg}" style="padding:11px 15px 11px 6px;{border}'
            f'font-family:{SANS};font-size:14px;line-height:1.5;color:#2f1d2c;">{_lines(value)}</td>'
            f'</tr>'
        )
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;border:1px solid #f0dce6;border-radius:12px;border-collapse:separate;'
        'border-spacing:0;overflow:hidden;background-color:#ffffff;">'
        + "".join(body_rows)
        + "</table>"
    )


def _section_label(text):
    return (
        f'<p style="margin:0 0 8px 0;font-family:{SANS};font-size:11px;font-weight:bold;'
        f'letter-spacing:1.4px;text-transform:uppercase;color:#a06b83;">{e(text)}</p>'
    )


def _spacer(height):
    return f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%"><tr><td height="{height}" style="height:{height}px;line-height:{height}px;font-size:1px;">&nbsp;</td></tr></table>'


def _button(url, label, bg=ROSE, bg2="#e05685"):
    safe_url = e(url)
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="margin:0 auto;">'
        '<tr>'
        f'<td align="center" bgcolor="{bg}" style="border-radius:999px;background-color:{bg};'
        f'background-image:linear-gradient(135deg,{bg},{bg2});mso-padding-alt:15px 34px;">'
        f'<a href="{safe_url}" target="_blank" style="display:inline-block;padding:15px 34px;'
        f"font-family:{SANS};font-size:15px;font-weight:bold;line-height:1.2;color:#ffffff;"
        f'text-decoration:none;border-radius:999px;">{e(label)}</a>'
        '</td></tr></table>'
        + _spacer(14)
        + f'<p style="margin:0;font-family:{SANS};font-size:12px;line-height:1.5;color:#937789;text-align:center;">'
          f'Or copy this link into your browser:<br>'
          f'<a href="{safe_url}" target="_blank" style="color:#b03064;text-decoration:underline;word-break:break-all;">{safe_url}</a></p>'
    )


def _shell(preheader, hero_title, hero_sub, emblem, theme, inner_html, footer_note, reply_to_name=None):
    """Wraps body content in the shared For My Baby card."""
    if theme == "gold":
        grad = "linear-gradient(135deg,#3f1659 0%,#962363 52%,#c9663b 100%)"
        hero_bg = "#4d1a63"
        ring_color = "#f5c97b"
    elif theme == "blue":
        grad = "linear-gradient(135deg,#2a1b57 0%,#553284 55%,#9d3d78 100%)"
        hero_bg = "#352064"
        ring_color = "#d9b8ff"
    else:
        grad = "linear-gradient(135deg,#3b175c 0%,#8a285c 56%,#d6507d 100%)"
        hero_bg = "#5b2058"
        ring_color = "#ffb3c9"

    padding_pre = "&#8204;&zwnj;" * 90
    safe_url_note = footer_note

    reply_block = ""
    if reply_to_name:
        reply_block = (
            f'<p style="margin:10px 0 0 0;font-family:{SANS};font-size:12px;line-height:1.6;color:#8a7280;">'
            f'Want to answer by email? Just press <b>Reply</b> in your email app — your message goes'
            f' straight to <b>{e(reply_to_name)}</b>.</p>'
        )

    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{e(hero_title)}</title>
<style type="text/css">
  :root {{ color-scheme: light; }}
  body, table, td, a {{ -webkit-text-size-adjust:100%; -ms-text-size-adjust:100%; }}
  table, td {{ mso-table-lspace:0pt; mso-table-rspace:0pt; }}
  body {{ margin:0 !important; padding:0 !important; width:100% !important; }}
  @media screen and (max-width:620px) {{
    .fmb-outer {{ padding:14px 8px !important; }}
    .fmb-pad {{ padding-left:18px !important; padding-right:18px !important; }}
    .fmb-hero-title {{ font-size:24px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background-color:#f6ebf1;">
<div style="display:none;font-size:1px;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;mso-hide:all;color:#f6ebf1;">
  {e(preheader)} {padding_pre}
</div>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" bgcolor="#f6ebf1" style="background-color:#f6ebf1;width:100%;">
<tr>
<td align="center" class="fmb-outer" style="padding:28px 14px;">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="width:100%;max-width:600px;">
    <tr>
      <td style="border-radius:22px;overflow:hidden;border:1px solid #ecd3df;background-color:#ffffff;box-shadow:0 12px 30px rgba(80,20,55,0.10);">
        <!-- Hero banner -->
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="width:100%;">
          <tr>
            <td align="center" bgcolor="{hero_bg}" class="fmb-pad" style="background-color:{hero_bg};background-image:{grad};padding:24px 28px 28px 28px;">
              <p style="margin:0;font-family:{SANS};font-size:11px;font-weight:bold;letter-spacing:3px;text-transform:uppercase;color:#ffd8e6;">
                For My Baby &nbsp;&#10084;
              </p>
              {_spacer(16)}
              <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="margin:0 auto 14px auto;">
                <tr>
                  <td align="center" width="74" height="74" bgcolor="#ffffff" style="width:74px;height:74px;border-radius:50%;background-color:#ffffff;border:4px solid {ring_color};font-size:34px;line-height:74px;text-align:center;">
                    {emblem}
                  </td>
                </tr>
              </table>
              <h1 class="fmb-hero-title" style="margin:0;font-family:{SERIF};font-size:28px;font-weight:bold;line-height:1.25;color:#ffffff;">
                {e(hero_title)}
              </h1>
              {_spacer(8)}
              <p style="margin:0;font-family:{SANS};font-size:14px;line-height:1.55;color:#ffe3ee;">
                {e(hero_sub)}
              </p>
            </td>
          </tr>
        </table>

        <!-- Body -->
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" bgcolor="#ffffff" style="width:100%;background-color:#ffffff;">
          <tr>
            <td class="fmb-pad" style="padding:26px 28px 28px 28px;">
              {inner_html}
            </td>
          </tr>
        </table>
      </td>
    </tr>

    <!-- Footer -->
    <tr>
      <td align="center" style="padding:20px 22px 8px 22px;">
        <p style="margin:0;font-family:{SERIF};font-size:16px;letter-spacing:2px;color:#c34b78;">&#10084; &nbsp; &#10084; &nbsp; &#10084;</p>
        {_spacer(6)}
        <p style="margin:0;font-family:{SANS};font-size:12px;font-weight:bold;color:#6d4c61;">Sent with love from your For My Baby site</p>
        <p style="margin:6px 0 0 0;font-family:{SANS};font-size:11px;line-height:1.6;color:#96798a;">{safe_url_note}</p>
        {reply_block}
      </td>
    </tr>
  </table>
</td>
</tr>
</table>
</body>
</html>"""


def _text_wrap(heading, lines, url, reply_to_name=None):
    rule = "-" * 46
    parts = [heading, rule, "", *lines, "", f"Open on our site: {url}", "", rule]
    parts.append("Sent with love from your For My Baby site.")
    if reply_to_name:
        parts.append(f"Reply to this email to send a message straight to {reply_to_name}.")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 1. New letter (Maryan -> Mariah)
# ---------------------------------------------------------------------------

def build_letter(body, letter_date, sender_name, recipient_name, sent_label, open_url):
    preview = _one_line(body, 42)
    subject = f"💌 Letter from {sender_name} — {preview}" if preview else f"💌 A new letter from {sender_name}"
    preheader = f"Hi {recipient_name}, {sender_name} sent you a new letter: {_one_line(body, 85)}"

    excerpt, cut = _excerpt(body, 2800)
    words = len((body or "").split())

    paper = (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;background-color:#fffaf4;border:1px solid #efd7c8;border-left:5px solid #d44f7c;'
        'border-radius:12px;">'
        '<tr><td style="padding:22px 22px 18px 22px;">'
        f'<p style="margin:0 0 4px 0;font-family:{SANS};font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#a57c86;">{e(letter_date)}</p>'
        f'<p style="margin:10px 0 14px 0;font-family:{SERIF};font-style:italic;font-size:19px;color:#9b2c5c;">Dear {e(recipient_name)},</p>'
        f'<div style="font-family:{SERIF};font-size:16px;line-height:1.8;color:#35262b;">{_lines(excerpt)}</div>'
        f'{_spacer(18)}'
        f'<p style="margin:0;font-family:{SERIF};font-style:italic;font-size:17px;color:#8e2a5b;">Forever yours,</p>'
        f'<p style="margin:4px 0 0 0;font-family:{SERIF};font-size:20px;font-weight:bold;color:#8e2a5b;">{e(sender_name)} &nbsp;&#10084;</p>'
    )
    if cut:
        paper += (
            f'<p style="margin:16px 0 0 0;font-family:{SANS};font-size:12px;color:#8a7280;">'
            f'…your letter continues on the site. Tap the button below to read the rest.</p>'
        )
    paper += "</td></tr></table>"

    details = _details_table([
        ("From", sender_name),
        ("To", recipient_name),
        ("Sent", sent_label),
        ("Length", f"{words:,} {'word' if words == 1 else 'words'}"),
    ])

    inner = (
        paper
        + _spacer(22)
        + _section_label("Letter details")
        + details
        + _spacer(24)
        + _button(open_url, "Read & reply on our site →")
    )

    html_body = _shell(
        preheader=preheader,
        hero_title="A new letter for you",
        hero_sub=f"Hi {recipient_name}, {sender_name} just sealed a letter for you.",
        emblem="&#128140;",
        theme="rose",
        inner_html=inner,
        footer_note="You’re getting this email because you’re signed up to receive new letters from your partner.",
        reply_to_name=sender_name,
    )
    text_body = _text_wrap(
        f"NEW LETTER FROM {sender_name.upper()}",
        [
            f"Hi {recipient_name},",
            "",
            "Your letter is ready — here it is, along with the details:",
            "",
            f"From: {sender_name}",
            f"To: {recipient_name}",
            f"Sent: {sent_label}",
            f"Words: {words}",
            "",
            f"Dear {recipient_name},",
            "",
            excerpt + (" [continues on the site]" if cut else ""),
            "",
            f"Forever yours, {sender_name}",
        ],
        open_url,
        reply_to_name=sender_name,
    )
    return {"subject": subject, "html": html_body, "text": text_body}


# ---------------------------------------------------------------------------
# 2. New reply (Mariah -> Maryan)
# ---------------------------------------------------------------------------

def build_reply(reply_body, reply_number, letter_excerpt, letter_date, sender_name, recipient_name, sent_label, open_url):
    preview = _one_line(reply_body, 46)
    subject = f"💬 {sender_name} replied: {preview}"
    preheader = f"{sender_name} wrote back to your letter — {_one_line(reply_body, 90)}"

    quote_box = (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;background-color:#f9eff4;border:1px solid #f0d5e2;border-radius:12px;">'
        '<tr><td style="padding:14px 18px;">'
        f'<p style="margin:0 0 6px 0;font-family:{SANS};font-size:10px;font-weight:bold;letter-spacing:1.2px;text-transform:uppercase;color:#a4527b;">Replying to your letter · {e(letter_date)}</p>'
        f'<p style="margin:0;font-family:{SERIF};font-style:italic;font-size:14px;line-height:1.6;color:#6d4a5d;">“{_lines(letter_excerpt)}”</p>'
        '</td></tr></table>'
    )

    paper = (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;background-color:#fffaf4;border:1px solid #efd7c8;border-left:5px solid #c9376b;border-radius:12px;">'
        '<tr><td style="padding:20px 22px 20px 22px;">'
        f'<div style="font-family:{SERIF};font-size:16px;line-height:1.8;color:#35262b;">{_lines(reply_body)}</div>'
        f'{_spacer(14)}'
        f'<p style="margin:0;font-family:{SERIF};font-style:italic;font-size:17px;color:#8e2a5b;">— {e(sender_name)}</p>'
        '</td></tr></table>'
    )

    details = _details_table([
        ("From", sender_name),
        ("To", recipient_name),
        ("Sent", sent_label),
        ("Reply on this letter", f"#{reply_number} (see all replies on the site)"),
    ])

    inner = (
        quote_box
        + _spacer(16)
        + _section_label(f"{sender_name}'s reply")
        + paper
        + _spacer(22)
        + _section_label("Reply details")
        + details
        + _spacer(24)
        + _button(open_url, "Read the reply on our site →")
    )

    html_body = _shell(
        preheader=preheader,
        hero_title=f"{sender_name} replied to you",
        hero_sub=f"Hi {recipient_name}, there’s a new reply waiting on your letter.",
        emblem="&#128172;",
        theme="rose",
        inner_html=inner,
        footer_note="You’re getting this email because your partner replied to one of your letters.",
        reply_to_name=sender_name,
    )
    text_body = _text_wrap(
        f"NEW REPLY FROM {sender_name.upper()}",
        [
            f"Hi {recipient_name},",
            "",
            f"{sender_name} replied to your letter ({letter_date}):",
            f"\"{letter_excerpt}\"",
            "",
            f"{sender_name}'s reply:",
            reply_body,
            "",
            f"From: {sender_name}",
            f"Sent: {sent_label}",
            f"Reply number on this letter: #{reply_number}",
        ],
        open_url,
        reply_to_name=sender_name,
    )
    return {"subject": subject, "html": html_body, "text": text_body}


# ---------------------------------------------------------------------------
# 3. Schedule changes (add / edit / delete) -> the other person
# ---------------------------------------------------------------------------

def _details_days(details):
    return details.get("days_label") or details.get("day_name") or "—"


def _details_room(details):
    return (details.get("room") or "").strip() or "No room listed"


def _changes_between(before, after):
    fields = [
        ("Subject", "subject"),
        ("Whose class", "owner"),
        ("Day(s)", "__days"),
        ("Time", "time_label"),
        ("Room", "__room"),
    ]
    changes = []
    for label, key in fields:
        if key == "__days":
            b = _details_days(before)
            a = _details_days(after)
        elif key == "__room":
            b = (before.get("room") or "").strip()
            a = (after.get("room") or "").strip()
        else:
            b = before.get(key, "") or ""
            a = after.get(key, "") or ""
        if b != a:
            changes.append((label, b or "—", a or "None"))
    return changes


def _changes_table(changes):
    rows = [
        '<tr>'
        f'<td bgcolor="#fff4e2" style="padding:10px 14px;font-family:{SANS};font-size:11px;font-weight:bold;'
        'letter-spacing:1.2px;text-transform:uppercase;color:#99600a;border-bottom:1px solid #f5e2c4;">'
        'What changed (before → after)</td></tr>'
    ]
    for label, b, a in changes:
        rows.append(
            f'<tr><td style="padding:12px 14px 14px 14px;border-bottom:1px solid #f6e8d4;background-color:#ffffff;">'
            f'<p style="margin:0 0 8px 0;font-family:{SANS};font-size:12px;font-weight:bold;color:#5c4a32;">{e(label)}</p>'
            '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="width:100%;">'
            '<tr>'
            '<td width="50%" valign="top" style="padding-right:5px;">'
            '<div style="background-color:#fdeef1;border-radius:8px;padding:8px 10px;">'
            f'<span style="display:block;font-family:{SANS};font-size:9px;font-weight:bold;letter-spacing:1px;color:#b0707f;">BEFORE</span>'
            f'<span style="display:block;font-family:{SANS};font-size:14px;line-height:1.35;color:#8f5b68;text-decoration:line-through;">{e(b)}</span>'
            '</div></td>'
            '<td width="50%" valign="top" style="padding-left:5px;">'
            '<div style="background-color:#e8f7ee;border-radius:8px;padding:8px 10px;">'
            f'<span style="display:block;font-family:{SANS};font-size:9px;font-weight:bold;letter-spacing:1px;color:#4b8f66;">AFTER</span>'
            f'<span style="display:block;font-family:{SANS};font-size:14px;font-weight:bold;line-height:1.35;color:#1f6e44;">{e(a)}</span>'
            '</div></td>'
            '</tr></table></td></tr>'
        )
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;border:1px solid #f2d9b5;border-radius:12px;border-collapse:separate;'
        'border-spacing:0;overflow:hidden;background-color:#ffffff;">'
        + "".join(rows)
        + "</table>"
    )


def build_schedule(action, actor_name, recipient_name, details, sent_label, open_url, before=None):
    subject_name = details.get("subject", "")
    days_text = _details_days(details)
    time_text = details.get("time_label", "")
    room_text = _details_room(details)
    owner = details.get("owner", "")

    if action == "add":
        subj = f"🗓️ New class added: {subject_name}"
        hero_title = "New class on the schedule"
        hero_sub = f"Hi {recipient_name}, {actor_name} added a class to your shared schedule."
        pill_html = _pill("Class added", "#e6f6ed", "#1e7a4c")
        rows = [
            ("Subject", subject_name),
            ("Whose class", owner),
            ("Day(s)", days_text),
            ("Time", time_text),
            ("Room", room_text),
            ("Added by", actor_name),
            ("When", sent_label),
        ]
        middle = _details_table(rows)
        btn_label = "Open our schedule →"
        note = ""
        text_lines = [
            f"{actor_name} added a class to the schedule.",
            "",
            f"Subject: {subject_name}",
            f"Whose class: {owner}",
            f"Day(s): {days_text}",
            f"Time: {time_text}",
            f"Room: {room_text}",
            f"Added by: {actor_name}",
            f"When: {sent_label}",
        ]
        tag_theme = "blue"
        reason = f"You’re getting this email because {actor_name} added a class to your shared schedule."

    elif action == "edit":
        changes = _changes_between(before or {}, details)
        if not changes:
            return None
        subj = f"🗓️ Class updated: {subject_name}"
        hero_title = "Schedule change"
        hero_sub = f"Hi {recipient_name}, {actor_name} updated a class on your shared schedule."
        pill_html = _pill("Class updated", "#fff3dc", "#99600a")
        now_rows = [
            ("Subject", subject_name),
            ("Whose class", owner),
            ("Day(s)", days_text),
            ("Time", time_text),
            ("Room", room_text),
            ("Updated by", actor_name),
            ("When", sent_label),
        ]
        middle = _changes_table(changes) + _spacer(18) + _section_label("Full details now") + _details_table(now_rows)
        btn_label = "View updated schedule →"
        note = ""
        text_lines = [
            f"{actor_name} updated a class on the schedule.",
            "",
            "What changed:",
            *[f"  - {lbl}: {b}  ->  {a}" for lbl, b, a in changes],
            "",
            f"Now: {subject_name} ({owner}) · {days_text} · {time_text} · {room_text}",
            f"Updated by: {actor_name}",
            f"When: {sent_label}",
        ]
        tag_theme = "blue"
        reason = f"You’re getting this email because {actor_name} changed a class on your shared schedule."

    elif action == "delete":
        subj = f"🗓️ Class removed: {subject_name}"
        hero_title = "A class was removed"
        hero_sub = f"Hi {recipient_name}, {actor_name} removed a class from your shared schedule."
        pill_html = _pill("Class removed", "#fdecef", "#b32746")
        rows = [
            ("Subject removed", subject_name),
            ("Whose schedule", owner),
            ("Day", days_text),
            ("Time", time_text),
            ("Room", room_text),
            ("Removed by", actor_name),
            ("When", sent_label),
        ]
        middle = _details_table(rows)
        btn_label = "Check our schedule →"
        note = (
            f'<p style="margin:14px 0 0 0;font-family:{SANS};font-size:12px;line-height:1.55;color:#8a7280;">'
            f'Only the class listed above was removed. Your other classes are unchanged.</p>'
        )
        text_lines = [
            f"{actor_name} removed a class from the schedule.",
            "",
            f"Subject removed: {subject_name}",
            f"Whose schedule: {owner}",
            f"Day: {days_text}",
            f"Time: {time_text}",
            f"Room: {room_text}",
            f"Removed by: {actor_name}",
            f"When: {sent_label}",
            "",
            "Only this class slot was removed; your other classes are unchanged.",
        ]
        tag_theme = "blue"
        reason = f"You’re getting this email because {actor_name} removed a class from your shared schedule."
    else:
        raise ValueError(f"Unknown schedule action: {action}")

    inner = (
        pill_html
        + _spacer(16)
        + middle
        + note
        + _spacer(24)
        + _button(open_url, btn_label, bg="#7b2c83", bg2="#c9376b")
    )

    html_body = _shell(
        preheader=f"{actor_name}: {subject_name} · {days_text} · {time_text}",
        hero_title=hero_title,
        hero_sub=hero_sub,
        emblem="&#128197;",
        theme=tag_theme,
        inner_html=inner,
        footer_note=reason,
        reply_to_name=actor_name,
    )
    text_body = _text_wrap(subj, text_lines, open_url, reply_to_name=actor_name)
    return {"subject": subj, "html": html_body, "text": text_body}


# ---------------------------------------------------------------------------
# 4. Monthsary / Anniversary -> BOTH Maryan and Mariah
# ---------------------------------------------------------------------------

def build_monthsary(kind, milestone_sub, days_text, since_label, next_label, recipient_name, partner_name, open_url, sent_label, preview=False):
    is_year = kind == "anniversary"
    occasion_word = "Anniversary" if is_year else "Monthsary"
    icon = "🎉" if is_year else "💖"
    milestone_clean = (milestone_sub or "Another chapter together").strip()

    subj = f"{icon} Happy {occasion_word}, {recipient_name} — {milestone_clean}"
    if preview:
        subj = f"[Test] {subj}"

    if is_year:
        message = (
            f"Today marks {milestone_clean} — through every season, every ordinary day, and every "
            f"little adventure, you and {partner_name} have built a love that’s truly yours. "
            f"Happy anniversary, {recipient_name} — here’s to another year of choosing each other."
        )
    else:
        message = (
            f"Today is a little celebration of {milestone_clean} with {partner_name} — of shared mornings, "
            f"small surprises, inside jokes, and memories that belong only to the two of you. "
            f"Treasure how far you’ve come today, {recipient_name}, and all the chapters still ahead."
        )

    milestone_card = (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;background-color:#fdf2f7;border:1px solid #f3d0e0;border-radius:16px;">'
        '<tr><td align="center" style="padding:22px 18px;">'
        f'<p style="margin:0;font-family:{SANS};font-size:11px;font-weight:bold;letter-spacing:2px;text-transform:uppercase;color:#b05078;">{e(occasion_word)} milestone</p>'
        f'<p style="margin:8px 0 6px 0;font-family:{SERIF};font-size:30px;font-weight:bold;line-height:1.2;color:#b82962;">{e(milestone_clean)}</p>'
        f'<p style="margin:0;font-family:{SERIF};font-style:italic;font-size:15px;color:#8a5570;">Together since {e(since_label)}</p>'
        '</td></tr></table>'
    )

    note_card = (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="width:100%;background-color:#fffaf4;border:1px solid #efd7c8;border-radius:12px;">'
        '<tr><td style="padding:20px 22px;">'
        f'<p style="margin:0 0 10px 0;font-family:{SERIF};font-style:italic;font-size:18px;color:#9b2c5c;">Dearest {e(recipient_name)},</p>'
        f'<p style="margin:0;font-family:{SERIF};font-size:16px;line-height:1.8;color:#35262b;">{e(message)}</p>'
        f'<p style="margin:14px 0 0 0;font-family:{SERIF};font-style:italic;font-size:17px;color:#8e2a5b;">With all our love &#10084;</p>'
        '</td></tr></table>'
    )

    details = _details_table([
        ("Occasion", f"Happy {occasion_word}!"),
        ("Milestone", milestone_clean),
        ("Days together", f"{days_text} days"),
        ("Started", since_label),
        ("Coming next", next_label),
        ("Date", sent_label),
    ])

    inner = (
        milestone_card
        + _spacer(18)
        + note_card
        + _spacer(22)
        + _section_label("Milestone details")
        + details
        + _spacer(24)
        + _button(open_url, "Open our dashboard →", bg="#b82962", bg2="#d9823b")
    )

    html_body = _shell(
        preheader=f"Happy {occasion_word}, {recipient_name}! {milestone_clean} — {days_text} days together.",
        hero_title=f"Happy {occasion_word}!" + (" ✨" if not is_year else " 🥂"),
        hero_sub=f"{milestone_clean} with {partner_name} — today is all about the two of you.",
        emblem="&#128157;" if not is_year else "&#127880;",
        theme="gold",
        inner_html=inner,
        footer_note="Both of you receive this email on your monthsary or anniversary so neither of you misses the day."
                    + (" (This is a test preview.)" if preview else ""),
        reply_to_name=None,
    )
    text_body = _text_wrap(
        f"HAPPY {occasion_word.upper()} — {milestone_clean.upper()}",
        [
            f"Dearest {recipient_name},",
            "",
            message,
            "",
            f"Milestone: {milestone_clean}",
            f"Days together: {days_text} days",
            f"Together since: {since_label}",
            f"Coming next: {next_label}",
            f"Date: {sent_label}",
        ]
        + (["", "(This is a test preview email.)"] if preview else []),
        open_url,
    )
    return {"subject": subj, "html": html_body, "text": text_body}
