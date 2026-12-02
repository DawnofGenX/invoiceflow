#!/usr/bin/env python3
"""Render the InvoiceFlow demo title/architecture/outro cards as 1920x1080 PNGs.

Cards follow the shipped design system (docs/DIRECTION.md - "Security-Print
Document Control"): safety-paper sheet on a green ground, structural green bar,
Libre Caslon Display for display type, Inter Tight for prose, DM Mono for
machine-set tokens. The three webfaces the app uses are inlined as data: URLs
(--fonts, produced from the live app's stylesheet) so the cards render with the
same letters as the product even with no network.

Usage (Playwright lives on /usr/bin/python3 on this machine):
    /usr/bin/python3 scripts/make_cards.py \
        --out /home/hermes/.hermes/cache/scratch/demo_take/cards \
        --fonts /home/hermes/.hermes/cache/scratch/demo_take/cards/fonts.css
"""
from __future__ import annotations

import argparse
import asyncio
import math
from pathlib import Path

from playwright.async_api import async_playwright

W, H = 1920, 1080

TOKENS = {
    "paper": "#FBFBF6",
    "ground": "#E8EFE6",
    "ink": "#14110F",
    "ink-2": "#4A4239",
    "ink-3": "#7A7168",
    "rule": "#C9CFC2",
    "rule-paper": "#DEDACA",
    "structure": "#1D4D43",
    "structure-ink": "#F3F7F0",
    "settled": "#2C6A57",
    "settled-wash": "#E2EDE5",
    "hold": "#96161C",
    "caution": "#855316",
    "void": "#625A52",
}

BASE_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1920px; height: 1080px; }
body {
  background: {ground};
  color: {ink};
  font-family: "Inter Tight", system-ui, sans-serif;
  font-size: 28px;
  -webkit-font-smoothing: antialiased;
  padding: 44px 52px;
}
.sheet {
  position: relative; height: 100%;
  background: {paper};
  border: 1px solid {rule};
  padding: 62px 76px 118px;
  display: flex; flex-direction: column;
  overflow: hidden;
}
.bar { position: absolute; left: 0; right: 0; top: 0; height: 8px; background: {structure}; }
.mono { font-family: "DM Mono", ui-monospace, monospace; }
.eyebrow {
  font-family: "DM Mono", ui-monospace, monospace;
  font-size: 20px; letter-spacing: 0.2em; text-transform: uppercase;
  color: {structure};
}
.display { font-family: "Libre Caslon Display", Georgia, serif; font-weight: 400; }
h1 { font-family: "Libre Caslon Display", Georgia, serif; font-weight: 400;
     font-size: 104px; line-height: 1.04; letter-spacing: -0.012em; }
h2 { font-family: "Libre Caslon Display", Georgia, serif; font-weight: 400;
     font-size: 62px; line-height: 1.1; letter-spacing: -0.008em; }
p { font-size: 29px; line-height: 1.48; color: {ink-2}; max-width: 1420px; }
.rule { height: 1px; background: {rule-paper}; }
.foot {
  position: absolute; left: 76px; right: 76px; bottom: 46px;
  display: flex; justify-content: space-between; align-items: baseline;
  font-family: "DM Mono", ui-monospace, monospace; font-size: 18px; letter-spacing: 0.08em;
  color: {ink-3};
  border-top: 1px solid {rule-paper}; padding-top: 16px;
}
.seal { position: absolute; right: 74px; bottom: 112px; opacity: 0.9; }
.gap-8 { height: 8px } .gap-16 { height: 16px } .gap-24 { height: 24px }
.gap-32 { height: 32px } .gap-40 { height: 40px } .gap-48 { height: 48px }
"""


def _fill(text: str) -> str:
    for k, v in TOKENS.items():
        text = text.replace("{" + k + "}", v)
    return text


def seal(size: int = 168) -> str:
    """Deterministic rosette - the app's guilloche idea, drawn as plain SVG."""
    parts = []
    for i in range(7):
        r = 74 - i * 4.5
        parts.append(f'<circle cx="84" cy="84" r="{r:.1f}" opacity="{0.55 - i * 0.06:.2f}"/>')
    for k in range(24):
        a = k * math.pi / 12
        x1, y1 = 84 + 52 * math.cos(a), 84 + 52 * math.sin(a)
        x2, y2 = 84 + 70 * math.cos(a), 84 + 70 * math.sin(a)
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" opacity="0.28"/>'
        )
    rings = "\n    ".join(parts)
    return _fill(
        f"""<svg width="{size}" height="{size}" viewBox="0 0 168 168" aria-hidden="true">
  <g fill="none" stroke="{{structure}}" stroke-width="1.1">
    {rings}
  </g>
  <text x="84" y="88" text-anchor="middle" font-family="DM Mono, monospace"
        font-size="13" letter-spacing="2.5" fill="{{structure}}">SEALED</text>
</svg>"""
    )


def page_html(body: str, fonts_css: str = "") -> str:
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        + fonts_css
        + "</style><style>"
        + _fill(BASE_CSS)
        + "</style></head><body>"
        + _fill(body)
        + "</body></html>"
    )


def title_card(fonts: str) -> str:
    body = """
    <div class="sheet">
      <div class="bar"></div>
      <div class="eyebrow">Zyrelyx Global AI Hackathon &middot; December 2026</div>
      <div class="gap-40"></div>
      <h1>InvoiceFlow</h1>
      <div class="gap-24"></div>
      <p style="font-size:34px; max-width:1180px">
        An open-source, explainable multi-agent accounts payable platform.
        Every decision is printed with the rule that fired, the confidence that
        carried it, and the sentence behind it.
      </p>
      <div style="margin-top:auto">
        <div class="rule"></div>
        <div class="gap-32"></div>
        <div style="display:flex; align-items:flex-end; justify-content:space-between">
          <div class="mono" style="font-size:24px; line-height:1.8; color:{ink-3}">
            live &mdash; https://hermes-vm.tailfd1655.ts.net<br>
            source &mdash; github.com/DawnofGenX/invoiceflow
          </div>
          <div style="flex:none; margin-bottom:-14px">{seal_large}</div>
        </div>
      </div>
      <div class="foot"><span>SECURITY-PRINT DOCUMENT CONTROL</span><span>MIT LICENSED</span></div>
    </div>
    """.replace("{seal_large}", seal(150))
    return page_html(body, fonts)


def problem_card(fonts: str) -> str:
    rows = [
        ("The gap",
         "BILL, Stampli, Ramp, Melio and Rossum all decide whether to pay an invoice. "
         "None of them will tell you why."),
        ("The cost",
         "A controller who cannot reconstruct a decision cannot sign the batch. "
         "Audit standards ask for the reasoning, not the outcome."),
        ("The answer",
         "InvoiceFlow is a register, not a queue. Every agent decision lands as a ruled, "
         "readable entry with the rule, the confidence and the sentence behind it."),
    ]
    body = f"""
    <div class="sheet">
      <div class="bar"></div>
      <div class="eyebrow">Why this exists</div>
      <div class="gap-24"></div>
      <h2 style="max-width:1500px">Accounts payable tools decide.<br>None of them explain.</h2>
      <div class="gap-40"></div>
      <div style="display:flex; flex-direction:column; gap:26px; max-width:1560px; flex:1; justify-content:space-evenly">
      {''.join(
          f'''<div style="display:flex; gap:32px; align-items:baseline">
               <div class="mono" style="font-size:19px; letter-spacing:.18em; text-transform:uppercase;
                    color:{{structure}}; width:190px; flex:none">{k}</div>
               <div style="font-size:29px; line-height:1.45; color:{{ink-2}}">{v}</div>
             </div><div class="rule"></div>''' for k, v in rows)}
      </div>
      <div class="foot"><span>INVOICEFLOW &middot; EXPLAINABLE AP</span><span>01 / 04</span></div>
    </div>
    """
    return page_html(body, fonts)


def architecture_card(fonts: str) -> str:
    stages = [
        ("INTAKE", "classify_document", "not_an_invoice, before anything else runs"),
        ("EXTRACTION", "extract_fields", "text layer, or vision for scans"),
        ("VALIDATION", "six ordered checks", "PO, identity, duplicate, amount, anomaly"),
        ("ROUTING", "threshold + vendor risk", "auto under $500, manager, admin, dual"),
    ]
    cells = "".join(
        f'''<div style="flex:1; background:{{ground}}; border:1px solid {{rule}};
              padding:22px 24px">
             <div class="mono" style="font-size:18px; letter-spacing:.16em; color:{{structure}}">{a}</div>
             <div class="gap-16"></div>
             <div class="display" style="font-size:28px; line-height:1.2">{b}</div>
             <div class="gap-8"></div>
             <div class="mono" style="font-size:16.5px; color:{{ink-3}}; line-height:1.45">{c}</div>
           </div>''' for a, b, c in stages
    )
    body = f"""
    <div class="sheet">
      <div class="bar"></div>
      <div class="eyebrow">How it is built</div>
      <div class="gap-24"></div>
      <h2>One LangGraph state machine.<br>Every node writes its own audit rows.</h2>
      <div class="gap-40"></div>
      <div style="display:flex; gap:16px">{cells}</div>
      <div style="margin-top:auto">
      <div class="rule"></div>
      <div class="gap-24"></div>
      <div style="display:flex; gap:16px">
        <div style="flex:1">
          <div class="mono" style="font-size:18px; letter-spacing:.16em; color:{{structure}}">RESILIENT</div>
          <div class="gap-8"></div>
          <div style="font-size:24px; line-height:1.45; color:{{ink-2}}">
            Bounded retry with backoff on 429 and 5xx, per-call timeouts, and a
            deterministic fallback that degrades the decision instead of failing the request.
          </div>
        </div>
        <div style="flex:1">
          <div class="mono" style="font-size:18px; letter-spacing:.16em; color:{{structure}}">REPRODUCIBLE</div>
          <div class="gap-8"></div>
          <div style="font-size:24px; line-height:1.45; color:{{ink-2}}">
            A stub mode runs the whole pipeline with no API key, and the smoke suite
            asserts the product's own decisions, not mocks.
          </div>
        </div>
      </div>
      </div>
      <div class="gap-40"></div>
      <div class="foot"><span>INVOICEFLOW &middot; EXPLAINABLE AP</span><span>03 / 04</span></div>
    </div>
    """
    return page_html(body, fonts)


def outro_card(fonts: str) -> str:
    body = """
    <div class="sheet">
      <div class="bar"></div>
      <div class="eyebrow">Try it yourself</div>
      <div class="gap-32"></div>
      <h1 style="font-size:96px">Read why.</h1>
      <div class="gap-24"></div>
      <p style="font-size:32px; max-width:1380px">
        Upload an invoice. Watch four agents reason in writing. Read the rule that
        fired, the confidence that carried it, and the sentence behind it.
      </p>
      <div style="margin-top:auto">
        <div class="rule"></div>
        <div class="gap-32"></div>
        <div style="display:flex; align-items:flex-end; justify-content:space-between">
          <div class="mono" style="font-size:26px; line-height:1.8; color:{ink-3}">
            live &mdash; https://hermes-vm.tailfd1655.ts.net<br>
            source &mdash; github.com/DawnofGenX/invoiceflow<br>
            <span style="color:{settled}">MIT licensed &middot; bring your own key, or run it in stub mode</span>
          </div>
          <div style="flex:none; margin-bottom:-14px">{seal_large}</div>
        </div>
      </div>
      <div class="foot"><span>INVOICEFLOW &middot; EXPLAINABLE AP</span><span>04 / 04</span></div>
    </div>
    """.replace("{seal_large}", seal(150))
    return page_html(body, fonts)


CARDS = {
    "title": title_card,
    "problem": problem_card,
    "architecture": architecture_card,
    "outro": outro_card,
}


async def main_async(args: argparse.Namespace) -> int:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    fonts = ""
    if args.fonts:
        fonts = Path(args.fonts).read_text()
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True, args=["--no-sandbox", "--force-color-profile=srgb"]
        )
        page = await browser.new_page(
            viewport={"width": W, "height": H}, device_scale_factor=1
        )
        for name, fn in CARDS.items():
            await page.set_content(fn(fonts), wait_until="load")
            await page.evaluate("document.fonts.ready")
            await page.wait_for_timeout(350)
            path = out / f"card_{name}.png"
            await page.screenshot(path=str(path))
            print(f"{name}: {path} ({path.stat().st_size} bytes)")
        await browser.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/home/hermes/.hermes/cache/scratch/demo_take/cards")
    ap.add_argument("--fonts", default="", help="CSS file of inlined @font-face rules")
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
