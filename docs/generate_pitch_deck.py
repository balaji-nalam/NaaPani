from pathlib import Path
import os

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


PAGE_WIDTH = 960
PAGE_HEIGHT = 540
MARGIN = 54
CONTENT_WIDTH = PAGE_WIDTH - MARGIN * 2
OUTPUT_PATH = Path(__file__).with_name("pitch_deck.pdf")
LOGO_PATH = Path(__file__).parent.parent / "naapani" / "static" / "img" / "naapani-logo.png"

INK = HexColor("#17231d")
MUTED = HexColor("#596960")
GREEN = HexColor("#176b48")
GREEN_DARK = HexColor("#105437")
GREEN_PALE = HexColor("#e8f3ec")
CANVAS = HexColor("#f3f6f1")
LINE = HexColor("#d7e1d8")
AMBER = HexColor("#9a641d")
WHITE = HexColor("#ffffff")

SLIDES = [
    {
        "section": "Problem and users",
        "kicker": "The need to explore",
        "title": "Work and wage details are easy to lose track of.",
        "lead": "NaaPani explores whether a worker-controlled record can make everyday work history easier to review.",
        "cards": [
            {"title": "Remember work", "body": ["Store a dated record of employer, worksite, days, and wage terms."]},
            {"title": "Reconcile payment", "body": ["Separate what was earned from what was received and what remains."]},
            {"title": "Designed with users", "body": ["Start with daily-wage and migrant workers; validate the need directly."]},
        ],
        "note": "Problem prevalence and market size have not been independently measured.",
    },
    {
        "section": "Product workflow",
        "kicker": "One worker-controlled flow",
        "title": "From a spoken note to a confirmed record.",
        "lead": "Unknown facts remain blank. The worker stays in control of corrections and confirmation.",
        "cards": [
            {"title": "01 · Speak or type", "body": ["Choose a language and provide consent before audio upload."]},
            {"title": "02 · Review transcript", "body": ["Correct the transcript before requesting field suggestions."]},
            {"title": "03 · Check details", "body": ["Review employer, date, days, wage, and payment values."]},
            {"title": "04 · Confirm save", "body": ["Explicit confirmation is required before a record is written."]},
            {"title": "05 · See balance", "body": ["History and summaries use stored records and exact arithmetic."]},
        ],
        "note": "This is not an automated legal or wage claim.",
    },
    {
        "section": "Voice and languages",
        "kicker": "Voice-first, with an editable fallback",
        "title": "Speak naturally. Review what the system heard.",
        "lead": "Provider-assisted speech is one input method; the worker reviews the transcript and every suggested field.",
        "cards": [
            {"title": "Language choices", "body": ["Telugu, Hindi, English (India), Tamil, and Kannada.", "The user reports successful transcription tests in all five; this release-preparation task made no repeat provider calls."]},
            {"title": "Transcription", "body": ["Sarvam Saaras V4 transcribes an explicitly submitted recording.", "The app cannot promise the provider retains no submitted audio."]},
            {"title": "Structured extraction", "body": ["A separate request follows transcript review.", "The worker can correct notes and extracted values before saving."]},
        ],
        "note": "Consent first · editable review · explicit save confirmation.",
    },
    {
        "section": "Architecture",
        "kicker": "Small, explicit data path",
        "title": "Provider secrets and financial calculations stay on the backend.",
        "lead": "The browser submits only the audio or reviewed text the worker chooses to send.",
        "cards": [
            {"title": "Browser", "body": ["MediaRecorder, language choice, transcript and form review.", "Consent is required before an audio submission."]},
            {"title": "Flask backend", "body": ["CSRF, validation, upload limits, rate limits, provider calls, and wage arithmetic.", "Sarvam key remains server-side."]},
            {"title": "SQLite + Sarvam", "body": ["SQLite stores confirmed work records.", "Sarvam receives submitted audio or reviewed text; audio is not archived by the app."]},
        ],
        "note": "Balance lookup reads stored records; an LLM does not invent a financial answer.",
    },
    {
        "section": "Transparent wage logic",
        "kicker": "Show the arithmetic",
        "title": "Keep earnings, payments, and credit visible.",
        "equations": [
            "Daily wage × days worked = total earned",
            "Total earned − amount received = pending balance",
        ],
        "cards": [
            {"title": "Worked example", "body": ["₹700/day × 2 days = ₹1,400 earned.", "₹1,400 − ₹500 received = ₹900 pending."]},
            {"title": "Overtime stays separate", "body": ["Hours are recorded, but no unpriced overtime is added to wages."]},
            {"title": "Advances remain visible", "body": ["Overpayment can produce a negative balance; it is not silently clamped to zero."]},
        ],
        "note": "The ₹900 example is user-confirmed test data, not evidence of a real-world wage dispute.",
    },
    {
        "section": "Market and adoption",
        "kicker": "Define the market before sizing it",
        "title": "Start with a user group and validate the context.",
        "cards": [
            {"title": "Primary users", "body": ["Daily-wage and migrant workers who want a personal work/payment history."]},
            {"title": "Potential learning channels", "body": ["Worker advocates, community organizations, language specialists, and labor researchers.", "Prospective channels only; no partnership is claimed."]},
            {"title": "Market sizing plan", "body": ["Choose an initial geography, establish the eligible population from verified sources, then measure adoption in consent-based pilots."]},
        ],
        "note": "No TAM/SAM/SOM, customer count, prevalence, or adoption figures are claimed.",
    },
    {
        "section": "Dependencies and costs",
        "kicker": "Know what the prototype depends on",
        "title": "Keep costs transparent; verify prices before any pilot.",
        "cards": [
            {"title": "Technical dependencies", "body": ["Python, Flask, SQLite, and browser MediaRecorder.", "Sarvam API and SDK for transcription/extraction.", "Docker Compose is optional; local use defaults to loopback."]},
            {"title": "Cost drivers to verify", "body": ["Provider usage for each transcription and extraction request.", "Hosting, monitoring, backups, and support if deployed.", "Research, translation, and accessibility testing."]},
        ],
        "note": "No provider price, hosting quote, revenue model, or project budget was verified. Check current contracts and pricing before forecasting.",
    },
    {
        "section": "Privacy and risk",
        "kicker": "Protect worker control and set honest limits",
        "title": "Local security measures do not create user accounts.",
        "cards": [
            {"title": "Implemented safeguards", "body": ["Backend-only API key; CSRF checks on provider and write requests.", "File/MIME and size checks, provider timeouts, safe error responses.", "Parameterized SQL, explicit save confirmation, per-IP provider limits, security headers."]},
            {"title": "Release blockers", "body": ["No authentication or per-worker data isolation.", "SQLite is not encrypted at rest by the app.", "Rate limits are in-memory and single-process.", "Provider retention is outside app control."]},
        ],
        "note": "Do not expose to a LAN, public network, or shared host. Resolve identity, isolation, retention, and shared rate-limit storage before deployment.",
    },
    {
        "section": "Impact and measurement",
        "kicker": "Measure outcomes, not promises",
        "title": "Test whether workers find the record useful and safe.",
        "cards": [
            {"title": "Comprehension", "body": ["Can a participant explain each wage value and the pending-balance calculation?"]},
            {"title": "Correction burden", "body": ["Which transcript and extraction fields need worker correction, and how often?"]},
            {"title": "Control and trust", "body": ["Do people understand consent, provider sharing, edit/delete, and privacy limits?"]},
        ],
        "note": "Proposed measures: task completion, correction frequency, comprehension, opt-out reasons, and accessibility barriers. No field study or impact estimate is available.",
    },
    {
        "section": "Responsible launch plan",
        "kicker": "A prototype, not a public service",
        "title": "Earn the right to launch through validation.",
        "cards": [
            {"title": "01 · Research", "body": ["Consent-led discovery with workers and trusted reviewers."]},
            {"title": "02 · Secure", "body": ["Add authentication, per-worker isolation, retention, and backups."]},
            {"title": "03 · Test", "body": ["Validate speech, languages, accessibility, and recovery paths."]},
            {"title": "04 · Decide", "body": ["Review privacy, cost, support, and deployment risks before launch."]},
        ],
        "note": "Ask: feedback on safety, language fit, and worker-led validation. No deployment, public launch, or worker-account support is claimed.",
    },
]


def register_fonts():
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    regular = fonts_dir / "segoeui.ttf"
    bold = fonts_dir / "segoeuib.ttf"
    if not regular.exists() or not bold.exists():
        regular = fonts_dir / "arial.ttf"
        bold = fonts_dir / "arialbd.ttf"
    if not regular.exists() or not bold.exists():
        raise FileNotFoundError("Install a Unicode-capable system font for the PDF export.")
    pdfmetrics.registerFont(TTFont("Naapani", str(regular)))
    pdfmetrics.registerFont(TTFont("Naapani-Bold", str(bold)))


def wrap_text(text, font_name, font_size, max_width):
    lines = []
    for paragraph in str(text).splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        line = words[0]
        for word in words[1:]:
            candidate = line + " " + word
            if pdfmetrics.stringWidth(candidate, font_name, font_size) <= max_width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def draw_wrapped(c, text, x, y, width, font, size, color, leading):
    lines = wrap_text(text, font, size, width)
    c.setFont(font, size)
    c.setFillColor(color)
    for line in lines:
        c.drawString(x, y, line)
        y -= leading
    return y


def draw_header(c, page_number, section):
    c.drawImage(
        ImageReader(str(LOGO_PATH)),
        MARGIN,
        PAGE_HEIGHT - 45,
        width=31,
        height=31,
        mask="auto",
    )
    c.setFillColor(INK)
    c.setFont("Naapani-Bold", 13)
    c.drawString(MARGIN + 35, PAGE_HEIGHT - 33, "NaaPani")
    c.setFillColor(MUTED)
    c.setFont("Naapani-Bold", 9)
    c.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 32, f"{page_number:02d} · {section}")
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.line(MARGIN, PAGE_HEIGHT - 53, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 53)


def draw_footer(c, page_number):
    c.setStrokeColor(LINE)
    c.setLineWidth(0.7)
    c.line(MARGIN, 35, PAGE_WIDTH - MARGIN, 35)
    c.setFillColor(MUTED)
    c.setFont("Naapani", 8)
    c.drawString(MARGIN, 21, "NaaPani · Local prototype · Not a multi-user service")
    c.drawRightString(PAGE_WIDTH - MARGIN, 21, f"{page_number:02d} / 11")


def draw_card(c, x, top, width, height, card, columns):
    bottom = top - height
    c.setFillColor(WHITE)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.roundRect(x, bottom, width, height, 12, fill=1, stroke=1)
    c.setFillColor(GREEN)
    c.roundRect(x, top - 5, width, 5, 2, fill=1, stroke=0)

    padding = 13
    text_x = x + padding
    text_width = width - padding * 2
    cursor = top - 24
    title_size = 13 if columns <= 3 else 10.5
    title_leading = title_size + 3
    cursor = draw_wrapped(
        c, card["title"], text_x, cursor, text_width,
        "Naapani-Bold", title_size, INK, title_leading,
    )
    cursor -= 7

    body_size = 10.6 if columns <= 3 else 9.0
    body_leading = body_size + 3
    for paragraph in card["body"]:
        lines = wrap_text(paragraph, "Naapani", body_size, text_width - 12)
        c.setFillColor(GREEN)
        c.circle(text_x + 2.5, cursor + 3, 2.1, fill=1, stroke=0)
        c.setFont("Naapani", body_size)
        c.setFillColor(MUTED)
        for line in lines:
            c.drawString(text_x + 10, cursor, line)
            cursor -= body_leading
        cursor -= 5

    if cursor < bottom + 8:
        raise ValueError(f"Pitch slide card overflow: {card['title']}")


def draw_slide(c, slide, page_number):
    c.setFillColor(CANVAS)
    c.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)
    c.setFillColor(HexColor("#e8f1e9"))
    c.circle(PAGE_WIDTH - 8, PAGE_HEIGHT - 8, 118, fill=1, stroke=0)
    draw_header(c, page_number, slide["section"])

    y = PAGE_HEIGHT - 82
    y = draw_wrapped(
        c, slide["kicker"].upper(), MARGIN, y, CONTENT_WIDTH,
        "Naapani-Bold", 9, GREEN, 12,
    )
    y -= 13
    title_size = 28
    y = draw_wrapped(
        c, slide["title"], MARGIN, y, CONTENT_WIDTH,
        "Naapani-Bold", title_size, INK, 33,
    )
    y -= 8
    if slide.get("lead"):
        y = draw_wrapped(
            c, slide["lead"], MARGIN, y, CONTENT_WIDTH,
            "Naapani", 13, MUTED, 18,
        )

    if slide.get("equations"):
        y -= 4
        for equation in slide["equations"]:
            box_height = 30
            c.setFillColor(GREEN_DARK)
            c.roundRect(MARGIN, y - box_height + 8, CONTENT_WIDTH, box_height, 8, fill=1, stroke=0)
            c.setFont("Naapani-Bold", 14)
            c.setFillColor(WHITE)
            c.drawCentredString(PAGE_WIDTH / 2, y - 12, equation)
            y -= box_height + 7

    cards = slide["cards"]
    columns = len(cards)
    gap = 12 if columns <= 3 else 8
    card_width = (CONTENT_WIDTH - gap * (columns - 1)) / columns
    cards_top = y - 8
    cards_bottom = 70
    card_height = cards_top - cards_bottom
    if card_height < 95:
        raise ValueError(f"Insufficient card height on slide {page_number}")

    for index, card in enumerate(cards):
        x = MARGIN + index * (card_width + gap)
        draw_card(c, x, cards_top, card_width, card_height, card, columns)

    if slide.get("note"):
        note_y = 53
        note_lines = wrap_text(slide["note"], "Naapani", 8.5, CONTENT_WIDTH)
        c.setFont("Naapani", 8.5)
        c.setFillColor(MUTED)
        for line in note_lines[:2]:
            c.drawString(MARGIN, note_y, line)
            note_y -= 10

    draw_footer(c, page_number)
    c.showPage()


def draw_cover(c):
    c.setFillColor(GREEN_DARK)
    c.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)
    c.setFillColor(HexColor("#1d7952"))
    c.circle(PAGE_WIDTH + 18, PAGE_HEIGHT - 8, 230, fill=1, stroke=0)
    c.setFillColor(HexColor("#2b8a60"))
    c.circle(PAGE_WIDTH - 10, 70, 108, fill=1, stroke=0)

    c.drawImage(
        ImageReader(str(LOGO_PATH)),
        MARGIN,
        PAGE_HEIGHT - 52,
        width=28,
        height=28,
        mask="auto",
    )
    c.setFillColor(WHITE)
    c.setFont("Naapani-Bold", 13)
    c.drawString(MARGIN + 39, PAGE_HEIGHT - 42, "NaaPani")
    c.setFont("Naapani", 9)
    c.setFillColor(HexColor("#d7e9dd"))
    c.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 41, "BUILD FOR BHARAT 2026 · CONCEPT DECK")

    c.setFillColor(HexColor("#c4e8d0"))
    c.setFont("Naapani-Bold", 11)
    c.drawString(MARGIN, 390, "YOUR WORK. YOUR RECORD.")
    y = draw_wrapped(
        c, "A clearer record of every workday.", MARGIN, 344, 560,
        "Naapani-Bold", 42, WHITE, 48,
    )
    draw_wrapped(
        c, "A voice-first work and wage record concept for daily-wage and migrant workers.",
        MARGIN, y - 15, 520, "Naapani", 18, HexColor("#e2efe6"), 25,
    )
    c.setFillColor(HexColor("#2f815a"))
    c.roundRect(MARGIN, 112, 270, 30, 15, fill=1, stroke=0)
    c.setFillColor(WHITE)
    c.setFont("Naapani-Bold", 10)
    c.drawCentredString(MARGIN + 135, 122, "WORKER REVIEWS BEFORE SAVING")

    c.setStrokeColor(HexColor("#c9e6d2"))
    c.setLineWidth(1)
    c.circle(755, 285, 116, fill=0, stroke=1)
    c.setDash(4, 4)
    c.circle(755, 285, 82, fill=0, stroke=1)
    c.setDash()
    c.setFillColor(GREEN)
    c.roundRect(700, 230, 110, 110, 25, fill=1, stroke=0)
    c.setFillColor(WHITE)
    c.setFont("Naapani-Bold", 54)
    c.drawCentredString(755, 265, "N")

    c.setFillColor(HexColor("#d7e9dd"))
    c.setFont("Naapani", 8.5)
    c.drawString(MARGIN, 25, "Local prototype · Not a multi-user service")
    c.drawRightString(PAGE_WIDTH - MARGIN, 25, "01 / 11")
    c.showPage()


def build_pdf():
    register_fonts()
    c = canvas.Canvas(
        str(OUTPUT_PATH),
        pagesize=(PAGE_WIDTH, PAGE_HEIGHT),
        pageCompression=1,
        invariant=1,
    )
    c.setTitle("NaaPani — Your Work. Your Record.")
    c.setAuthor("NaaPani V2")
    c.setSubject("Hackathon concept deck; prototype limitations disclosed")
    draw_cover(c)
    for page_number, slide in enumerate(SLIDES, start=2):
        draw_slide(c, slide, page_number)
    c.save()

    size = OUTPUT_PATH.stat().st_size
    if size > 10 * 1024 * 1024:
        raise ValueError(f"PDF exceeds 10 MB: {size} bytes")
    if len(SLIDES) + 1 > 30:
        raise ValueError("PDF exceeds the 30-page limit")
    print(f"pdf_created=true pages={len(SLIDES) + 1} bytes={size}")


if __name__ == "__main__":
    build_pdf()
