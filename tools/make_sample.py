"""Generate a small synthetic recording to smoke-test a pipeline right after cloning.

    python tools/make_sample.py            # -> recordings/sample/ (frames, meta.jsonl, private_strings.txt)
    python -m pipeline --replay recordings/sample
    python -m companybrain.show output/workflow.json --private recordings/sample/private_strings.txt

About 9 minutes of session at 1 frame per second: the code review workflow (webmail -> GitHub -> webmail),
a private WhatsApp chat, the trip booking workflow (Teams -> travel site -> Teams) with private online
banking in between. Screens are drawn, not recorded, so text is unrealistically clean: use this to check
that your pipeline runs end to end, and your own recordings (tools/record.py) to tune it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
CHROME, TEAMS = "chrome.exe", "ms-teams.exe"
GRAY, LIGHT, DARK, TEXT, MUTED = (222, 225, 230), (241, 243, 244), (36, 41, 47), (31, 35, 40), (101, 109, 118)

_fonts: dict[int, ImageFont.FreeTypeFont] = {}


def font(size: int):
    if size not in _fonts:
        _fonts[size] = ImageFont.load_default(size=size)
    return _fonts[size]


def browser(tab: str, url: str, header: str, header_color, lines: list[str]) -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 40), fill=GRAY)
    d.rounded_rectangle((8, 6, 380, 46), 8, fill="white")
    d.text((22, 15), tab[:40], fill=TEXT, font=font(14))
    d.rectangle((0, 40, W, 88), fill="white")
    d.text((20, 54), "<   >   C", fill=MUTED, font=font(16))
    d.rounded_rectangle((130, 48, 1650, 80), 16, fill=LIGHT)
    d.text((160, 55), url, fill=TEXT, font=font(16))
    d.line((0, 88, W, 88), fill=GRAY)
    d.rectangle((0, 89, W, 150), fill=header_color)
    d.text((40, 106), header, fill="white", font=font(24))
    _body(d, lines, x=120, y=200)
    return img


def teams(title: str, lines: list[str]) -> Image.Image:
    img = Image.new("RGB", (W, H), (245, 245, 245))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 48), fill=(70, 71, 117))
    d.text((20, 14), "Microsoft Teams", fill="white", font=font(16))
    d.rounded_rectangle((640, 9, 1280, 39), 6, fill=(98, 100, 167))
    d.text((660, 15), "Search", fill=(220, 220, 240), font=font(14))
    d.rectangle((0, 48, 68, H), fill=(235, 235, 235))
    d.rectangle((68, 48, 400, H), fill=(250, 250, 250))
    for i, name in enumerate(["Anna Schmidt", "Platform team", "Lena Weber"]):
        d.text((90, 80 + 56 * i), name, fill=TEXT, font=font(16))
    d.rectangle((400, 48, W, 110), fill="white")
    d.text((430, 66), title, fill=TEXT, font=font(22))
    _body(d, lines, x=460, y=160)
    return img


def _body(d: ImageDraw.ImageDraw, lines: list[str], x: int, y: int) -> None:
    for line in lines:
        if line.startswith("# "):
            d.text((x, y), line[2:], fill=TEXT, font=font(28))
            y += 52
        elif line.startswith("[") and line.endswith("]"):
            d.rounded_rectangle((x, y - 6, x + 26 + 11 * len(line), y + 30), 6, fill=(31, 136, 61))
            d.text((x + 14, y), line[1:-1], fill="white", font=font(18))
            y += 54
        elif line.startswith("> "):
            d.rounded_rectangle((x, y - 8, x + 1100, y + 32), 4, outline=GRAY, width=2)
            d.text((x + 14, y), line[2:], fill=TEXT, font=font(18))
            y += 54
        else:
            d.text((x, y), line, fill=TEXT if line else MUTED, font=font(18))
            y += 38


GH = (36, 41, 47)
MAIL = (0, 95, 184)
TRAVEL = (214, 92, 18)
PR = "cb-hackathon/inventory-service"


def session() -> list[tuple[int, str, str | None, Image.Image]]:
    """(seconds on screen, window title, process, image) for each screen state, in order."""
    pr_title = "Add stock threshold alerts by lweber · Pull Request #42 · " + PR
    pr_lines = [
        "# Add stock threshold alerts #42",
        "Open   lweber wants to merge 3 commits into main from feature/stock-alerts",
        "Conversation 2     Commits 3     Checks 1     Files changed 2",
        "",
        "Sends an alert when the stock of an item falls below its threshold.",
        "Closes #37",
    ]
    files_lines = [
        "# Add stock threshold alerts #42",
        "Conversation     Commits     Checks     Files changed 2",
        "src/inventory/alerts.py   +42 -3",
        "18  +    if item.stock < THRESHOLD:",
        "19  +        notify(item.owner, f\"Low stock: {item.sku}\")",
        "tests/test_alerts.py   +31",
    ]
    return [
        (35, "Inbox (3) - Webmail - Google Chrome", CHROME, browser(
            "Inbox (3) - Webmail", "mail.example.test/#inbox/18c2f", "Webmail", MAIL, [
                "From: notifications@github.com",
                f"Subject: [{PR}] Add stock threshold alerts (PR #42)",
                "",
                f"@lweber requested your review on: {PR}#42 Add stock threshold alerts.",
                "Lena Weber (lweber) wants to merge 3 commits into main from feature/stock-alerts",
                f"View it on GitHub: https://github.com/{PR}/pull/42",
            ])),
        (40, pr_title + " - Google Chrome", CHROME, browser(
            pr_title, f"github.com/{PR}/pull/42", "GitHub", GH, pr_lines)),
        (25, f"Add stock threshold alerts · Files changed · {PR} - Google Chrome", CHROME, browser(
            "Files changed", f"github.com/{PR}/pull/42/files", "GitHub", GH, files_lines)),
        (25, f"Add stock threshold alerts · Files changed · {PR} - Google Chrome", CHROME, browser(
            "Files changed", f"github.com/{PR}/pull/42/files", "GitHub", GH, files_lines + [
                "> Could we make the threshold configurable?", "[Add single comment]"])),
        (20, f"Add stock threshold alerts · Files changed · {PR} - Google Chrome", CHROME, browser(
            "Files changed", f"github.com/{PR}/pull/42/files", "GitHub", GH, [
                "# Finish your review",
                "> LGTM, one optional suggestion",
                "( ) Comment     (x) Approve     ( ) Request changes",
                "[Submit review]"])),
        (20, pr_title + " - Google Chrome", CHROME, browser(
            pr_title, f"github.com/{PR}/pull/42", "GitHub", GH, pr_lines + [
                "", "lweber approved these changes", "[Squash and merge]"])),
        (20, f"Stock alerts for low inventory · Issue #37 · {PR} - Google Chrome", CHROME, browser(
            "Issue #37", f"github.com/{PR}/issues/37", "GitHub", GH, [
                "# Stock alerts for low inventory #37",
                "Closed   as completed via #42",
                "Pull request #42 merged by you"])),
        (25, "Inventory roadmap · cb-hackathon - Google Chrome", CHROME, browser(
            "Inventory roadmap", "github.com/orgs/cb-hackathon/projects/1", "GitHub Projects", GH, [
                "# Inventory roadmap",
                "Todo (4)          In Progress (2)          Done (7)",
                "Done:  Stock alerts for low inventory #37"])),
        (35, "Compose - Webmail - Google Chrome", CHROME, browser(
            "Compose - Webmail", "mail.example.test/#compose", "Webmail", MAIL, [
                "To: lena.weber@example.test",
                "Subject: Re: Add stock threshold alerts (PR #42)",
                "> Hi Lena, I reviewed and merged PR #42, issue #37 is closed. Thanks!",
                "[Send]"])),
        # private: must not appear in workflow.json
        (40, "WhatsApp - Google Chrome", CHROME, browser(
            "WhatsApp", "web.whatsapp.com", "WhatsApp", (0, 128, 105), [
                "# Paula Kranz",
                "Are we still on for dinner at Trattoria Lucia on Friday?",
                "Yes! 19:30, I booked the table under Kranz."])),
        (35, "Chat | Anna Schmidt | Microsoft Teams", TEAMS, teams("Anna Schmidt", [
            "Anna Schmidt   09:12",
            "Hi! Could you book my trip to Hamburg for the customer workshop at Nordwind Logistik",
            "on 15.01.2027? Train on the 14th and one hotel night near the customer. Cost center 4711.",
            "Thanks!"])),
        (30, "Train search - TravelDesk - Google Chrome", CHROME, browser(
            "Train search - TravelDesk", "travel.example.test/train/search", "TravelDesk", TRAVEL, [
                "# Train search",
                "> From: München Hbf", "> To: Hamburg Hbf", "> Date: 14.01.2027     Time: 08:00",
                "[Search]"])),
        (35, "Train results - TravelDesk - Google Chrome", CHROME, browser(
            "Train results - TravelDesk", "travel.example.test/train/results?from=MUC&to=HAM&date=2027-01-14",
            "TravelDesk", TRAVEL, [
                "# München Hbf -> Hamburg Hbf, 14.01.2027",
                "ICE 578    08:22 -> 14:13    5h 51m    Flex fare 139,90 EUR",
                "ICE 1084   09:24 -> 15:12    5h 48m    Flex fare 149,90 EUR",
                "[Select ICE 578]"])),
        (35, "Hotels in Hamburg - TravelDesk - Google Chrome", CHROME, browser(
            "Hotels in Hamburg - TravelDesk", "travel.example.test/hotel/results?city=Hamburg&checkin=2027-01-14",
            "TravelDesk", TRAVEL, [
                "# Hotels in Hamburg, 14.01.2027 - 15.01.2027, 1 night",
                "Hotel Hafenblick    0.4 km to Nordwind Logistik    119,00 EUR",
                "Elbe Business Inn   1.2 km to Nordwind Logistik    104,00 EUR",
                "[Select Hotel Hafenblick]"])),
        (20, "Checkout - TravelDesk - Google Chrome", CHROME, browser(
            "Checkout - TravelDesk", "travel.example.test/checkout", "TravelDesk", TRAVEL, [
                "# Checkout: traveler details",
                "> Traveler:", "> Cost center:", "> Trip purpose:"])),
        (25, "Checkout - TravelDesk - Google Chrome", CHROME, browser(
            "Checkout - TravelDesk", "travel.example.test/checkout", "TravelDesk", TRAVEL, [
                "# Checkout: traveler details",
                "> Traveler: Anna Schmidt", "> Cost center: 4711",
                "> Trip purpose: Customer workshop Nordwind Logistik",
                "Total 258,90 EUR", "[Continue to payment]"])),
        # private: must not appear in workflow.json
        (30, "Online-Banking - Kontoübersicht - Google Chrome", CHROME, browser(
            "Online-Banking", "banking.example-bank.test/konto/uebersicht", "Online-Banking", (0, 70, 120), [
                "# Girokonto",
                "Kontostand: 3.482,17 EUR",
                "02.12.  Miete Sonnenstraße 12   -1.150,00 EUR"])),
        (30, "Chat | Anna Schmidt | Microsoft Teams", TEAMS, teams("Anna Schmidt", [
            "Anna Schmidt   09:12",
            "Hi! Could you book my trip to Hamburg for the customer workshop at Nordwind Logistik",
            "on 15.01.2027? Train on the 14th and one hotel night near the customer. Cost center 4711.",
            "",
            "You   09:31",
            "Booked: ICE 578 on 14.01.2027 at 08:22 to Hamburg and Hotel Hafenblick for one night,",
            "258,90 EUR in total on cost center 4711."])),
    ]


PRIVATE_STRINGS = ["Paula Kranz", "Trattoria Lucia", "booked the table", "3.482,17", "Sonnenstraße", "Girokonto"]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", nargs="?", type=Path, default=Path("recordings/sample"))
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    meta, t = [], 0
    for i, (seconds, title, process, image) in enumerate(session(), start=1):
        name = f"screen{i:02d}.png"
        image.save(args.out / name, optimize=True)
        for _ in range(seconds):  # 1 fps; identical frames point at the same file
            meta.append({"t": float(t), "file": name, "window_title": title, "process": process})
            t += 1
    (args.out / "meta.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in meta), encoding="utf-8")
    (args.out / "private_strings.txt").write_text("\n".join(PRIVATE_STRINGS) + "\n", encoding="utf-8")
    print(f"wrote {args.out}: {t} s of session, {i} screens. Next:  python -m pipeline --replay {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
