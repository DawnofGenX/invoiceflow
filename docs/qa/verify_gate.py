#!/usr/bin/env python3
"""Independent QA verification script for InvoiceFlow release gate (verify6)."""
import json
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_URL = "http://localhost:3060"
ROOT = Path("/home/hermes/invoiceflow-wt-verify6")
QA_DIR = ROOT / "qa"
SCREENS_DIR = QA_DIR / "screens"
AXE_DIR = QA_DIR / "axe"
AXE_JS_PATH = ROOT / "frontend/node_modules/axe-core/axe.min.js"
SAMPLE_PDF = ROOT / "backend/demo-data/sample_invoices/sample-new-vendor.pdf"


def pick_detail_id() -> str:
    data = json.loads((QA_DIR / "invoices.json").read_text())
    invs = data if isinstance(data, list) else data.get("invoices", data.get("items", []))
    for inv in invs:
        if inv.get("status") == "awaiting_approval":
            return inv["id"]
    raise RuntimeError("No awaiting_approval invoice found in qa/invoices.json")


def classify_console_error(text: str) -> str:
    low = text.lower()
    if "_next/hmr" in low or "webpack-hmr" in low or "hot-reloader" in low:
        return "dev_hmr"
    if "websocket" in low and ("3060" in low or "hmr" in low):
        return "dev_hmr"
    return "app"


def main() -> None:
    SCREENS_DIR.mkdir(parents=True, exist_ok=True)
    AXE_DIR.mkdir(parents=True, exist_ok=True)

    detail_id = pick_detail_id()
    axe_source = AXE_JS_PATH.read_text(encoding="utf-8")

    routes = [
        ("home", "/"),
        ("upload", "/upload"),
        ("approvals", "/approvals"),
        ("audit", "/audit"),
        ("invoice-detail", f"/invoices/{detail_id}"),
    ]
    widths = [
        (390, 844),
        (834, 1080),
        (1440, 900),
    ]

    metrics = {
        "detail_id": detail_id,
        "base_url": BASE_URL,
        "combinations": {},
        "step2a_polish": {},
        "step2c_design_claims": {},
    }
    extras = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        for route_name, route_path in routes:
            for width, height in widths:
                key = f"{route_name}-{width}"
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()

                console_errors = []
                page_errors = []

                def on_console(msg):
                    if msg.type == "error":
                        txt = msg.text
                        console_errors.append({
                            "text": txt,
                            "classification": classify_console_error(txt),
                        })

                def on_pageerror(err):
                    txt = str(err)
                    page_errors.append({
                        "text": txt,
                        "classification": classify_console_error(txt),
                    })

                page.on("console", on_console)
                page.on("pageerror", on_pageerror)

                url = f"{BASE_URL}{route_path}"
                page.goto(url, wait_until="networkidle", timeout=45000)
                page.wait_for_timeout(2500)

                screen_path = SCREENS_DIR / f"{key}.png"
                page.screenshot(path=str(screen_path), full_page=True)

                dom_info = page.evaluate("""() => {
                    const docEl = document.documentElement;
                    const body = document.body;
                    const paperVar = getComputedStyle(docEl).getPropertyValue('--paper').trim();
                    const docSW = docEl.scrollWidth;
                    const docCW = docEl.clientWidth;
                    const bodySW = body.scrollWidth;
                    const bodyCW = body.clientWidth;

                    const offenders = [];
                    if (docSW > docCW || bodySW > bodyCW) {
                        for (const el of document.querySelectorAll('*')) {
                            const r = el.getBoundingClientRect();
                            if (r.right > docCW + 0.5 || r.left < -0.5) {
                                const chain = [];
                                let cur = el;
                                while (cur && chain.length < 6) {
                                    const cs = getComputedStyle(cur);
                                    chain.push({
                                        tag: cur.tagName.toLowerCase(),
                                        cls: typeof cur.className === 'string' ? cur.className : '',
                                        overflowX: cs.overflowX,
                                        overflowY: cs.overflowY,
                                    });
                                    cur = cur.parentElement;
                                }
                                offenders.push({
                                    tag: el.tagName.toLowerCase(),
                                    cls: typeof el.className === 'string' ? el.className : '',
                                    rect: { left: r.left, right: r.right, width: r.width },
                                    chain,
                                });
                                if (offenders.length >= 10) break;
                            }
                        }
                    }

                    const regions = Array.from(document.querySelectorAll('[role="region"]')).map((el) => {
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

                    const ellipsisEls = [];
                    for (const el of document.querySelectorAll('*')) {
                        const cs = getComputedStyle(el);
                        if (cs.textOverflow === 'ellipsis') {
                            const txt = (el.textContent || '').trim();
                            const clipped = el.scrollWidth > el.clientWidth + 0.5;
                            if (txt && (clipped || txt.includes('_'))) {
                                ellipsisEls.push({
                                    tag: el.tagName.toLowerCase(),
                                    cls: typeof el.className === 'string' ? el.className : '',
                                    text: txt.slice(0, 120),
                                    clipped,
                                    scrollWidth: el.scrollWidth,
                                    clientWidth: el.clientWidth,
                                });
                            }
                        }
                    }

                    const bodyText = body.innerText || '';
                    const unreadMatches = [];
                    const re = /\\b\\w*unread\\w*(?:\\s+\\w+)?/gi;
                    let m;
                    while ((m = re.exec(bodyText)) !== null) {
                        const start = Math.max(0, m.index - 20);
                        const end = Math.min(bodyText.length, m.index + m[0].length + 20);
                        unreadMatches.push({
                            match: m[0],
                            context: bodyText.slice(start, end).replace(/\\s+/g, ' '),
                        });
                    }

                    const header = document.querySelector('header');
                    let navOverlaps = [];
                    let navItems = [];
                    if (header) {
                        navItems = Array.from(header.querySelectorAll('a, button')).map((a) => {
                            const r = a.getBoundingClientRect();
                            return {
                                tag: a.tagName.toLowerCase(),
                                text: (a.innerText || '').trim().replace(/\\s+/g, ' '),
                                rect: {
                                    left: Math.round(r.left * 100) / 100,
                                    top: Math.round(r.top * 100) / 100,
                                    right: Math.round(r.right * 100) / 100,
                                    bottom: Math.round(r.bottom * 100) / 100,
                                    width: Math.round(r.width * 100) / 100,
                                    height: Math.round(r.height * 100) / 100,
                                }
                            };
                        }).filter(x => x.rect.width > 0 && x.rect.height > 0);
                        for (let i = 0; i < navItems.length; i++) {
                            for (let j = i + 1; j < navItems.length; j++) {
                                const a = navItems[i].rect;
                                const b = navItems[j].rect;
                                const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
                                const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
                                if (overlapX > 0.5 && overlapY > 0.5) {
                                    navOverlaps.push({ a: navItems[i], b: navItems[j] });
                                }
                            }
                        }
                    }

                    return {
                        paperVar,
                        docScrollWidth: docSW,
                        docClientWidth: docCW,
                        bodyScrollWidth: bodySW,
                        bodyClientWidth: bodyCW,
                        overflowFail: (docSW > docCW) || (bodySW > bodyCW),
                        offenders,
                        regions,
                        ellipsisEls,
                        unreadMatches,
                        navOverlaps,
                        navItemCount: navItems.length,
                    };
                }""")

                page.evaluate(axe_source)
                axe_res = page.evaluate("""async () => {
                    return await axe.run(document, {
                        runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
                    });
                }""")
                (AXE_DIR / f"{key}.json").write_text(json.dumps(axe_res, indent=2))

                violations = axe_res.get("violations", [])
                by_impact = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0, "other": 0}
                violation_summary = []
                for v in violations:
                    imp = v.get("impact") or "other"
                    by_impact[imp if imp in by_impact else "other"] += 1
                    violation_summary.append({
                        "id": v.get("id"),
                        "impact": imp,
                        "description": v.get("description"),
                        "nodes": len(v.get("nodes", [])),
                        "targets": [n.get("target") for n in v.get("nodes", [])[:10]],
                    })

                app_console_errs = [e for e in console_errors if e["classification"] == "app"]
                app_page_errs = [e for e in page_errors if e["classification"] == "app"]

                metrics["combinations"][key] = {
                    "route": route_path,
                    "width": width,
                    "height": height,
                    "paperVar": dom_info["paperVar"],
                    "docScrollWidth": dom_info["docScrollWidth"],
                    "docClientWidth": dom_info["docClientWidth"],
                    "bodyScrollWidth": dom_info["bodyScrollWidth"],
                    "bodyClientWidth": dom_info["bodyClientWidth"],
                    "overflowFail": dom_info["overflowFail"],
                    "offenders": dom_info["offenders"],
                    "regions": dom_info["regions"],
                    "ellipsisEls": dom_info["ellipsisEls"],
                    "unreadMatches": dom_info["unreadMatches"],
                    "navOverlaps": dom_info["navOverlaps"],
                    "navItemCount": dom_info["navItemCount"],
                    "consoleErrors": console_errors,
                    "pageErrors": page_errors,
                    "appErrorCount": len(app_console_errs) + len(app_page_errs),
                    "axeCounts": by_impact,
                    "axeViolations": violation_summary,
                }

                if route_name == "home" and width == 1440:
                    home1440 = page.evaluate("""() => {
                        const rows = Array.from(document.querySelectorAll('table tbody tr'));
                        const headers = Array.from(document.querySelectorAll('table thead th')).map(th => th.innerText.trim());
                        const moneyIdx = headers.findIndex(h => /AMOUNT|MONEY/i.test(h));
                        const vendorIdx = headers.findIndex(h => /VENDOR/i.test(h));
                        const confIdx = headers.findIndex(h => /CONF/i.test(h));
                        const ruleIdx = headers.findIndex(h => /RULE/i.test(h));
                        const dispIdx = headers.findIndex(h => /DISPOSITION|STATUS/i.test(h));

                        const moneyCells = [];
                        const vendorCells = [];
                        const confBars = [];
                        const ruleCells = [];
                        const dispositionBadges = [];

                        for (const tr of rows) {
                            const tds = Array.from(tr.querySelectorAll('td'));
                            if (moneyIdx >= 0 && tds[moneyIdx]) {
                                const td = tds[moneyIdx];
                                const cs = getComputedStyle(td);
                                const r = td.getBoundingClientRect();
                                moneyCells.push({
                                    text: td.innerText.trim(),
                                    textAlign: cs.textAlign,
                                    fontVariantNumeric: cs.fontVariantNumeric,
                                    right: Math.round(r.right * 100) / 100,
                                });
                            }
                            if (vendorIdx >= 0 && tds[vendorIdx]) {
                                const td = tds[vendorIdx];
                                const inner = td.querySelector('a, span, div') || td;
                                vendorCells.push({
                                    text: td.innerText.trim(),
                                    tdScrollWidth: td.scrollWidth,
                                    tdClientWidth: td.clientWidth,
                                    innerScrollWidth: inner.scrollWidth,
                                    innerClientWidth: inner.clientWidth,
                                    truncated: inner.scrollWidth > inner.clientWidth + 0.5 || td.scrollWidth > td.clientWidth + 0.5,
                                });
                            }
                            if (confIdx >= 0 && tds[confIdx]) {
                                const td = tds[confIdx];
                                const candidates = Array.from(td.querySelectorAll('span, div'));
                                const track = candidates.find(el => {
                                    const r = el.getBoundingClientRect();
                                    return r.width >= 20 && r.width <= 80 && r.height >= 2 && r.height <= 12;
                                });
                                if (track) {
                                    const r = track.getBoundingClientRect();
                                    confBars.push({
                                        left: Math.round(r.left * 100) / 100,
                                        width: Math.round(r.width * 100) / 100,
                                    });
                                }
                            }
                            if (ruleIdx >= 0 && tds[ruleIdx]) {
                                const td = tds[ruleIdx];
                                const txt = td.innerText.trim();
                                const tokenEl = td.querySelector('span, code') || td;
                                const cs = getComputedStyle(tokenEl);
                                const lines = [];
                                const walker = document.createTreeWalker(tokenEl, NodeFilter.SHOW_TEXT);
                                let node;
                                let currentTop = null;
                                let currentLine = '';
                                while ((node = walker.nextNode())) {
                                    const val = node.nodeValue || '';
                                    for (let i = 0; i < val.length; i++) {
                                        const range = document.createRange();
                                        range.setStart(node, i);
                                        range.setEnd(node, i + 1);
                                        const rect = range.getBoundingClientRect();
                                        if (currentTop === null || Math.abs(rect.top - currentTop) > 3) {
                                            if (currentLine) lines.push(currentLine);
                                            currentLine = val[i];
                                            currentTop = rect.top;
                                        } else {
                                            currentLine += val[i];
                                        }
                                    }
                                }
                                if (currentLine) lines.push(currentLine);
                                ruleCells.push({
                                    text: txt,
                                    tdScrollWidth: td.scrollWidth,
                                    tdClientWidth: td.clientWidth,
                                    elScrollWidth: tokenEl.scrollWidth,
                                    elClientWidth: tokenEl.clientWidth,
                                    textOverflow: cs.textOverflow,
                                    lines,
                                    breaksOnlyAtUnderscore: lines.length <= 1 || lines.slice(0, -1).every(l => l.endsWith('_')),
                                });
                            }
                            if (dispIdx >= 0 && tds[dispIdx]) {
                                const td = tds[dispIdx];
                                const tdRect = td.getBoundingClientRect();
                                const tdCs = getComputedStyle(td);
                                const cellContentRight = tdRect.right - parseFloat(tdCs.paddingRight || '0') - parseFloat(tdCs.borderRightWidth || '0');
                                const cellContentLeft = tdRect.left + parseFloat(tdCs.paddingLeft || '0') + parseFloat(tdCs.borderLeftWidth || '0');
                                const badge = td.querySelector('span');
                                if (badge) {
                                    const br = badge.getBoundingClientRect();
                                    dispositionBadges.push({
                                        text: badge.innerText.trim(),
                                        badgeScrollWidth: badge.scrollWidth,
                                        badgeClientWidth: badge.clientWidth,
                                        badgeLeft: Math.round(br.left * 100) / 100,
                                        badgeRight: Math.round(br.right * 100) / 100,
                                        cellContentLeft: Math.round(cellContentLeft * 100) / 100,
                                        cellContentRight: Math.round(cellContentRight * 100) / 100,
                                        fits: badge.scrollWidth <= badge.clientWidth + 0.5 && br.right <= cellContentRight + 0.5 && br.left >= cellContentLeft - 0.5,
                                    });
                                }
                            }
                        }

                        const aside = document.querySelector('aside');
                        let panelRect = null;
                        let asideRect = null;
                        if (aside && aside.parentElement) {
                            const children = Array.from(aside.parentElement.children);
                            if (children.length >= 2) {
                                const firstPanel = children[0].querySelector('[class*="bg-paper"], section') || children[0];
                                const asidePanel = aside.querySelector('[class*="bg-paper"]') || aside;
                                const pr = firstPanel.getBoundingClientRect();
                                const ar = asidePanel.getBoundingClientRect();
                                panelRect = { top: Math.round(pr.top * 100)/100, bottom: Math.round(pr.bottom * 100)/100, height: Math.round(pr.height * 100)/100 };
                                asideRect = { top: Math.round(ar.top * 100)/100, bottom: Math.round(ar.bottom * 100)/100, height: Math.round(ar.height * 100)/100 };
                            }
                        }

                        const rowSeals = Array.from(document.querySelectorAll('svg[role="img"]')).map(s => ({
                            ariaLabel: s.getAttribute('aria-label'),
                            tabindex: s.getAttribute('tabindex'),
                        }));

                        return {
                            headers,
                            rowCount: rows.length,
                            moneyCells,
                            vendorCells,
                            confBars,
                            ruleCells,
                            dispositionBadges,
                            panelRect,
                            asideRect,
                            rowSealsTotal: rowSeals.length,
                            rowSealsWithTabindex: rowSeals.filter(s => s.tabindex !== null).length,
                        };
                    }""")
                    metrics["step2c_design_claims"]["home_1440"] = home1440

                if route_name == "home" and width == 390:
                    home390 = page.evaluate("""() => {
                        const search = document.querySelector('input[type="search"], input[placeholder*="Search" i], input[aria-label*="Search" i], input');
                        const searchRect = search ? search.getBoundingClientRect() : null;
                        const details = Array.from(document.querySelectorAll('details')).map(d => ({
                            open: d.open,
                            summaryText: d.querySelector('summary')?.innerText.trim(),
                            visible: d.getBoundingClientRect().width > 0 && d.getBoundingClientRect().height > 0,
                        }));
                        return {
                            searchVisible: searchRect ? (searchRect.width > 0 && searchRect.height > 0) : false,
                            searchRect: searchRect ? { width: Math.round(searchRect.width * 100)/100, height: Math.round(searchRect.height * 100)/100 } : null,
                            details,
                        };
                    }""")
                    metrics["step2c_design_claims"]["home_390"] = home390

                if route_name == "upload" and width == 1440:
                    upload1440 = page.evaluate("""() => {
                        const drop = Array.from(document.querySelectorAll('[role="button"]')).find(el => /drop|pdf|upload|file/i.test(el.innerText || ''));
                        if (!drop) return { found: false };
                        return {
                            found: true,
                            ariaLabel: drop.getAttribute('aria-label'),
                            ariaLabelledBy: drop.getAttribute('aria-labelledby'),
                            visibleText: (drop.innerText || '').trim().slice(0, 200),
                        };
                    }""")
                    metrics["step2c_design_claims"]["upload_1440"] = upload1440

                if route_name == "approvals" and width == 1440:
                    approvals1440 = page.evaluate("""() => {
                        const text = document.body.innerText || '';
                        const hasThresholdFigure = /Threshold figure/i.test(text);
                        const cards = Array.from(document.querySelectorAll('article, section, div[class*="border"]'));
                        const repeatedSentences = [];
                        for (const card of cards) {
                            const ps = Array.from(card.querySelectorAll('p')).map(p => p.innerText.trim()).filter(t => t.length > 25);
                            const seen = new Set();
                            for (const t of ps) {
                                if (seen.has(t)) repeatedSentences.push(t);
                                seen.add(t);
                            }
                        }
                        return {
                            hasThresholdFigure,
                            repeatedSentences: Array.from(new Set(repeatedSentences)),
                        };
                    }""")
                    metrics["step2c_design_claims"]["approvals_1440"] = approvals1440

                if route_name == "audit":
                    audit_info = page.evaluate("""() => {
                        const sel = document.querySelector('#audit-invoice-select');
                        let selectInfo = null;
                        if (sel) {
                            const r = sel.getBoundingClientRect();
                            const cs = getComputedStyle(sel);
                            const selectedText = sel.options[sel.selectedIndex]?.text || '';
                            const padLeft = parseFloat(cs.paddingLeft || '0');
                            const padRight = parseFloat(cs.paddingRight || '0');
                            const contentWidth = sel.clientWidth - padLeft - padRight;
                            const canvas = document.createElement('canvas');
                            const ctx = canvas.getContext('2d');
                            ctx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
                            const measuredTextWidth = ctx.measureText(selectedText).width;
                            selectInfo = {
                                width: Math.round(r.width * 100) / 100,
                                clientWidth: sel.clientWidth,
                                paddingLeftPx: padLeft,
                                paddingRightPx: padRight,
                                contentWidth: Math.round(contentWidth * 100) / 100,
                                selectedText,
                                selectedTextLength: selectedText.length,
                                measuredTextWidth: Math.round(measuredTextWidth * 100) / 100,
                                fitsContentBox: measuredTextWidth <= contentWidth + 0.5,
                                allOptions: Array.from(sel.options).map(o => ({
                                    text: o.text,
                                    length: o.text.length,
                                    width: Math.round(ctx.measureText(o.text).width * 100) / 100,
                                    fits: ctx.measureText(o.text).width <= contentWidth + 0.5,
                                })),
                            };
                        }
                        const bodyText = document.body.innerText || '';
                        const amPmMatches = bodyText.match(/\\b\\d{1,2}:\\d{2}(?::\\d{2})?\\s*(?:AM|PM)\\b/gi) || [];
                        const hhmmssMatches = bodyText.match(/\\b(?:[01]\\d|2[0-3]):[0-5]\\d:[0-5]\\d\\b/g) || [];
                        return {
                            selectInfo,
                            amPmCount: amPmMatches.length,
                            amPmSamples: amPmMatches.slice(0, 5),
                            hhmmssSample: hhmmssMatches.slice(0, 5),
                            hhmmssCount: hhmmssMatches.length,
                        };
                    }""")
                    extras[f"audit_{width}"] = audit_info
                    if width == 390:
                        metrics["step2a_polish"]["2_audit_select_390"] = audit_info["selectInfo"]

                if route_name == "invoice-detail":
                    detail_info = page.evaluate("""() => {
                        // STEP 2a item 1: CONTROLLING DECISION block
                        const blocks = Array.from(document.querySelectorAll('section, div')).filter(el => {
                            const t = el.innerText || '';
                            return t.includes('CONTROLLING DECISION') && t.length < 1500;
                        });
                        // Pick innermost container that has CONTROLLING DECISION
                        blocks.sort((a, b) => (a.innerText || '').length - (b.innerText || '').length);
                        const controllingBlock = blocks[0] || null;
                        const controllingText = controllingBlock ? controllingBlock.innerText.trim() : '';
                        const manualVerifMatches = controllingText.match(/manual verification/gi) || [];

                        // STEP 2a item 3: two-column alignment at 1440 (left OCR / column vs right Confirmation slip)
                        const headings = Array.from(document.querySelectorAll('h2, h3, [class*="font-serif"]'));
                        const findPanelByTitle = (re) => {
                            const h = headings.find(el => re.test((el.innerText || '').trim()));
                            if (!h) return null;
                            let cur = h.parentElement;
                            while (cur && cur.tagName !== 'BODY') {
                                const cls = typeof cur.className === 'string' ? cur.className : '';
                                if (cls.includes('bg-paper') || cur.tagName === 'SECTION') {
                                    const r = cur.getBoundingClientRect();
                                    return {
                                        title: h.innerText.trim(),
                                        top: Math.round(r.top * 100) / 100,
                                        bottom: Math.round(r.bottom * 100) / 100,
                                        height: Math.round(r.height * 100) / 100,
                                    };
                                }
                                cur = cur.parentElement;
                            }
                            return null;
                        };
                        const ocrPanel = findPanelByTitle(/^Source text/i);
                        const slipPanel = findPanelByTitle(/^Confirmation slip/i);
                        const gridContainer = Array.from(document.querySelectorAll('div')).find(d =>
                            typeof d.className === 'string' && d.className.includes('lg:grid-cols-12')
                        );
                        let leftColRect = null;
                        let rightColRect = null;
                        if (gridContainer && gridContainer.children.length >= 2) {
                            const lr = gridContainer.children[0].getBoundingClientRect();
                            const rr = gridContainer.children[1].getBoundingClientRect();
                            leftColRect = { top: Math.round(lr.top*100)/100, bottom: Math.round(lr.bottom*100)/100, height: Math.round(lr.height*100)/100 };
                            rightColRect = { top: Math.round(rr.top*100)/100, bottom: Math.round(rr.bottom*100)/100, height: Math.round(rr.height*100)/100 };
                        }

                        // STEP 2c: svg[role="img"] focus check
                        const svgs = Array.from(document.querySelectorAll('svg[role="img"]'));
                        const focusableSvgs = svgs.filter(s => s.getAttribute('tabindex') === '0');
                        let heroFocus = null;
                        if (focusableSvgs.length > 0) {
                            const hero = focusableSvgs[0];
                            hero.focus();
                            const activeIsHero = document.activeElement === hero;
                            const cs = getComputedStyle(hero);
                            heroFocus = {
                                ariaLabel: hero.getAttribute('aria-label'),
                                activeIsHero,
                                outlineStyle: cs.outlineStyle,
                                outlineWidth: cs.outlineWidth,
                                outlineWidthPx: parseFloat(cs.outlineWidth || '0'),
                                outlineColor: cs.outlineColor,
                            };
                        }

                        return {
                            controllingDecisionText: controllingText,
                            manualVerificationOccurrences: manualVerifMatches.length,
                            ocrPanel,
                            slipPanel,
                            leftColRect,
                            rightColRect,
                            totalSvgImgs: svgs.length,
                            focusableSvgCount: focusableSvgs.length,
                            heroFocus,
                        };
                    }""")
                    extras[f"detail_{width}"] = detail_info
                    if width == 1440:
                        metrics["step2a_polish"]["1_controlling_decision_1440"] = {
                            "text": detail_info["controllingDecisionText"],
                            "manualVerificationOccurrences": detail_info["manualVerificationOccurrences"],
                        }
                        left_b = detail_info["ocrPanel"]["bottom"] if detail_info["ocrPanel"] else None
                        right_b = detail_info["slipPanel"]["bottom"] if detail_info["slipPanel"] else None
                        col_left_b = detail_info["leftColRect"]["bottom"] if detail_info["leftColRect"] else None
                        col_right_b = detail_info["rightColRect"]["bottom"] if detail_info["rightColRect"] else None
                        metrics["step2a_polish"]["3_detail_two_col_1440"] = {
                            "ocrPanel": detail_info["ocrPanel"],
                            "slipPanel": detail_info["slipPanel"],
                            "panelBottomDiffPx": round(abs(left_b - right_b), 2) if (left_b is not None and right_b is not None) else None,
                            "leftColRect": detail_info["leftColRect"],
                            "rightColRect": detail_info["rightColRect"],
                            "colBottomDiffPx": round(abs(col_left_b - col_right_b), 2) if (col_left_b is not None and col_right_b is not None) else None,
                        }
                        metrics["step2c_design_claims"]["detail_seal_1440"] = {
                            "totalSvgImgs": detail_info["totalSvgImgs"],
                            "focusableSvgCount": detail_info["focusableSvgCount"],
                            "heroFocus": detail_info["heroFocus"],
                        }

                context.close()

        # STEP 2b: LIVE INTAKE STREAM on /upload at 1440
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        stream_console_errors = []
        stream_page_errors = []

        def on_stream_console(msg):
            if msg.type == "error":
                stream_console_errors.append({
                    "text": msg.text,
                    "classification": classify_console_error(msg.text),
                })

        def on_stream_pageerror(err):
            stream_page_errors.append({
                "text": str(err),
                "classification": classify_console_error(str(err)),
            })

        page.on("console", on_stream_console)
        page.on("pageerror", on_stream_pageerror)

        page.goto(f"{BASE_URL}/upload", wait_until="networkidle", timeout=45000)
        page.wait_for_timeout(1500)
        page.query_selector("input[type=file]").set_input_files(str(SAMPLE_PDF))
        page.wait_for_timeout(500)

        intake_btn = page.locator("button", has_text=re.compile("intake", re.I)).first
        intake_btn.click()

        page.wait_for_timeout(15000)
        page.screenshot(path=str(SCREENS_DIR / "upload-confirmation-1440.png"), full_page=True)

        stream_dom = page.evaluate("""() => {
            const lis = Array.from(document.querySelectorAll('[role="log"] li')).map(li => li.innerText.trim().replace(/\\s+/g, ' '));
            const unique = Array.from(new Set(lis));
            return {
                rows: lis,
                row_count: lis.length,
                unique_rows: unique.length,
            };
        }""")

        stream_out = {
            "console_errors": stream_console_errors,
            "page_errors": stream_page_errors,
            "app_console_errors": [e for e in stream_console_errors if e["classification"] == "app"],
            "duplicate_key_errors": [e for e in stream_console_errors if "same key" in e["text"].lower()],
            "rows": stream_dom["rows"],
            "row_count": stream_dom["row_count"],
            "unique_rows": stream_dom["unique_rows"],
        }
        (QA_DIR / "stream.json").write_text(json.dumps(stream_out, indent=2))
        ctx.close()
        browser.close()

    # Roll up region, unread, audit timestamps across combinations
    all_regions = {}
    all_unread = []
    for k, v in metrics["combinations"].items():
        all_regions[k] = v["regions"]
        for u in v["unreadMatches"]:
            all_unread.append({"combo": k, **u})
    metrics["step2c_design_claims"]["regions_by_combo"] = all_regions
    metrics["step2c_design_claims"]["unread_occurrences"] = {
        "matches": all_unread,
        "count": len(all_unread),
        "all_exact_unread_document": all(m["match"] == "Unread document" for m in all_unread),
    }
    metrics["step2c_design_claims"]["audit_timestamps"] = {
        w: {
            "amPmCount": extras.get(f"audit_{w}", {}).get("amPmCount"),
            "hhmmssCount": extras.get(f"audit_{w}", {}).get("hhmmssCount"),
            "hhmmssSample": extras.get(f"audit_{w}", {}).get("hhmmssSample"),
        }
        for w in (390, 834, 1440)
    }

    (QA_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    (QA_DIR / "extras.json").write_text(json.dumps(extras, indent=2))
    print("verify_gate.py finished cleanly.")


if __name__ == "__main__":
    main()
