from __future__ import annotations

import argparse
import io
import os
from dataclasses import dataclass
from typing import Iterable, List, Optional

import qrcode
from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


@dataclass(frozen=True)
class Exercise:
    name: str
    sets_reps: str
    rest: str
    cues: str
    gif_url: str
    alternative_name: str
    alternative_gif_url: str


@dataclass(frozen=True)
class DayPlan:
    title: str
    note: str
    exercises: List[Exercise]


def _ensure_parent_dir(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)


def _make_qr(url: str, box_size: int = 4, border: int = 2) -> PILImage.Image:
    qr = qrcode.QRCode(box_size=box_size, border=border)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    # qrcode may return a PilImage wrapper
    return img.convert("RGB")  # type: ignore[no-any-return]


def _pil_to_rl_image(img: PILImage.Image, width: float, height: float) -> Image:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    rl_img = Image(buf, width=width, height=height)
    rl_img.hAlign = "CENTER"
    return rl_img


def _load_font(size: int) -> ImageFont.ImageFont:
    # Pillow default bitmap font is always available.
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except Exception:
        return ImageFont.load_default()


def _truncate(s: str, max_len: int) -> str:
    s = " ".join(s.split())
    if len(s) <= max_len:
        return s
    return s[: max_len - 1].rstrip() + "…"


def _draw_stick_figure(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: int = 1) -> None:
    # Very simple stick figure.
    head_r = 10 * scale
    draw.ellipse((cx - head_r, cy - 40 * scale - head_r, cx + head_r, cy - 40 * scale + head_r), outline="black", width=2)
    draw.line((cx, cy - 30 * scale, cx, cy + 20 * scale), fill="black", width=2)  # torso
    draw.line((cx, cy - 10 * scale, cx - 18 * scale, cy + 10 * scale), fill="black", width=2)  # left arm
    draw.line((cx, cy - 10 * scale, cx + 18 * scale, cy + 10 * scale), fill="black", width=2)  # right arm
    draw.line((cx, cy + 20 * scale, cx - 16 * scale, cy + 50 * scale), fill="black", width=2)  # left leg
    draw.line((cx, cy + 20 * scale, cx + 16 * scale, cy + 50 * scale), fill="black", width=2)  # right leg


def _make_exercise_illustration(title: str, w: int = 320, h: int = 180) -> PILImage.Image:
    """
    Generates a simple (non-photorealistic) illustration so the PDF has a visual per movement
    even when offline. It is intentionally generic.
    """
    img = PILImage.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    font = _load_font(16)
    small = _load_font(13)

    key = title.lower()

    # Frame
    draw.rounded_rectangle((8, 8, w - 8, h - 8), radius=14, outline="#222222", width=2)

    # Label
    draw.text((16, 14), _truncate(title, 28), fill="black", font=font)
    draw.text((16, 36), "Illustration (generic)", fill="#444444", font=small)

    # A few extremely simple pose hints
    if any(k in key for k in ["bench", "incline", "press"]):
        # Bench + bar
        draw.rectangle((40, 120, w - 40, 132), outline="black", width=2)
        _draw_stick_figure(draw, cx=w // 2, cy=105, scale=1)
        draw.line((70, 70, w - 70, 70), fill="black", width=3)  # bar
        draw.rectangle((55, 62, 68, 78), fill="#777777", outline="black")  # plates
        draw.rectangle((w - 68, 62, w - 55, 78), fill="#777777", outline="black")
        draw.text((16, h - 30), "Cue: shoulder blades back/down", fill="#111111", font=small)
    elif any(k in key for k in ["row", "pulldown", "pull-up", "pullup"]):
        # Pulley/Bar + figure
        draw.line((60, 70, w - 60, 70), fill="black", width=3)
        _draw_stick_figure(draw, cx=w // 2, cy=110, scale=1)
        draw.text((16, h - 30), "Cue: pull elbows to ribs", fill="#111111", font=small)
    elif any(k in key for k in ["squat", "leg press"]):
        _draw_stick_figure(draw, cx=w // 2, cy=105, scale=1)
        draw.line((w // 2 - 70, 70, w // 2 + 70, 70), fill="black", width=3)  # bar
        draw.text((16, h - 30), "Cue: brace + knees track toes", fill="#111111", font=small)
    elif any(k in key for k in ["deadlift", "romanian", "rdl"]):
        _draw_stick_figure(draw, cx=w // 2, cy=100, scale=1)
        draw.line((w // 2 - 60, 140, w // 2 + 60, 140), fill="black", width=3)  # bar on floor
        draw.text((16, h - 30), "Cue: hinge, keep lats tight", fill="#111111", font=small)
    elif any(k in key for k in ["curl"]):
        _draw_stick_figure(draw, cx=w // 2, cy=105, scale=1)
        draw.line((w // 2 - 40, 105, w // 2 + 40, 105), fill="#111111", width=3)
        draw.text((16, h - 30), "Cue: elbows stay still", fill="#111111", font=small)
    else:
        _draw_stick_figure(draw, cx=w // 2, cy=105, scale=1)
        draw.text((16, h - 30), "Cue: controlled reps", fill="#111111", font=small)

    return img


def build_ppl_plan() -> List[DayPlan]:
    # GIF sources: MuscleWiki exercise pages (contain short demo media).
    return [
        DayPlan(
            title="Push (Chest / Shoulders / Triceps)",
            note="Warm-up: 5–8 min easy cardio + 2–3 light ramp-up sets on your first press.\n"
            "Working sets: stop ~1–3 reps shy of failure (RIR 1–3) unless noted.",
            exercises=[
                Exercise(
                    name="Barbell Bench Press",
                    sets_reps="3–5 x 5–8",
                    rest="2–3 min",
                    cues="Feet planted, slight arch, touch mid-chest, press up/back.",
                    gif_url="https://musclewiki.com/barbell/male/chest/barbell-bench-press",
                    alternative_name="Dumbbell Bench Press",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/chest/dumbbell-bench-press",
                ),
                Exercise(
                    name="Incline Dumbbell Press",
                    sets_reps="3–4 x 8–12",
                    rest="90–150s",
                    cues="30–45° bench, elbows ~45°, don’t bounce at bottom.",
                    gif_url="https://musclewiki.com/dumbbells/male/chest/incline-dumbbell-bench-press",
                    alternative_name="Incline Machine Press",
                    alternative_gif_url="https://musclewiki.com/machines/male/chest/incline-chest-press-machine",
                ),
                Exercise(
                    name="Overhead Press",
                    sets_reps="3–4 x 6–10",
                    rest="2 min",
                    cues="Glutes tight, ribs down, bar path close to face, lockout overhead.",
                    gif_url="https://musclewiki.com/barbell/male/shoulders/barbell-overhead-press",
                    alternative_name="Seated Dumbbell Shoulder Press",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/shoulders/seated-dumbbell-shoulder-press",
                ),
                Exercise(
                    name="Cable Lateral Raise",
                    sets_reps="3–4 x 12–20",
                    rest="60–90s",
                    cues="Lead with elbows, slight lean, stop before traps take over.",
                    gif_url="https://musclewiki.com/cables/male/shoulders/cable-lateral-raise",
                    alternative_name="Dumbbell Lateral Raise",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/shoulders/dumbbell-lateral-raise",
                ),
                Exercise(
                    name="Triceps Rope Pushdown",
                    sets_reps="3–4 x 10–15",
                    rest="60–90s",
                    cues="Elbows pinned, full extension, control back up.",
                    gif_url="https://musclewiki.com/cables/male/triceps/rope-pushdown",
                    alternative_name="Overhead Cable Triceps Extension",
                    alternative_gif_url="https://musclewiki.com/cables/male/triceps/overhead-tricep-extension",
                ),
                Exercise(
                    name="Dips (lean forward slightly)",
                    sets_reps="2–3 x 6–12",
                    rest="90–150s",
                    cues="Shoulders down, chest proud, go as deep as shoulders tolerate.",
                    gif_url="https://musclewiki.com/bodyweight/male/triceps/dips",
                    alternative_name="Close-Grip Bench Press",
                    alternative_gif_url="https://musclewiki.com/barbell/male/triceps/close-grip-bench-press",
                ),
            ],
        ),
        DayPlan(
            title="Pull (Back / Rear Delts / Biceps)",
            note="Warm-up: 5 min easy cardio + 1–2 lighter sets on your first pull.\n"
            "Straps are OK on heavy back work if grip limits you.",
            exercises=[
                Exercise(
                    name="Pull-Ups (or Assisted)",
                    sets_reps="3–5 x 5–10",
                    rest="2–3 min",
                    cues="Start from dead hang, pull chest to bar, control down.",
                    gif_url="https://musclewiki.com/bodyweight/male/lats/pull-up",
                    alternative_name="Lat Pulldown",
                    alternative_gif_url="https://musclewiki.com/cables/male/lats/lat-pulldown",
                ),
                Exercise(
                    name="Barbell Row",
                    sets_reps="3–4 x 6–10",
                    rest="2 min",
                    cues="Hinge, neutral spine, row to lower ribs, pause briefly.",
                    gif_url="https://musclewiki.com/barbell/male/middle-back/bent-over-row",
                    alternative_name="Chest-Supported Row",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/middle-back/chest-supported-row",
                ),
                Exercise(
                    name="Seated Cable Row",
                    sets_reps="3–4 x 8–12",
                    rest="90–150s",
                    cues="Tall chest, pull elbows back, don’t rock your torso.",
                    gif_url="https://musclewiki.com/cables/male/middle-back/seated-cable-row",
                    alternative_name="One-Arm Dumbbell Row",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/middle-back/dumbbell-row",
                ),
                Exercise(
                    name="Face Pull",
                    sets_reps="3 x 12–20",
                    rest="60–90s",
                    cues="Pull to nose/forehead, elbows high, squeeze rear delts.",
                    gif_url="https://musclewiki.com/cables/male/shoulders/face-pulls",
                    alternative_name="Reverse Pec Deck",
                    alternative_gif_url="https://musclewiki.com/machines/male/shoulders/reverse-pec-deck",
                ),
                Exercise(
                    name="Barbell Curl",
                    sets_reps="3–4 x 8–12",
                    rest="60–120s",
                    cues="No swinging, full ROM, wrists neutral.",
                    gif_url="https://musclewiki.com/barbell/male/biceps/barbell-curl",
                    alternative_name="Cable Curl",
                    alternative_gif_url="https://musclewiki.com/cables/male/biceps/cable-curl",
                ),
                Exercise(
                    name="Hammer Curl",
                    sets_reps="2–3 x 10–15",
                    rest="60–120s",
                    cues="Thumbs up, control down, keep elbows close.",
                    gif_url="https://musclewiki.com/dumbbells/male/biceps/hammer-curl",
                    alternative_name="Incline Dumbbell Curl",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/biceps/incline-dumbbell-curl",
                ),
            ],
        ),
        DayPlan(
            title="Legs (Quads / Hamstrings / Glutes / Calves)",
            note="Warm-up: 5–8 min easy cardio + hip/ankle mobility + 2–4 ramp-up sets on squats/press.\n"
            "Aim for consistent depth and controlled eccentrics.",
            exercises=[
                Exercise(
                    name="Back Squat",
                    sets_reps="3–5 x 5–8",
                    rest="2–3 min",
                    cues="Brace, sit between hips, keep midfoot pressure, drive up.",
                    gif_url="https://musclewiki.com/barbell/male/quads/barbell-squat",
                    alternative_name="Leg Press",
                    alternative_gif_url="https://musclewiki.com/machines/male/quads/leg-press",
                ),
                Exercise(
                    name="Romanian Deadlift (RDL)",
                    sets_reps="3–4 x 6–10",
                    rest="2 min",
                    cues="Soft knees, push hips back, feel hamstrings, keep bar close.",
                    gif_url="https://musclewiki.com/barbell/male/hamstrings/romanian-deadlift",
                    alternative_name="Hip Thrust",
                    alternative_gif_url="https://musclewiki.com/barbell/male/glutes/barbell-hip-thrust",
                ),
                Exercise(
                    name="Walking Lunges",
                    sets_reps="3 x 10–16 /leg",
                    rest="90–150s",
                    cues="Long stride, torso tall, knee tracks toes, push through front heel.",
                    gif_url="https://musclewiki.com/dumbbells/male/quads/dumbbell-lunge",
                    alternative_name="Bulgarian Split Squat",
                    alternative_gif_url="https://musclewiki.com/dumbbells/male/quads/bulgarian-split-squat",
                ),
                Exercise(
                    name="Leg Extension",
                    sets_reps="2–4 x 12–20",
                    rest="60–90s",
                    cues="Control top/bottom, squeeze quads, don’t slam the stack.",
                    gif_url="https://musclewiki.com/machines/male/quads/leg-extension",
                    alternative_name="Hack Squat",
                    alternative_gif_url="https://musclewiki.com/machines/male/quads/hack-squat",
                ),
                Exercise(
                    name="Leg Curl",
                    sets_reps="2–4 x 10–20",
                    rest="60–90s",
                    cues="Full ROM, slow eccentric, squeeze at peak.",
                    gif_url="https://musclewiki.com/machines/male/hamstrings/lying-leg-curl",
                    alternative_name="Seated Leg Curl",
                    alternative_gif_url="https://musclewiki.com/machines/male/hamstrings/seated-leg-curl",
                ),
                Exercise(
                    name="Standing Calf Raise",
                    sets_reps="3–5 x 8–15",
                    rest="60–120s",
                    cues="Pause at stretch + peak, don’t bounce, full ROM.",
                    gif_url="https://musclewiki.com/machines/male/calves/standing-calf-raise",
                    alternative_name="Seated Calf Raise",
                    alternative_gif_url="https://musclewiki.com/machines/male/calves/seated-calf-raise",
                ),
            ],
        ),
    ]


def _styles():
    styles = getSampleStyleSheet()
    base = styles["BodyText"]
    base.fontName = "Helvetica"
    base.fontSize = 9
    base.leading = 11
    styles.add(
        ParagraphStyle(
            name="Small",
            parent=base,
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#222222"),
        )
    )
    styles.add(
        ParagraphStyle(
            name="Title2",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="H2",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=16,
            spaceBefore=10,
            spaceAfter=8,
        )
    )
    return styles


def _link_paragraph(url: str, max_chars: int = 44) -> str:
    show = _truncate(url.replace("https://", "").replace("http://", ""), max_chars)
    # ReportLab supports basic HTML-ish tags.
    return f'<link href="{url}">{show}</link>'


def _build_day_table(day: DayPlan, styles) -> Table:
    # Column widths tuned for A4 landscape.
    col_widths = [2.75 * inch, 0.9 * inch, 0.65 * inch, 2.1 * inch, 1.0 * inch, 2.25 * inch]

    header = [
        Paragraph("<b>Exercise</b>", styles["Small"]),
        Paragraph("<b>Sets x Reps</b>", styles["Small"]),
        Paragraph("<b>Rest</b>", styles["Small"]),
        Paragraph("<b>Cues</b>", styles["Small"]),
        Paragraph("<b>GIF</b>", styles["Small"]),
        Paragraph("<b>Alternative</b>", styles["Small"]),
    ]

    rows = [header]

    for ex in day.exercises:
        icon = _make_exercise_illustration(ex.name)
        icon_rl = _pil_to_rl_image(icon, width=2.55 * inch, height=1.35 * inch)

        alt_icon = _make_exercise_illustration(ex.alternative_name)
        alt_icon_rl = _pil_to_rl_image(alt_icon, width=2.05 * inch, height=1.1 * inch)

        qr_main = _make_qr(ex.gif_url)
        qr_main_rl = _pil_to_rl_image(qr_main, width=0.9 * inch, height=0.9 * inch)

        qr_alt = _make_qr(ex.alternative_gif_url)
        qr_alt_rl = _pil_to_rl_image(qr_alt, width=0.9 * inch, height=0.9 * inch)

        ex_cell = [
            icon_rl,
            Spacer(1, 3),
            Paragraph(f"<b>{ex.name}</b>", styles["BodyText"]),
        ]

        alt_cell = [
            alt_icon_rl,
            Spacer(1, 3),
            Paragraph(f"<b>{ex.alternative_name}</b>", styles["BodyText"]),
            Spacer(1, 2),
            Paragraph(_link_paragraph(ex.alternative_gif_url), styles["Small"]),
            Spacer(1, 3),
            qr_alt_rl,
        ]

        gif_cell = [
            Paragraph(_link_paragraph(ex.gif_url), styles["Small"]),
            Spacer(1, 3),
            qr_main_rl,
        ]

        rows.append(
            [
                ex_cell,
                Paragraph(ex.sets_reps, styles["BodyText"]),
                Paragraph(ex.rest, styles["BodyText"]),
                Paragraph(ex.cues, styles["BodyText"]),
                gif_cell,
                alt_cell,
            ]
        )

    tbl = Table(rows, colWidths=col_widths, repeatRows=1, hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f2f2f2")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#111111")),
                ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor("#dddddd")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return tbl


def generate_pdf(output_path: str, plans: Iterable[DayPlan]) -> None:
    _ensure_parent_dir(output_path)
    styles = _styles()
    plans_list = list(plans)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=landscape(A4),
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
        title="Push Pull Legs Routine",
        author="PDF generator",
    )

    story = []
    story.append(Paragraph("Push / Pull / Legs (PPL) Gym Routine", styles["Title2"]))
    story.append(
        Paragraph(
            "This PDF includes a demo GIF link (QR code) and one alternative for each exercise. "
            "Note: PDFs do not reliably play animated GIFs inline, so the media is provided as links.",
            styles["BodyText"],
        )
    )
    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            "<b>Schedule options:</b> 3 days/week (P–P–L) or 6 days/week (P–P–L–rest–repeat). "
            "If you’re new, start with 3 days/week.",
            styles["BodyText"],
        )
    )
    story.append(Spacer(1, 14))

    for i, day in enumerate(plans_list):
        story.append(Paragraph(day.title, styles["H2"]))
        story.append(Paragraph(day.note.replace("\n", "<br/>"), styles["BodyText"]))
        story.append(Spacer(1, 8))
        story.append(_build_day_table(day, styles))
        if i != len(plans_list) - 1:
            story.append(PageBreak())

    doc.build(story)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a Push/Pull/Legs routine PDF.")
    parser.add_argument(
        "--out",
        default=os.path.join("output", "ppl_routine.pdf"),
        help="Output PDF path (default: output/ppl_routine.pdf)",
    )
    args = parser.parse_args(argv)

    plans = build_ppl_plan()
    generate_pdf(args.out, plans)
    print(f"Wrote: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

