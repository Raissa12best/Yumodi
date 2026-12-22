"""Turns report data into an A4 PDF in the Yumodi style. Layout only: the numbers come from reports.py."""
from datetime import date, datetime

from fontTools.ttLib import TTFont
from fpdf import FPDF
from PIL import Image

from .config import BASE

FONTS = BASE / "data" / "fonts"
# Logo files for admin reports and documents. Yumodi's is drawn from the website's logo when the file is missing;
# the University of Rwanda's is never drawn by us: a marked empty box stands in until the real file is added.
LOGOS = {"yumodi": BASE / "static" / "logos" / "yumodi.png",
         "ur": BASE / "static" / "logos" / "university-of-rwanda.png"}
# The website's colours (static/style.css), as RGB.
BRAND, LOGO, INK, MUTE = (181, 86, 26), (240, 122, 19), (28, 23, 20), (111, 98, 90)
LINE, TINT, SOFT, GREEN, GREENBG = (240, 228, 218), (252, 235, 221), (255, 248, 242), (35, 120, 74), (223, 243, 231)
_HAS = set(TTFont(FONTS / "PlusJakartaSans-Regular.ttf").getBestCmap())


def clean(text) -> str:
    """Text the font can draw: any letter it does not have becomes '?' instead of silently vanishing."""
    return "".join(c if ord(c) in _HAS or c in "\n\t" else "?" for c in str("" if text is None else text))


def num(n) -> str:
    return f"{int(n):,}"


def logos() -> dict:
    """Which logo files are in place, for the admin settings page."""
    return {k: {"file": f"api/static/logos/{p.name}", "found": p.exists()} for k, p in LOGOS.items()}


class Report(FPDF):
    def __init__(self, title: str, ref: str, made: datetime, notice: str, school: bool = True):
        super().__init__(format="A4")
        self.title_, self.ref, self.made, self.notice = title, ref, made, notice
        self.school = school  # False: no university logo anywhere, and the Yumodi logo moves to the left (app reports)
        self.add_font("jak", "", FONTS / "PlusJakartaSans-Regular.ttf")
        self.add_font("jak", "B", FONTS / "PlusJakartaSans-Bold.ttf")
        self.set_margins(16, 18, 16)
        self.set_auto_page_break(True, 20)
        self.set_title(title)
        self.set_author("Yumodi")
        self.set_creator("Yumodi")
        self.set_subject(f"{title} {ref}")
        self.add_page()

    # ---- Every page ----
    def header(self):
        """Pages after the first carry a small copy of the letterhead: the seal left, the Yumodi logo right."""
        if self.page_no() == 1:
            return
        left = 16
        if not self.school:
            self.wordmark(16, 6.4, 11)
            left = 18 + self.wordmark_width(11)
        else:
            if LOGOS["ur"].exists():
                self.image(str(LOGOS["ur"]), 16, 4.5, h=8)
                left = 27
            self.wordmark(194 - self.wordmark_width(11), 6.4, 11)
        self.set_xy(left, 6)
        self.set_font("jak", "", 8)
        self.set_text_color(*MUTE)
        self.cell(130, 5, clean(f"{self.title_}  ·  {self.ref}"))
        self.set_draw_color(*LINE)
        self.line(16, 14, 194, 14)
        self.set_y(18)

    def footer(self):
        self.set_y(-14)
        self.set_draw_color(*LINE)
        self.line(16, self.get_y(), 194, self.get_y())
        self.set_font("jak", "", 7.5)
        self.set_text_color(*MUTE)
        self.cell(0, 5, clean(f"Yumodi  ·  Ref {self.ref}  ·  Generated {self.made:%d %b %Y %H:%M} (Africa/Kigali)"),
                  new_x="LMARGIN", new_y="NEXT")
        self.cell(140, 4, clean(self.notice))
        self.cell(0, 4, f"Page {self.page_no()} of {{nb}}", align="R")

    # ---- Building blocks ----
    def room(self, h: float) -> None:
        """Starts a new page unless h mm still fit, so a heading never sits alone at the bottom."""
        if self.will_page_break(h):
            self.add_page()

    def wordmark(self, x: float, y: float, size: float = 26) -> None:
        """The Yumodi logo: the logo file when there is one, otherwise "yum", a ring, "di", as on the website."""
        if LOGOS["yumodi"].exists():
            self.image(str(LOGOS["yumodi"]), x, y, h=size * 0.42)
            return
        # The same proportions as .logo in style.css: a ring 0.6em wide with a 0.16em line, 0.04em either side.
        em, base = size * 0.3528, y + size * 0.3528 * 0.8  # 1 pt = 0.3528 mm; base is the text's baseline
        self.set_font("jak", "B", size)
        self.set_text_color(*LOGO)
        self.text(x, base, "yum")
        ring = x + self.get_string_width("yum") + 0.04 * em
        self.set_draw_color(*LOGO)
        self.set_line_width(0.16 * em)
        self.circle(ring + 0.3 * em, base - 0.26 * em, 0.22 * em)
        self.set_line_width(0.2)
        self.text(ring + 0.64 * em, base, "di")

    def wordmark_width(self, size: float = 26) -> float:
        """How wide wordmark() draws, in mm, so the logo can be lined up on the right edge."""
        if LOGOS["yumodi"].exists():
            with Image.open(LOGOS["yumodi"]) as im:
                return size * 0.42 * im.width / im.height
        em = size * 0.3528
        self.set_font("jak", "B", size)
        return self.get_string_width("yum") + 0.68 * em + self.get_string_width("di")

    def letterhead(self, title: str, subtitle: str, rows: list[tuple[str, str]], mark: str = "") -> None:
        """Every PDF starts the same way (admin reports, invoices, receipts): the university's seal on the left,
        the Yumodi logo on the right, the title between them, then the details. Both logos are centred on the same
        line. A report made in the app (school=False) has no seal: the Yumodi logo stands alone on the left. mark is a warning in the brand colour under the title, such as TEST MODE."""
        top, seal = 12, 24  # the seal is 24 mm tall; its middle is the line both logos sit on
        mid = top + seal / 2
        size = 22
        if not self.school:  # app reports: the Yumodi logo alone, on the left
            self.wordmark(16, mid - size * 0.3528 * 0.55, size)
        elif LOGOS["ur"].exists():
            self.image(str(LOGOS["ur"]), 16, top, h=seal)
        else:  # a placeholder, so nobody mistakes it for the university's real logo
            self.set_draw_color(*MUTE)
            self.set_line_width(0.2)
            self.set_dash_pattern(dash=1, gap=1)
            self.rect(16, top, 34, seal)
            self.set_dash_pattern()
            self.set_font("jak", "", 6.5)
            self.set_text_color(*MUTE)
            self.set_xy(16, mid - 3.2)
            self.multi_cell(34, 3.2, "University of Rwanda logo\n(add university-of-rwanda.png)", align="C")
        if self.school:
            self.wordmark(194 - self.wordmark_width(size), mid - size * 0.3528 * 0.55, size)
        self.set_xy(44, top + 4)
        self.set_font("jak", "B", 17)
        self.set_text_color(*INK)
        self.multi_cell(122, 7.5, clean(title), align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_x(54)
        self.set_font("jak", "", 9.5)
        self.set_text_color(*MUTE)
        self.multi_cell(102, 5, clean(subtitle), align="C", new_x="LMARGIN", new_y="NEXT")
        if mark:
            self.set_x(44)
            self.set_font("jak", "B", 8.5)
            self.set_text_color(*BRAND)
            self.multi_cell(122, 5, clean(mark), align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_y(max(self.get_y(), top + seal) + 3)
        self.set_draw_color(*BRAND)
        self.set_line_width(0.6)
        self.line(16, self.get_y(), 194, self.get_y())
        self.set_line_width(0.2)
        self.ln(3)
        self.set_fill_color(*SOFT)
        y = self.get_y()
        self.rect(16, y, 178, 6 * len(rows) + 4, style="F", round_corners=True, corner_radius=2.5)
        self.set_y(y + 2)
        for label, value in rows:
            self.set_x(21)
            self.set_font("jak", "B", 9)
            self.set_text_color(*MUTE)
            self.cell(40, 6, clean(label))
            self.set_font("jak", "", 9)
            self.set_text_color(*INK)
            self.cell(0, 6, clean(value), new_x="LMARGIN", new_y="NEXT")
        self.set_y(y + 6 * len(rows) + 8)

    def signatures(self, signers: list[dict]) -> None:
        """The signing officials, after all the content: name, title, a line to sign on and a line for the date."""
        self.room(22 + 34 * ((len(signers) + 1) // 2))
        self.section("", "Signing officials", "Signed to confirm this report was reviewed.", need=0)
        w = 82
        y0 = self.get_y()
        for n, x in enumerate(signers):
            col = n % 2
            if col == 0:
                y0 = self.get_y()
            left = 16 + col * (w + 14)
            self.set_draw_color(*INK)
            self.line(left, y0 + 14, left + w, y0 + 14)
            self.set_xy(left, y0 + 15)
            self.set_font("jak", "", 7.5)
            self.set_text_color(*MUTE)
            self.cell(w, 4, "Signature")
            self.set_xy(left, y0 + 20)
            self.set_font("jak", "B", 10)
            self.set_text_color(*INK)
            self.cell(w, 5, clean(x["name"]))
            self.set_xy(left, y0 + 25)
            self.set_font("jak", "", 9)
            self.set_text_color(*MUTE)
            self.cell(w, 5, clean(x["title"]))
            self.set_xy(left, y0 + 30)
            self.cell(w, 5, "Date: ____________________")
            if col == 1 or n == len(signers) - 1:
                self.set_y(y0 + 40)

    def section(self, letter: str, title: str, intro: str = "", need: float = 40) -> None:
        self.room(need)
        self.ln(2)
        self.set_font("jak", "B", 14)
        self.set_text_color(*INK)
        self.cell(0, 8, clean(f"{letter}. {title}" if letter else title), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*BRAND)
        self.set_line_width(0.6)
        self.line(16, self.get_y(), 30, self.get_y())
        self.set_line_width(0.2)
        self.ln(2.5)
        if intro:
            self.text_block(intro, size=9, color=MUTE)
            self.ln(1.5)

    def text_block(self, text: str, size: float = 9.5, color=INK, bold: bool = False) -> None:
        self.set_font("jak", "B" if bold else "", size)
        self.set_text_color(*color)
        self.multi_cell(0, size * 0.5, clean(text), align="L", new_x="LMARGIN", new_y="NEXT")

    def bullets(self, items: list[str]) -> None:
        for item in items:
            self.room(12)
            self.set_font("jak", "", 9)
            self.set_text_color(*BRAND)
            self.cell(5, 4.8, "•")
            self.set_text_color(*INK)
            self.multi_cell(0, 4.8, clean(item), align="L", new_x="LMARGIN", new_y="NEXT")
            self.ln(0.8)

    def tiles(self, items: list[tuple[str, str, str]], per_row: int = 3) -> None:
        """Headline numbers: (label, value, small note)."""
        gap, w, h = 4, (178 - 4 * (per_row - 1)) / per_row, 25
        for start in range(0, len(items), per_row):
            self.room(h + 3)
            y = self.get_y()
            for n, (label, value, note) in enumerate(items[start:start + per_row]):
                x = 16 + n * (w + gap)
                self.set_fill_color(*SOFT)
                self.set_draw_color(*LINE)
                self.rect(x, y, w, h, style="DF", round_corners=True, corner_radius=2.5)
                self.set_xy(x + 4, y + 3)
                self.set_font("jak", "B", 8)
                self.set_text_color(*MUTE)
                self.cell(w - 8, 4, clean(label))
                self.set_xy(x + 4, y + 8)
                self.set_font("jak", "B", 16 if len(value) < 14 else 11)
                self.set_text_color(*INK)
                self.cell(w - 8, 8, clean(value))
                self.set_xy(x + 4, y + 17)
                self.set_font("jak", "", 7)
                self.set_text_color(*MUTE)
                self.multi_cell(w - 8, 3.3, clean(note), align="L", max_line_height=3.3)
            self.set_y(y + h + gap)

    def _lines(self, text: str, width: float) -> list[str]:
        """The lines a cell needs. Most cells fit on one line, so only those that do not are wrapped."""
        out = []
        for part in clean(text).split("\n"):
            if self.get_string_width(part) <= width:
                out.append(part)
            else:
                out += self.multi_cell(width, 4, part, dry_run=True, output="LINES")
        return out or [""]

    def grid(self, headings: list[str], rows, widths: list[float], align=None, size: float = 8) -> None:
        """A table whose heading repeats on every page and whose rows are never split across pages.

        Drawn line by line rather than with fpdf2's table, which wraps every cell twice and takes about
        10 ms a row: far too slow for a report of a few thousand activities.
        """
        align = [a[0] for a in align] if align else ["L"] * len(widths)  # "LEFT"/"RIGHT" -> "L"/"R"
        pad_x, pad_y, lh = 1.8, 1.6, size * 0.47

        def row(cells: list[list[str]], fill, bold: bool) -> None:
            h = max(len(c) for c in cells) * lh + 2 * pad_y
            if self.will_page_break(h):
                self.add_page()
                if not bold:
                    row(head, TINT, True)  # the heading again at the top of the new page
            y, x = self.get_y(), 16
            if fill:
                self.set_fill_color(*fill)
                self.rect(16, y, sum(widths), h, style="F")
            self.set_font("jak", "B" if bold else "", size)
            self.set_text_color(*(MUTE if bold else INK))
            for lines, w, a in zip(cells, widths, align, strict=True):
                for n, line in enumerate(lines):  # text() only places the words: much faster than cell()
                    left = x + w - pad_x - self.get_string_width(line) if a == "R" else x + pad_x
                    self.text(left, y + pad_y + n * lh + lh * 0.78, line)
                x += w
            self.set_draw_color(*LINE)
            self.line(16, y + h, 16 + sum(widths), y + h)
            self.set_y(y + h)

        self.set_font("jak", "B", size)
        head = [self._lines(h, w - 2 * pad_x) for h, w in zip(headings, widths, strict=True)]
        self.room(len(max(head, key=len)) * lh * 3 + 12)  # the heading never sits alone at a page bottom
        row(head, TINT, True)
        self.set_font("jak", "", size)
        for i, r in enumerate(rows):
            row([self._lines(v, w - 2 * pad_x) for v, w in zip(r, widths, strict=True)], SOFT if i % 2 else None, False)
        self.ln(3)

    def columns(self, title: str, sub: str, points: list[tuple[str, int]]) -> None:
        """Vertical bars over time: one measure, one colour, the highest value and the first, middle and last day."""
        self.room(62)
        self._chart_title(title, sub)
        x0, y0, w, h = 22, self.get_y() + 4, 168, 38
        top = max(v for _, v in points)
        self.set_font("jak", "", 7)
        self.set_text_color(*MUTE)
        self.set_xy(16, y0 - 2)
        self.cell(6, 3, num(top), align="R")
        self.set_draw_color(*LINE)
        self.line(x0, y0, x0 + w, y0)  # the top value's line, faint
        gap = 0.6 if len(points) < 120 else 0.2
        bw = max(0.3, (w - gap * (len(points) - 1)) / len(points))
        self.set_fill_color(*BRAND)
        for i, (_, v) in enumerate(points):
            if v:
                bh = max(0.6, h * v / top)
                self.rect(x0 + i * (bw + gap), y0 + h - bh, bw, bh, style="F")
        self.set_draw_color(*MUTE)
        self.line(x0, y0 + h, x0 + w, y0 + h)
        marks = {0, len(points) // 2, len(points) - 1}
        for i in sorted(marks):
            label = points[i][0]
            self.set_xy(x0 + i * (bw + gap) - 12 + bw / 2, y0 + h + 1)
            self.cell(24, 4, clean(label), align="C")
        self.set_y(y0 + h + 9)

    def bars(self, title: str, sub: str, items: list[tuple[str, int]], empty: str) -> None:
        """Horizontal bars for categories, each with its name and number written next to it."""
        need = 16 + 7 * max(1, len(items))
        self.room(need)
        self._chart_title(title, sub)
        if not any(v for _, v in items):
            self.set_font("jak", "", 8.5)
            self.set_text_color(*MUTE)
            self.set_fill_color(*SOFT)
            self.cell(0, 9, clean(empty), align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
            self.ln(4)
            return
        top = max(v for _, v in items)
        for label, v in items:
            y = self.get_y()
            self.set_font("jak", "", 8.5)
            self.set_text_color(*INK)
            self.set_xy(16, y)
            self.cell(52, 6, clean(label[:38]))
            self.set_fill_color(*SOFT)
            self.rect(70, y + 1.4, 104, 3.4, style="F")
            if v:
                self.set_fill_color(*BRAND)
                self.rect(70, y + 1.4, max(0.8, 104 * v / top), 3.4, style="F")
            self.set_font("jak", "B", 8.5)
            self.set_xy(176, y)
            self.cell(18, 6, num(v), align="R", new_x="LMARGIN", new_y="NEXT")
        self.ln(4)

    def _chart_title(self, title: str, sub: str) -> None:
        self.set_font("jak", "B", 10.5)
        self.set_text_color(*INK)
        self.cell(0, 6, clean(title), new_x="LMARGIN", new_y="NEXT")
        if sub:
            self.set_font("jak", "", 8)
            self.set_text_color(*MUTE)
            self.multi_cell(0, 4, clean(sub), align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def pdf_bytes(self) -> bytes:
        return bytes(self.output())


def day_label(d: date) -> str:
    return f"{d.day} {d:%b}"


# ---- The two reports -------------------------------------------------------------------------------------
MOODS = {"comfort": "Comfort", "quick": "Quick", "budget": "Low cost", "fresh": "Fresh & light", "strong": "High protein",
         "family": "Family", "festive": "Party"}
SOURCES = {"records": "Full history", "tracked": "Since tracking began", "now": "Right now"}


def when(at: datetime) -> str:
    return f"{at:%d %b %Y, %H:%M}"


def short(ref: str | None) -> str:
    return "–" if not ref else ref if len(ref) <= 14 else ref[:8] + "…"


def time_chart(doc: Report, title: str, sub: str, days: list[tuple[str, int]], what: str) -> None:
    """Draws a chart over time only when it can say something: more than one day, and something recorded."""
    if len(days) > 1 and any(v for _, v in days):
        doc.columns(title, sub, [(day_label(date.fromisoformat(d)), v) for d, v in days])
    else:
        doc.bars(title, sub, [], f"Not enough recorded {what} in this period to draw a chart over time.")


def personal(d: dict) -> bytes:
    doc = Report("Personal Activity Report", d["ref"], d["made"],
                 "Confidential: personal data of the account holder. Do not share without their consent.", school=False)
    doc.letterhead("Personal Activity Report", d["period"], [("Generated on", when(d["made"]) + " (Africa/Kigali)"),
                                                            ("Period covered", d["period"]), ("Report ID", d["ref"]),
                                                            ("Account holder", d["owner"])])
    letter = iter("ABCDEFGH")
    doc.section(next(letter), "Report details", need=40)
    doc.grid(["Detail", "Value"], [["Timezone", "Africa/Kigali (UTC+2)"], *[[k, v] for k, v in d["filters"]],
                                   ["Phone", d["phone"]], ["Member since", d["joined"]]], [44, 134])

    t = d["totals"]
    doc.section(next(letter), "Summary", "Worked out from the matching activities listed in the detailed history, "
                                         "with every filter above applied.")
    doc.tiles([("Matching activities", num(t["events"]), "Every activity that matches the filters."),
               ("Successful logins", num(t["logins"]), "Logins with a correct phone code."),
               ("Recipes unlocked", num(t["unlocks"]), "Guided recipes you opened."),
               ("Credits used", num(t["credits"]), "Credits spent on unlocking recipes."),
               ("Successful payments", num(t["paid"]), f"Approved real payments. Test-mode approvals: {t['paid_test']}."),
               ("Orders placed", num(t["orders"]), "Marketplace orders you placed."),
               ("Weekly pass", t["pass"], "Your pass right now, whatever period is chosen.")])

    doc.section(next(letter), "Activity overview", need=70)
    time_chart(doc, "Activities per day", "Matching activities, by day in Rwanda time.", d["daily"], "activity")
    doc.bars("Activities by type", "How often each kind of matching activity was recorded.", d["by_type"],
             "No activity matches these filters in this period.")

    doc.section(next(letter), "Detailed activity history", f"{num(len(d['rows']))} matching activities, {d['order']}. "
                                                          "Every match is listed, not only one screen's worth.")
    if d["rows"]:
        doc.grid(["Date and time", "Activity", "Description", "Status", "Reference"], d["rows"], [32, 30, 76, 18, 22])
    else:
        doc.text_block("No activity matches these filters in this period.", color=MUTE)

    if not d["whole"]:
        doc.section(next(letter), "Recipes, payments and passes", need=30)
        doc.text_block("Left out because a type, status or search filter is on: those tables cannot be narrowed by it. "
                       "The matching activities are all in the detailed history above. Clear the filters for them.",
                       color=MUTE)
    else:
        doc.section(next(letter), "Recipes and credits", "Recipes you opened in the period. Credits are shown only where "
                                                         "they were recorded; unlocks from before tracking began show no "
                                                         "credit figure.")
        if d["unlocks"]:
            doc.grid(["Recipe", "Unlocked on", "Credits used", "Status"], d["unlocks"], [74, 40, 40, 24])
        else:
            doc.text_block("No recipes were unlocked in this period.", color=MUTE)

        doc.section(next(letter), "Payment history", "Payments you started in the period, by the day they were started. "
                                                     "Only approved real payments moved money; test-mode payments never did.")
        if d["payments"]:
            doc.grid(["Transaction reference", "Started on", "Amount", "Currency", "Status", "Mode", "Real payment?"],
                     d["payments"], [64, 26, 15, 17, 21, 12, 23],
                     align=("LEFT", "LEFT", "RIGHT", "LEFT", "LEFT", "LEFT", "LEFT"),
                     size=7.5)  # wide enough for a whole transaction reference on one line
        else:
            doc.text_block("No payments were started in this period.", color=MUTE)

        doc.section(next(letter), "Weekly pass history", f"Right now: {t['pass']}.")
        if d["passes"]:
            doc.grid(["Date and time", "Event", "Payment reference"], d["passes"], [40, 70, 68])
        else:
            doc.text_block("No weekly pass was started or extended in this period.", color=MUTE)

    doc.section(next(letter), "Notes and limits", need=50)
    doc.bullets(d["notes"])
    return doc.pdf_bytes()


def platform(d: dict) -> bytes:
    doc = Report("Yumodi Platform Activity Report", d["ref"], d["made"],
                 "Confidential - Yumodi. Internal report; phone numbers are partly hidden.")
    doc.letterhead("Platform Activity Report", d["period"], [("Generated on", when(d["made"]) + " (Africa/Kigali)"),
                                                            ("Period covered", d["period"]), ("Report ID", d["ref"])])
    doc.section("A", "Report details", need=50)
    doc.grid(["Detail", "Value"], [["Timezone", "Africa/Kigali (UTC+2)"], ["Filters", d["filters"]], ["Scope", d["scope"]],
                                   ["Activities listed", num(len(d["rows"]))]], [44, 134])

    doc.section("B", "Platform overview", "Each number, how it is worked out, and where it comes from. Cards follow the "
                                          "period and the search; the activity and status filters apply to the list in D.")
    doc.tiles([(c["label"], num(c["value"]) + (" RWF" if c["unit"] else ""), SOURCES[c["source"]]) for c in d["cards"]],
              per_row=4)
    doc.grid(["Metric", "Value", "How it is calculated", "Source"],
             [[c["label"], num(c["value"]) + (" RWF" if c["unit"] else ""), c["note"], SOURCES[c["source"]]] for c in d["cards"]],
             [36, 24, 88, 30])

    ch = d["charts"]
    doc.section("C", "Analytics", "The dashboard's six charts for the same period and search.", need=70)
    time_chart(doc, "1. Activity per day" + (" (with the activity and status filters)" if d["filtered"] else ""),
               "Recorded activities, by day in Rwanda time.", [(x["day"], x["events"]) for x in ch["activity"]], "activity")
    time_chart(doc, "2. Credits used per day", "Credits spent on unlocking recipes.",
               [(x["day"], x["credits"]) for x in ch["credits"]], "credit use")
    doc.bars("3. Unlocks by mood", "Each unlock counts for the mood its recipe fits best.",
             [(MOODS.get(m["key"], m["key"]), m["count"]) for m in ch["moods"]], "No recipes were unlocked in this period.")
    doc.bars("4. Most unlocked recipes", "Top 5.", [(x["name"], x["count"]) for x in ch["recipes"]],
             "No recipes were unlocked in this period.")
    doc.bars("5. Chat languages", "Language the chat model found. Messages themselves are never kept.",
             [(x["name"], x["count"]) for x in ch["languages"]], "No chat messages in this period.")
    doc.bars("6. Payments by status", "Payments started in the period, by their status now. Grouped by start date.",
             [(p["key"][0].upper() + p["key"][1:], p["count"]) for p in ch["payments"]], "No payments in this period.")

    doc.section("D", "Detailed platform activity", f"{num(len(d['rows']))} matching activities ({d['order']}). "
                                                  "Every match is listed: the same rows as the CSV export.")
    if d["rows"]:
        doc.grid(["Date and time", "Person", "Activity", "Description", "Status", "Reference"], d["rows"],
                 [25, 33, 27, 61, 14, 18], size=7.5)
    else:
        doc.text_block("No activity matches these filters.", color=MUTE)

    doc.section("E", "Payments and revenue", "Payments started in the period, grouped by status and mode. Only approved "
                                             "real payments are revenue.")
    doc.grid(["Payments", "Number", "Amount (RWF)", "Counts as revenue"], d["payments"], [80, 26, 36, 36],
             align=("LEFT", "RIGHT", "RIGHT", "LEFT"))
    doc.text_block(f"Actual eligible revenue: {num(d['revenue'])} RWF", size=11, bold=True)
    doc.ln(2)

    doc.section("F", "Data limits", need=50)
    doc.bullets(d["notes"])
    doc.signatures(d["signers"])
    return doc.pdf_bytes()


def marketplace(d: dict) -> bytes:
    doc = Report("Marketplace Sales & Orders Report", d["ref"], d["made"], "Confidential - Yumodi")
    doc.letterhead("Marketplace Sales & Orders Report", d["period"],
                   [("Generated on", when(d["made"]) + " (Africa/Kigali)"), ("Period covered", d["period"]),
                    ("Report ID", d["ref"]), ("Scope", d["scope"]), ("Prepared for", d["org"])])

    doc.section("A", "Executive summary")
    doc.bullets(d["summary"])
    doc.section("B", "Key numbers", need=60)
    doc.tiles(d["cards"], per_row=4)

    doc.section("C", "Orders and sales", need=70)
    time_chart(doc, "Orders per day", "Orders placed each day, Rwanda time.", d["days"], "orders")
    doc.bars("Orders by status", "Every order placed in the period, by its status now.", d["status"],
             "No orders were placed in this period.")
    doc.bars("Sales by market (RWF)", "Delivered orders only.", d["markets"], "No delivered orders in this period.")
    doc.bars("Best-selling foods (RWF)", "Top 8 by value, delivered orders only.", d["products"],
             "No delivered orders in this period.")
    doc.bars("Top sellers (RWF)", "Top 8 by value, delivered orders only.", d["sellers"], "No delivered orders in this period.")

    doc.section("D", "Every order in the period", f"{num(len(d['rows']))} orders, oldest first. Amounts in RWF.")
    if d["rows"]:
        doc.grid(["Date", "Order", "Seller", "Status", "Payment mode", "Payment", "Total"], d["rows"],
                 [22, 22, 38, 26, 30, 22, 18], align=("LEFT",) * 6 + ("RIGHT",), size=7.5)
    else:
        doc.text_block("No orders were placed in this period.", color=MUTE)

    doc.section("E", "Notes on the data", need=40)
    doc.bullets(d["notes"])
    doc.signatures(d["signers"])
    return doc.pdf_bytes()


def dataset(d: dict) -> bytes:
    """An admin report made from one filtered list (exports.py): the filters used, a summary worked out from the
    listed records, then every record. The CSV holds the same records."""
    doc = Report(f"Yumodi {d['title']} Report", d["ref"], d["made"],
                 "Confidential - Yumodi. Internal report; phone numbers are partly hidden.")
    doc.letterhead(f"{d['title']} Report", d["period"], [("Generated on", when(d["made"]) + " (Africa/Kigali)"),
                                                         ("Period covered", d["period"]), ("Report ID", d["ref"]),
                                                         ("Records", num(len(d["rows"]))), ("Prepared for", d["org"])],
                   mark="DEMO DATA: sample records made for the demonstration" if d["demo"] else "")
    doc.section("A", "Filters used", "Exactly the filters chosen on the Reports page. Every record in this report "
                                     "matches all of them together.", need=40)
    doc.grid(["Filter", "Value"], [["Timezone", "Africa/Kigali (UTC+2)"], *[[k, v] for k, v in d["filters"]]], [44, 134])

    doc.section("B", "Summary", "Worked out from the records listed in section C, so the two always agree.")
    shown = [(c["label"], num(c["value"]) + (" RWF" if c.get("unit") else ""), "") for c in d["summary"]]
    doc.tiles(shown, per_row=3)
    doc.grid(["Measure", "Value", "How it is worked out"], [[a, b, c["note"]] for (a, b, _), c in zip(shown, d["summary"])],
             [44, 30, 104], align=("LEFT", "RIGHT", "LEFT"))

    doc.section("C", "Detailed records", f"{num(len(d['rows']))} matching records, {d['order']}. Every match is listed: "
                                         "the same records as the CSV export.")
    if d["rows"]:
        total = sum(d["widths"])
        doc.grid(d["heads"], d["rows"], [178 * w / total for w in d["widths"]], align=d["align"],
                 size=7 if len(d["heads"]) > 7 else 7.5)
    else:
        doc.text_block("No records match these filters. Nothing is left out: there is simply nothing to list.", color=MUTE)

    doc.section("D", "Notes on the data", need=40)
    doc.bullets(d["notes"])
    doc.signatures(d["signers"])
    return doc.pdf_bytes()


def invoice(d: dict) -> bytes:
    """An invoice (made when the seller confirms) or a receipt (made when the payment is recorded), for one order."""
    receipt = d["kind"] == "receipt"
    title = "Receipt" if receipt else "Invoice"
    doc = Report(f"{title} {d['number']}", d["number"], d["made"],
                 "Platform-generated document; not an RRA EBM tax receipt.")
    mark = " - ".join(x for x in ("DEMO DATA" if d["demo"] else "", "TEST MODE: NO MONEY MOVED" if d["test"] else "") if x)
    doc.letterhead(title.upper(), f"No. {d['number']}", [("Number", d["number"]), ("Date", d["date"]),
                                                        ("Order", d["order"])], mark=mark)
    start = doc.get_y()
    for col, (head, lines) in enumerate([("From (seller)", d["seller"]), ("To (buyer)", d["buyer"])]):
        x = 16 + col * 92
        doc.set_xy(x, start)
        doc.set_font("jak", "B", 8.5)
        doc.set_text_color(*MUTE)
        doc.cell(86, 5, head.upper(), new_x="LEFT", new_y="NEXT")
        for n, line in enumerate([ln for ln in lines if ln]):
            doc.set_x(x)
            doc.set_font("jak", "B" if n == 0 else "", 10 if n == 0 else 9)
            doc.set_text_color(*INK)
            doc.cell(86, 5, clean(line), new_x="LEFT", new_y="NEXT")
    doc.set_y(start + 5 + 5 * max(len([ln for ln in d[k] if ln]) for k in ("seller", "buyer")) + 5)
    doc.grid(["Product", "Qty", "Unit", "Unit price (RWF)", "Line total (RWF)"], d["lines"], [70, 18, 22, 34, 34],
             align=("LEFT", "RIGHT", "LEFT", "RIGHT", "RIGHT"), size=9)
    top = doc.get_y()  # where the totals start: the PAID mark goes beside them
    for label, value, bold in [("Subtotal", d["subtotal"], False), ("Delivery fee", d["fee"], False),
                               ("Discount", d["discount"], False), ("Total", d["total"], True)]:
        doc.set_x(110)
        doc.set_font("jak", "B" if bold else "", 11 if bold else 9.5)
        doc.set_text_color(*INK)
        doc.cell(50, 7, label, align="R")
        doc.cell(34, 7, f"{num(value)} RWF", align="R", new_x="LMARGIN", new_y="NEXT")
    doc.ln(4)
    rows = [["Delivery", d["method"]], ["Payment mode", d["pay_mode"]], ["Payment status", d["pay_status"]]]
    if d["pay_ref"]:
        rows.append(["Transaction reference", d["pay_ref"]])
    if d["notes"]:
        rows.append(["Notes", d["notes"]])
    doc.grid(["Payment and delivery", ""], rows, [50, 128], size=9)
    if receipt and d["pay_status"].startswith("Paid"):  # the PAID mark, turned a little, left of the totals
        after = doc.get_y()
        with doc.rotation(10, 48, top + 14):
            doc.set_draw_color(*GREEN)
            doc.set_text_color(*GREEN)
            doc.set_line_width(1)
            doc.rect(24, top + 4, 48, 18, round_corners=True, corner_radius=3)
            doc.set_xy(24, top + 7)
            doc.set_font("jak", "B", 24)
            doc.cell(48, 12, "PAID", align="C")
            doc.set_line_width(0.2)
        doc.set_y(after)
    doc.ln(4)
    doc.text_block("Thank you for buying from a local market. Made with Yumodi.", size=9, color=MUTE)
    if d["test"]:
        doc.text_block("Test mode: Mobile Money is not connected yet. Payments are confirmed by the seller by hand "
                       "(simulated confirmation) and no money moves through Yumodi.", size=8, color=MUTE)
    return doc.pdf_bytes()
