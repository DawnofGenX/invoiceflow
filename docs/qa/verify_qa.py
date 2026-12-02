#!/usr/bin/env python3
"""
Independent QA gate verification script for InvoiceFlow UI/UX redesign.
Runs Playwright against http://localhost:3046 (with backend at http://127.0.0.1:8046),
collects screenshots, axe-core WCAG A/AA audits, overflow/console metrics,
and programmatic DOM checks for STEP 2 and STEP 2b.
"""
import json
import os
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_URL = "http://localhost:3046"
ROOT = Path("/home/hermes/invoiceflow-wt-verify4")
QA_DIR = ROOT / "qa"
SCREENS_DIR = QA_DIR / "screens"
AXE_DIR = QA_DIR / "axe"
AXE_JS_PATH = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
INVOICES_JSON = QA_DIR / "invoices.json"

WIDTHS = [390, 834, 1440]

# Pick awaiting_approval invoice id from qa/invoices.json
invoices = json.loads(INVOICES_JSON.read_text())
awaiting = [x for x in invoices if x.get("status") == "awaiting_approval"]
DETAIL_ID = awaiting[0]["id"] if awaiting else invoices[0]["id"]

ROUTES = [
    ("home", "/"),
    ("upload", "/upload"),
    ("approvals", "/approvals"),
    ("audit", "/audit"),
    ("invoice-detail", f"/invoices/{DETAIL_ID}"),
]


def classify_console_error(msg_text: str, url: str = "") -> str:
    lower = msg_text.lower()
    if any(
        k in lower
        for k in [
            "_next/webpack-hmr",
            "_next/hmr",
            "websocket",
            "hmr",
            "hot module",
        ]
    ):
        return "dev_hmr_noise"
    return "app_error"


def main():
    SCREENS_DIR.mkdir(parents=True, exist_ok=True)
    AXE_DIR.mkdir(parents=True, exist_ok=True)
    axe_source = AXE_JS_PATH.read_text(encoding="utf-8")

    results = {
        "base_url": BASE_URL,
        "detail_invoice_id": DETAIL_ID,
        "combinations": {},
        "design_claims": {},
        "step2b_defects": {},
        "summary": {},
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        for route_slug, route_path in ROUTES:
            for width in WIDTHS:
                key = f"{route_slug}-{width}"
                context = browser.new_context(viewport={"width": width, "height": 900})
                page = context.new_page()

                console_errors = []
                page_errors = []

                def on_console(msg):
                    if msg.type == "error":
                        text = msg.text
                        console_errors.append(
                            {
                                "text": text,
                                "location": str(msg.location),
                                "classification": classify_console_error(text),
                            }
                        )

                def on_pageerror(err):
                    text = str(err)
                    page_errors.append(
                        {
                            "text": text,
                            "classification": classify_console_error(text),
                        }
                    )

                page.on("console", on_console)
                page.on("pageerror", on_pageerror)

                url = f"{BASE_URL}{route_path}"
                page.goto(url, wait_until="networkidle", timeout=45000)
                page.wait_for_timeout(2500)

                # Screenshot
                screen_path = SCREENS_DIR / f"{key}.png"
                page.screenshot(path=str(screen_path), full_page=True)

                # CSS --paper check + overflow + region + ellipsis + Unread + separator check
                dom_metrics = page.evaluate(
                    """() => {
                    const docEl = document.documentElement;
                    const body = document.body;
                    const paperVar = getComputedStyle(docEl).getPropertyValue('--paper').trim();
                    const docOverflow = docEl.scrollWidth > docEl.clientWidth;
                    const bodyOverflow = body.scrollWidth > body.clientWidth;

                    // Find overflowing elements if docOverflow or bodyOverflow
                    const offenders = [];
                    if (docOverflow || bodyOverflow) {
                        const vw = docEl.clientWidth;
                        for (const el of document.querySelectorAll('*')) {
                            const r = el.getBoundingClientRect();
                            if (r.width > 0 && (r.right > vw + 0.5 || r.left < -0.5)) {
                                const chain = [];
                                let cur = el;
                                while (cur && cur.nodeType === 1) {
                                    const cs = getComputedStyle(cur);
                                    chain.push({
                                        tag: cur.tagName.toLowerCase(),
                                        cls: typeof cur.className === 'string' ? cur.className : '',
                                        overflowX: cs.overflowX,
                                        overflowY: cs.overflowY,
                                        rectRight: Math.round(cur.getBoundingClientRect().right * 100) / 100,
                                        clientWidth: cur.clientWidth,
                                        scrollWidth: cur.scrollWidth
                                    });
                                    cur = cur.parentElement;
                                }
                                offenders.push({
                                    tag: el.tagName.toLowerCase(),
                                    cls: typeof el.className === 'string' ? el.className : '',
                                    text: (el.innerText || '').slice(0, 60),
                                    right: Math.round(r.right * 100) / 100,
                                    left: Math.round(r.left * 100) / 100,
                                    vw,
                                    chain
                                });
                                if (offenders.length >= 15) break;
                            }
                        }
                    }

                    // role="region" scroll wrappers
                    const regions = Array.from(document.querySelectorAll('[role="region"]')).map(el => {
                        const cs = getComputedStyle(el);
                        return {
                            ariaLabel: el.getAttribute('aria-label'),
                            tabindex: el.getAttribute('tabindex'),
                            overflowX: cs.overflowX,
                            overflowY: cs.overflowY,
                            scrollWidth: el.scrollWidth,
                            clientWidth: el.clientWidth,
                            scrollHeight: el.scrollHeight,
                            clientHeight: el.clientHeight,
                        };
                    });

                    // Unread occurrences in rendered text
                    const bodyText = document.body.innerText || '';
                    const unreadMatches = [];
                    const reUnread = /\\b\\w*unread\\w*(?:\\s+\\w+)?/gi;
                    let m;
                    while ((m = reUnread.exec(bodyText)) !== null) {
                        unreadMatches.push(m[0]);
                    }

                    // All elements with computed text-overflow === 'ellipsis'
                    const ellipsisElements = [];
                    for (const el of document.querySelectorAll('*')) {
                        const cs = getComputedStyle(el);
                        if (cs.textOverflow === 'ellipsis') {
                            ellipsisElements.push({
                                tag: el.tagName.toLowerCase(),
                                cls: typeof el.className === 'string' ? el.className : '',
                                text: (el.innerText || el.textContent || '').trim().slice(0, 120),
                                scrollWidth: el.scrollWidth,
                                clientWidth: el.clientWidth,
                                clipped: el.scrollWidth > el.clientWidth,
                            });
                        }
                    }

                    // Header nav overlap & pipeline strip separator check
                    const header = document.querySelector('header');
                    let navItems = [];
                    let navOverlaps = [];
                    let stripSeparators = [];
                    if (header) {
                        const items = Array.from(header.querySelectorAll('a, button, [data-testid*="count"], .nav-counter, nav a, nav button, nav span'));
                        // Better: check direct nav links/buttons and any visible badge/counter spans
                        const interactive = Array.from(header.querySelectorAll('a, button')).filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && r.height > 0;
                        });
                        navItems = interactive.map(el => {
                            const r = el.getBoundingClientRect();
                            return {
                                tag: el.tagName.toLowerCase(),
                                text: (el.innerText || '').trim().replace(/\\s+/g, ' '),
                                left: Math.round(r.left * 100) / 100,
                                right: Math.round(r.right * 100) / 100,
                                top: Math.round(r.top * 100) / 100,
                                bottom: Math.round(r.bottom * 100) / 100,
                            };
                        });
                        for (let i = 0; i < navItems.length; i++) {
                            for (let j = i + 1; j < navItems.length; j++) {
                                const a = navItems[i], b = navItems[j];
                                const horiz = a.left < b.right - 0.5 && b.left < a.right - 0.5;
                                const vert = a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
                                if (horiz && vert) {
                                    navOverlaps.push([a, b]);
                                }
                            }
                        }
                        // Pipeline strip separator spans (glyph '·')
                        for (const sp of header.querySelectorAll('span')) {
                            if ((sp.textContent || '').trim() === '·') {
                                const cs = getComputedStyle(sp);
                                stripSeparators.push({
                                    text: sp.textContent,
                                    cls: typeof sp.className === 'string' ? sp.className : '',
                                    display: cs.display,
                                });
                            }
                        }
                    }

                    // All svg[role="img"] focusability check
                    const svgImgs = Array.from(document.querySelectorAll('svg[role="img"]')).map(el => ({
                        ariaLabel: el.getAttribute('aria-label'),
                        tabindex: el.getAttribute('tabindex'),
                        cls: el.getAttribute('class') || '',
                        inTable: !!el.closest('table'),
                        inRegisterRow: !!el.closest('tbody tr, [data-register-card]'),
                    }));

                    return {
                        paperVar,
                        docScrollWidth: docEl.scrollWidth,
                        docClientWidth: docEl.clientWidth,
                        docOverflow,
                        bodyScrollWidth: body.scrollWidth,
                        bodyClientWidth: body.clientWidth,
                        bodyOverflow,
                        offenders,
                        regions,
                        unreadMatches,
                        ellipsisElements,
                        navItemCount: navItems.length,
                        navOverlaps,
                        stripSeparators,
                        svgImgs,
                    };
                }"""
                )

                # Inject and run axe-core
                page.evaluate(axe_source)
                axe_res = page.evaluate(
                    """async () => {
                    return await axe.run(document, {
                        runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
                    });
                }"""
                )
                (AXE_DIR / f"{key}.json").write_text(json.dumps(axe_res, indent=2))

                violations_summary = []
                critical_serious_count = 0
                for v in axe_res.get("violations", []):
                    imp = v.get("impact")
                    if imp in ("critical", "serious"):
                        critical_serious_count += len(v.get("nodes", []))
                    violations_summary.append(
                        {
                            "id": v.get("id"),
                            "impact": imp,
                            "help": v.get("help"),
                            "node_count": len(v.get("nodes", [])),
                            "targets": [n.get("target") for n in v.get("nodes", [])],
                        }
                    )

                app_console_errors = [
                    e for e in console_errors if e["classification"] == "app_error"
                ]
                app_page_errors = [
                    e for e in page_errors if e["classification"] == "app_error"
                ]

                results["combinations"][key] = {
                    "route": route_path,
                    "width": width,
                    "screenshot": f"qa/screens/{key}.png",
                    "axe_file": f"qa/axe/{key}.json",
                    "axe_violations": violations_summary,
                    "axe_critical_serious_nodes": critical_serious_count,
                    "axe_critical_serious_rules": sum(
                        1
                        for v in violations_summary
                        if v["impact"] in ("critical", "serious")
                    ),
                    "console_errors": console_errors,
                    "page_errors": page_errors,
                    "app_error_count": len(app_console_errors) + len(app_page_errors),
                    "dom": dom_metrics,
                }

                # Route-specific detailed checks
                if route_slug == "home" and width == 1440:
                    results["design_claims"]["home_1440"] = page.evaluate(
                        """() => {
                        const table = document.querySelector('table');
                        if (!table) return { error: 'no table found' };
                        const headers = Array.from(table.querySelectorAll('thead th')).map(th => ({
                            text: th.innerText.trim(),
                            width: Math.round(th.getBoundingClientRect().width * 100) / 100,
                        }));
                        const rows = Array.from(table.querySelectorAll('tbody tr'));

                        // Find column indices
                        const idxOf = (label) => headers.findIndex(h => h.text.toUpperCase().includes(label));
                        const amountIdx = idxOf('AMOUNT');
                        const confIdx = idxOf('CONF');
                        const vendorIdx = idxOf('VENDOR');
                        const ruleIdx = idxOf('RULE');
                        const dispIdx = idxOf('DISPOSITION');

                        const amountChecks = [];
                        const confChecks = [];
                        const vendorChecks = [];
                        const ruleChecks = [];
                        const dispChecks = [];

                        for (const tr of rows) {
                            const tds = Array.from(tr.querySelectorAll('td'));
                            if (amountIdx >= 0 && tds[amountIdx]) {
                                const td = tds[amountIdx];
                                const target = td.querySelector('span, div') || td;
                                const cs = getComputedStyle(td);
                                const tcs = getComputedStyle(target);
                                const r = target.getBoundingClientRect();
                                const tdr = td.getBoundingClientRect();
                                amountChecks.push({
                                    text: td.innerText.trim(),
                                    tdTextAlign: cs.textAlign,
                                    targetTextAlign: tcs.textAlign,
                                    fontVariantNumeric: tcs.fontVariantNumeric,
                                    tdRight: Math.round(tdr.right * 100) / 100,
                                    targetRight: Math.round(r.right * 100) / 100,
                                });
                            }
                            if (confIdx >= 0 && tds[confIdx]) {
                                const td = tds[confIdx];
                                // confidence bar track
                                const bar = td.querySelector('[role="progressbar"], div > div');
                                const track = td.querySelector('div[class*="bg-"], div[style*="width"]') || bar;
                                // Get all nested divs with width >= 20
                                const tracks = Array.from(td.querySelectorAll('div')).filter(d => {
                                    const r = d.getBoundingClientRect();
                                    return r.height > 0 && r.height <= 12 && r.width >= 20;
                                });
                                const outerTrack = tracks[0];
                                if (outerTrack) {
                                    const r = outerTrack.getBoundingClientRect();
                                    confChecks.push({
                                        text: td.innerText.trim(),
                                        left: Math.round(r.left * 100) / 100,
                                        width: Math.round(r.width * 100) / 100,
                                    });
                                } else {
                                    confChecks.push({ text: td.innerText.trim(), noTrack: true });
                                }
                            }
                            if (vendorIdx >= 0 && tds[vendorIdx]) {
                                const td = tds[vendorIdx];
                                const spans = Array.from(td.querySelectorAll('a, span, div')).filter(el => el.innerText && el.innerText.trim().length > 0);
                                const nameEl = spans[0] || td;
                                vendorChecks.push({
                                    text: nameEl.innerText.trim(),
                                    scrollWidth: nameEl.scrollWidth,
                                    clientWidth: nameEl.clientWidth,
                                    truncated: nameEl.scrollWidth > nameEl.clientWidth,
                                });
                            }
                            if (ruleIdx >= 0 && tds[ruleIdx]) {
                                const td = tds[ruleIdx];
                                const tokenEl = td.querySelector('span, code') || td;
                                const cs = getComputedStyle(tokenEl);
                                // Check line break positions via Range on text nodes
                                const text = tokenEl.textContent || '';
                                const lines = [];
                                const range = document.createRange();
                                const walker = document.createTreeWalker(tokenEl, NodeFilter.SHOW_TEXT);
                                let tn;
                                while ((tn = walker.nextNode())) {
                                    for (let i = 0; i < tn.length; i++) {
                                        range.setStart(tn, i);
                                        range.setEnd(tn, i + 1);
                                        const rects = range.getClientRects();
                                        if (rects.length > 0) {
                                            const top = Math.round(rects[0].top);
                                            if (lines.length === 0 || Math.abs(lines[lines.length - 1].top - top) > 3) {
                                                lines.push({ top, chars: tn.textContent[i] });
                                            } else {
                                                lines[lines.length - 1].chars += tn.textContent[i];
                                            }
                                        }
                                    }
                                }
                                ruleChecks.push({
                                    text: text.trim(),
                                    scrollWidth: tokenEl.scrollWidth,
                                    clientWidth: tokenEl.clientWidth,
                                    tdScrollWidth: td.scrollWidth,
                                    tdClientWidth: td.clientWidth,
                                    textOverflow: cs.textOverflow,
                                    wordBreak: cs.wordBreak,
                                    overflowWrap: cs.overflowWrap,
                                    lines: lines.map(l => l.chars),
                                });
                            }
                            if (dispIdx >= 0 && tds[dispIdx]) {
                                const td = tds[dispIdx];
                                const badge = td.querySelector('span, div') || td;
                                const tdr = td.getBoundingClientRect();
                                const tdcs = getComputedStyle(td);
                                const padRight = parseFloat(tdcs.paddingRight) || 0;
                                const contentRight = tdr.right - padRight;
                                const br = badge.getBoundingClientRect();
                                dispChecks.push({
                                    text: badge.innerText.trim(),
                                    badgeScrollWidth: badge.scrollWidth,
                                    badgeClientWidth: badge.clientWidth,
                                    badgeRight: Math.round(br.right * 100) / 100,
                                    cellContentRight: Math.round(contentRight * 100) / 100,
                                    fitsInCell: badge.scrollWidth <= badge.clientWidth && br.right <= contentRight + 0.5,
                                });
                            }
                        }

                        // Register paper panel vs aside vertical alignment
                        const main = document.querySelector('main');
                        const panels = Array.from(document.querySelectorAll('.paper-panel, main > div > div, aside'));
                        const aside = document.querySelector('aside');
                        const mainPanel = aside ? aside.previousElementSibling : null;
                        const layoutAlignment = aside && mainPanel ? {
                            panelTop: Math.round(mainPanel.getBoundingClientRect().top * 100) / 100,
                            panelBottom: Math.round(mainPanel.getBoundingClientRect().bottom * 100) / 100,
                            panelHeight: Math.round(mainPanel.getBoundingClientRect().height * 100) / 100,
                            asideTop: Math.round(aside.getBoundingClientRect().top * 100) / 100,
                            asideBottom: Math.round(aside.getBoundingClientRect().bottom * 100) / 100,
                            asideHeight: Math.round(aside.getBoundingClientRect().height * 100) / 100,
                        } : null;

                        return {
                            headers,
                            rowCount: rows.length,
                            amountChecks,
                            confChecks,
                            vendorChecks,
                            ruleChecks,
                            dispChecks,
                            layoutAlignment,
                        };
                    }"""
                    )

                if route_slug == "home" and width == 390:
                    results["design_claims"]["home_390"] = page.evaluate(
                        """() => {
                        const search = document.querySelector('input[type="search"], input[placeholder*="Search" i], input[aria-label*="Search" i]');
                        const details = document.querySelector('details');
                        const detailsSummary = details ? details.querySelector('summary') : null;
                        const sr = search ? search.getBoundingClientRect() : null;
                        const dr = details ? details.getBoundingClientRect() : null;
                        return {
                            searchPresent: !!search,
                            searchVisible: !!(sr && sr.width > 0 && sr.height > 0),
                            searchRect: sr ? { width: Math.round(sr.width), height: Math.round(sr.height) } : null,
                            filtersDetailsPresent: !!details,
                            filtersDetailsVisible: !!(dr && dr.width > 0 && dr.height > 0),
                            filtersSummaryText: detailsSummary ? detailsSummary.innerText.trim() : null,
                        };
                    }"""
                    )

                if route_slug == "upload" and width == 1440:
                    results["design_claims"]["upload_1440"] = page.evaluate(
                        """() => {
                        const fileInput = document.querySelector('input[type="file"]');
                        const dropZone = document.querySelector('[role="button"], label[for], [data-testid*="drop"]') || (fileInput ? fileInput.closest('label, div, section') : null);
                        const allButtons = Array.from(document.querySelectorAll('button, [role="button"], label')).map(el => ({
                            tag: el.tagName.toLowerCase(),
                            role: el.getAttribute('role'),
                            ariaLabel: el.getAttribute('aria-label'),
                            ariaLabelledBy: el.getAttribute('aria-labelledby'),
                            text: (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 120),
                        }));
                        return {
                            fileInputAriaLabel: fileInput ? fileInput.getAttribute('aria-label') : null,
                            interactiveElements: allButtons,
                        };
                    }"""
                    )

                if route_slug == "approvals" and width == 1440:
                    results["design_claims"]["approvals_1440"] = page.evaluate(
                        """() => {
                        const text = document.body.innerText || '';
                        const hasThresholdFigure = /threshold figure/i.test(text);
                        // Check cards for repeated sentences
                        const cards = Array.from(document.querySelectorAll('article, [class*="paper-panel"]'));
                        const cardDetails = cards.map(c => {
                            const t = c.innerText || '';
                            const sentences = t.split(/[.!?\\n]+/).map(s => s.trim()).filter(s => s.length > 20);
                            const seen = new Set();
                            const dupes = [];
                            for (const s of sentences) {
                                if (seen.has(s)) dupes.push(s);
                                seen.add(s);
                            }
                            return {
                                snippet: t.slice(0, 120).replace(/\\n/g, ' | '),
                                duplicateSentences: dupes,
                                hasThresholdFigure: /threshold figure/i.test(t),
                            };
                        });
                        const encodedLines = Array.from(document.querySelectorAll('[class*="encoded"], [data-encoded-line], .font-mono')).map(el => ({
                            text: (el.innerText || '').trim(),
                            textOverflow: getComputedStyle(el).textOverflow,
                            scrollWidth: el.scrollWidth,
                            clientWidth: el.clientWidth,
                        }));
                        return {
                            hasThresholdFigure,
                            cardCount: cards.length,
                            cardDetails,
                            encodedLineSample: encodedLines.slice(0, 15),
                        };
                    }"""
                    )

                if route_slug == "audit":
                    audit_data = page.evaluate(
                        """() => {
                        // Timestamps check (HH:MM:SS vs AM/PM)
                        const bodyText = document.body.innerText || '';
                        const amPmMatches = bodyText.match(/\\b\\d{1,2}:\\d{2}(?::\\d{2})?\\s*(?:AM|PM)\\b/gi) || [];
                        const h24Matches = bodyText.match(/\\b(?:[01]\\d|2[0-3]):[0-5]\\d:[0-5]\\d\\b/g) || [];

                        // #audit-invoice-select
                        const sel = document.querySelector('#audit-invoice-select');
                        let selectMetrics = null;
                        if (sel) {
                            const r = sel.getBoundingClientRect();
                            const cs = getComputedStyle(sel);
                            const parent = sel.parentElement;
                            const chevron = parent ? parent.querySelector('svg') : null;
                            const cr = chevron ? chevron.getBoundingClientRect() : null;
                            const selectedText = sel.options && sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex].text : '';
                            selectMetrics = {
                                width: Math.round(r.width * 100) / 100,
                                height: Math.round(r.height * 100) / 100,
                                paddingRight: parseFloat(cs.paddingRight),
                                selectedText,
                                chevronLeft: cr ? Math.round(cr.left * 100) / 100 : null,
                                selectRight: Math.round(r.right * 100) / 100,
                                textClearanceRight: cr ? Math.round((r.right - cr.left) * 100) / 100 : null,
                            };
                        }

                        // BarRow labels (horizontal bars on audit page)
                        // Find bar rows by looking for grid/flex rows with progress bars or rule labels
                        const barLabels = [];
                        for (const el of document.querySelectorAll('div, span')) {
                            const t = (el.innerText || '').trim();
                            if (el.children.length === 0 && /^[a-z0-9_]+$/.test(t) && t.includes('_')) {
                                const cs = getComputedStyle(el);
                                barLabels.push({
                                    text: t,
                                    tag: el.tagName.toLowerCase(),
                                    cls: typeof el.className === 'string' ? el.className : '',
                                    scrollWidth: el.scrollWidth,
                                    clientWidth: el.clientWidth,
                                    textOverflow: cs.textOverflow,
                                    clipped: el.scrollWidth > el.clientWidth,
                                });
                            }
                        }

                        return {
                            amPmMatches,
                            h24Count: h24Matches.length,
                            h24Sample: h24Matches.slice(0, 6),
                            selectMetrics,
                            barLabels,
                        };
                    }"""
                    )
                    results["design_claims"][f"audit_{width}"] = audit_data

                if route_slug == "invoice-detail":
                    detail_data = page.evaluate(
                        """() => {
                        const ths = Array.from(document.querySelectorAll('table th')).map(th => ({
                            text: th.innerText.trim(),
                            width: Math.round(th.getBoundingClientRect().width * 100) / 100,
                        }));

                        // Decision-lines / reasoning region
                        const regions = Array.from(document.querySelectorAll('[role="region"]')).map(el => ({
                            ariaLabel: el.getAttribute('aria-label'),
                            scrollHeight: el.scrollHeight,
                            clientHeight: el.clientHeight,
                            scrollWidth: el.scrollWidth,
                            clientWidth: el.clientWidth,
                            overflowY: getComputedStyle(el).overflowY,
                            overflowX: getComputedStyle(el).overflowX,
                            tabindex: el.getAttribute('tabindex'),
                        }));

                        // EncodedLine / rule token elements
                        const ruleTokens = [];
                        for (const el of document.querySelectorAll('*')) {
                            if (el.children.length === 0) {
                                const t = (el.textContent || '').trim();
                                if (t.includes('new_vendor_verification') || t.includes('new_vendor') || t.includes('RULE')) {
                                    const cs = getComputedStyle(el);
                                    ruleTokens.push({
                                        tag: el.tagName.toLowerCase(),
                                        cls: typeof el.className === 'string' ? el.className : '',
                                        text: t.slice(0, 120),
                                        textOverflow: cs.textOverflow,
                                        scrollWidth: el.scrollWidth,
                                        clientWidth: el.clientWidth,
                                        clipped: el.scrollWidth > el.clientWidth,
                                    });
                                }
                            }
                        }

                        // Hero seal check
                        const svgImgs = Array.from(document.querySelectorAll('svg[role="img"]'));
                        const focusableSvgs = svgImgs.filter(s => s.getAttribute('tabindex') === '0');
                        let heroFocusResult = null;
                        if (focusableSvgs.length > 0) {
                            const hero = focusableSvgs[0];
                            hero.focus();
                            const isActive = document.activeElement === hero;
                            const cs = getComputedStyle(hero);
                            heroFocusResult = {
                                focusableSvgCount: focusableSvgs.length,
                                totalSvgImgCount: svgImgs.length,
                                ariaLabel: hero.getAttribute('aria-label'),
                                isActiveAfterFocus: isActive,
                                outlineWidth: cs.outlineWidth,
                                outlineStyle: cs.outlineStyle,
                                outlineColor: cs.outlineColor,
                                boxShadow: cs.boxShadow,
                            };
                        } else {
                            heroFocusResult = {
                                focusableSvgCount: 0,
                                totalSvgImgCount: svgImgs.length,
                            };
                        }

                        return {
                            ths,
                            regions,
                            ruleTokens,
                            heroFocusResult,
                        };
                    }"""
                    )

                    # Also test keyboard Tab focus-visible on hero seal at 1440
                    if width == 1440:
                        # Blur first, then Tab until hero seal is focused (up to 60 tabs)
                        page.evaluate("document.activeElement && document.activeElement.blur()")
                        tabbed_hero = None
                        for step in range(60):
                            page.keyboard.press("Tab")
                            info = page.evaluate(
                                """() => {
                                const el = document.activeElement;
                                if (!el) return null;
                                if (el.tagName.toLowerCase() === 'svg' && el.getAttribute('role') === 'img') {
                                    const cs = getComputedStyle(el);
                                    return {
                                        found: true,
                                        ariaLabel: el.getAttribute('aria-label'),
                                        outlineWidth: cs.outlineWidth,
                                        outlineStyle: cs.outlineStyle,
                                        outlineColor: cs.outlineColor,
                                    };
                                }
                                return null;
                            }"""
                            )
                            if info and info.get("found"):
                                info["tabSteps"] = step + 1
                                tabbed_hero = info
                                break
                        detail_data["heroKeyboardTabResult"] = tabbed_hero

                    results["design_claims"][f"invoice_detail_{width}"] = detail_data

                context.close()

        # Also check ConfirmationSlip on /upload by doing an actual test upload in an isolated check?
        # Wait: let's NOT mutate the DB before checking if ConfirmationSlip is tested, OR we can upload a sample file at the very end?
        # Wait: uploading adds an 11th invoice to run.db, which is fine AFTER we captured the 15 screenshots!
        # Let's check ConfirmationSlip after all 15 screenshots are captured!
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(f"{BASE_URL}/upload", wait_until="networkidle", timeout=45000)
        page.wait_for_timeout(1500)
        sample_pdf = ROOT / "backend" / "demo-data" / "sample_invoices" / "invoice_new_vendor.pdf"
        if not sample_pdf.exists():
            # find any sample pdf
            samples = list((ROOT / "backend" / "demo-data" / "sample_invoices").glob("*"))
            sample_pdf = samples[0] if samples else None
        if sample_pdf and sample_pdf.exists():
            file_input = page.locator('input[type="file"]')
            file_input.set_input_files(str(sample_pdf))
            # Check if there's a submit button or auto-upload
            submit_btn = page.locator('button[type="submit"], button:has-text("Process"), button:has-text("Upload")')
            if submit_btn.count() > 0:
                try:
                    submit_btn.first.click(timeout=3000)
                except Exception:
                    pass
            # Wait for confirmation slip / EncodedLine
            page.wait_for_timeout(6000)
            slip_check = page.evaluate(
                """() => {
                const bodyText = document.body.innerText || '';
                const encoded = Array.from(document.querySelectorAll('*')).filter(el => {
                    const cls = typeof el.className === 'string' ? el.className : '';
                    return cls.includes('font-mono') || (el.textContent || '').includes('RULE');
                }).map(el => ({
                    tag: el.tagName.toLowerCase(),
                    text: (el.textContent || '').trim().slice(0, 140),
                    textOverflow: getComputedStyle(el).textOverflow,
                    scrollWidth: el.scrollWidth,
                    clientWidth: el.clientWidth,
                    clipped: el.scrollWidth > el.clientWidth,
                }));
                const ellipsis = Array.from(document.querySelectorAll('*')).filter(el => getComputedStyle(el).textOverflow === 'ellipsis').map(el => ({
                    text: (el.textContent || '').trim().slice(0, 100),
                    clipped: el.scrollWidth > el.clientWidth,
                }));
                return {
                    hasSlipText: /RULE|DISPOSITION|STAMPED RECEIPT/i.test(bodyText),
                    encodedSample: encoded.slice(0, 15),
                    ellipsis,
                };
            }"""
            )
            results["design_claims"]["upload_confirmation_slip"] = slip_check
            page.screenshot(path=str(SCREENS_DIR / "upload-confirmation-1440.png"), full_page=True)
        context.close()

        browser.close()

    # Summarize gate metrics
    total_crit_serious_rules = sum(
        c["axe_critical_serious_rules"] for c in results["combinations"].values()
    )
    total_crit_serious_nodes = sum(
        c["axe_critical_serious_nodes"] for c in results["combinations"].values()
    )
    overflow_failures = [
        k
        for k, c in results["combinations"].items()
        if c["dom"]["docOverflow"] or c["dom"]["bodyOverflow"]
    ]
    app_errors = sum(c["app_error_count"] for c in results["combinations"].values())

    results["summary"] = {
        "combinations_tested": len(results["combinations"]),
        "axe_critical_serious_rules_total": total_crit_serious_rules,
        "axe_critical_serious_nodes_total": total_crit_serious_nodes,
        "page_overflow_failures": overflow_failures,
        "page_overflow_failure_count": len(overflow_failures),
        "console_app_errors_total": app_errors,
    }

    (QA_DIR / "metrics.json").write_text(json.dumps(results, indent=2))
    print("SUMMARY:", json.dumps(results["summary"], indent=2))


if __name__ == "__main__":
    main()
