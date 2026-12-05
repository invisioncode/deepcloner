"""Evidence Completeness Engine for DeepCloner Full Fidelity reconstruction."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REQUIRED_RECORD_FIELDS = (
    "route",
    "device",
    "browserEngine",
    "locale",
    "theme",
    "interactionState",
    "viewport",
    "domTree",
    "domHierarchy",
    "computedStyles",
    "stylesheets",
    "cssVariables",
    "boundingBoxes",
    "loadedFonts",
    "images",
    "svgs",
    "scrollPosition",
    "runtimeMetadata",
)

BROWSER_COLLECTOR_JS = r"""() => {
  const MAX_NODES = 350;
  const pickElStyle = (el) => {
    const cs = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    const before = getComputedStyle(el, '::before');
    const after = getComputedStyle(el, '::after');
    return {
      box: { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) },
      display: cs.display,
      position: cs.position,
      zIndex: cs.zIndex,
      height: cs.height,
      minHeight: cs.minHeight,
      textAlign: cs.textAlign,
      flexDirection: cs.flexDirection,
      justifyContent: cs.justifyContent,
      alignItems: cs.alignItems,
      gridTemplateColumns: cs.gridTemplateColumns,
      gap: cs.gap,
      padding: cs.padding,
      margin: cs.margin,
      border: cs.border,
      borderRadius: cs.borderRadius,
      boxShadow: cs.boxShadow,
      backgroundColor: cs.backgroundColor,
      backgroundImage: cs.backgroundImage !== 'none' ? cs.backgroundImage : '',
      color: cs.color,
      fontFamily: cs.fontFamily,
      fontSize: cs.fontSize,
      fontWeight: cs.fontWeight,
      lineHeight: cs.lineHeight,
      letterSpacing: cs.letterSpacing,
      pseudoBefore: before && before.content !== 'none' ? before.content : '',
      pseudoAfter: after && after.content !== 'none' ? after.content : ''
    };
  };

  const domTree = [];
  const idMap = new WeakMap();
  let nextId = 1;
  const walk = (el, parentId) => {
    if (!el || domTree.length >= MAX_NODES) return;
    if (el.nodeType !== 1) return;
    const tag = el.tagName.toLowerCase();
    if (tag === 'script' || tag === 'style' || tag === 'noscript') return;
    const nodeId = `n${nextId++}`;
    idMap.set(el, nodeId);
    domTree.push({
      nodeId,
      parentId,
      tag,
      id: el.id || '',
      classes: typeof el.className === 'string' ? el.className.split(/\s+/).filter(Boolean).slice(0, 8) : [],
      dataTest: el.getAttribute('data-test') || '',
      style: pickElStyle(el)
    });
    for (const child of Array.from(el.children)) {
      if (domTree.length >= MAX_NODES) break;
      walk(child, nodeId);
    }
  };
  walk(document.body, null);

  const header = document.querySelector('header, [role="banner"]');
  const mainEl = document.querySelector('main, [role="main"]');
  const footer = document.querySelector('footer, [role="contentinfo"]');

  const cssVariables = {};
  const rootStyle = getComputedStyle(document.documentElement);
  for (let i = 0; i < rootStyle.length; i++) {
    const prop = rootStyle[i];
    if (prop.startsWith('--')) cssVariables[prop] = rootStyle.getPropertyValue(prop).trim();
  }

  const stylesheets = [];
  const mediaQueries = [];
  for (const sheet of Array.from(document.styleSheets || [])) {
    const info = { href: sheet.href || 'inline', rulesCount: 0, accessible: true };
    try {
      const rules = Array.from(sheet.cssRules || []);
      info.rulesCount = rules.length;
      for (const r of rules) {
        if (r.type === CSSRule.MEDIA_RULE && r.conditionText) mediaQueries.push(r.conditionText);
      }
    } catch {
      info.accessible = false;
    }
    stylesheets.push(info);
  }

  const loadedFonts = [];
  if (document.fonts) {
    for (const f of Array.from(document.fonts)) {
      if (f.status === 'loaded') loadedFonts.push({ family: f.family, weight: f.weight, style: f.style });
    }
  }

  const images = Array.from(document.querySelectorAll('img')).map((img) => ({
    src: img.getAttribute('src') || '',
    dataSrc: img.getAttribute('data-src') || '',
    currentSrc: img.currentSrc || '',
    srcset: img.getAttribute('srcset') || '',
    sizes: img.getAttribute('sizes') || '',
    loading: img.getAttribute('loading') || 'eager',
    decoding: img.getAttribute('decoding') || '',
    objectFit: getComputedStyle(img).objectFit || '',
    alt: img.getAttribute('alt') || '',
    inPicture: Boolean(img.closest('picture')),
    naturalWidth: img.naturalWidth,
    naturalHeight: img.naturalHeight,
    box: (() => { const r = img.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) }; })()
  }));

  const svgs = Array.from(document.querySelectorAll('svg')).map((s) => ({
    width: s.getAttribute('width') || '',
    height: s.getAttribute('height') || '',
    viewBox: s.getAttribute('viewBox') || '',
    role: s.getAttribute('role') || '',
    ariaHidden: s.getAttribute('aria-hidden') || '',
    className: typeof s.className === 'string' ? s.className : (s.getAttribute('class') || '')
  }));

  const videos = Array.from(document.querySelectorAll('video')).map((v) => ({
    src: v.getAttribute('src') || (v.querySelector('source') ? v.querySelector('source').getAttribute('src') || '' : ''),
    poster: v.getAttribute('poster') || '',
    preload: v.getAttribute('preload') || '',
    box: (() => { const r = v.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) }; })()
  }));

  const componentSelectors = {
    header: 'header, [role="banner"]',
    navigation: 'nav, [role="navigation"]',
    main: 'main, [role="main"]',
    form: 'form',
    drawerOrDialog: 'dialog[open], [role="dialog"], [role="menu"], aside',
    footer: 'footer, [role="contentinfo"]'
  };
  const boundingBoxes = {};
  for (const [k, sel] of Object.entries(componentSelectors)) {
    const el = document.querySelector(sel);
    if (el) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        boundingBoxes[k] = { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) };
      }
    }
  }
  // Generic repeated-card / list-item discovery via semantic article or repeated sibling containers
  const firstArticle = document.querySelector('main article, [role="main"] article, main li');
  if (firstArticle) {
    const r = firstArticle.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      boundingBoxes.repeatedItem = { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) };
    }
  }

  const domHierarchy = {
    totalElements: document.querySelectorAll('*').length,
    capturedNodes: domTree.length,
    domTruncated: document.querySelectorAll('*').length > domTree.length,
    title: document.title,
    lang: document.documentElement.getAttribute('lang') || '',
    dir: document.documentElement.getAttribute('dir') || 'ltr',
    headings: Array.from(document.querySelectorAll('h1,h2,h3,.title')).map((h) => h.textContent.trim()).filter(Boolean),
    buttons: Array.from(document.querySelectorAll('button, input[type="submit"]')).map((b) => (b.textContent || b.value || '').trim()).filter(Boolean)
  };

  const interactiveTouchTargets = Array.from(document.querySelectorAll('a, button, input, select, textarea, [role="button"]')).slice(0, 120).map((el) => {
    const r = el.getBoundingClientRect();
    return { tag: el.tagName.toLowerCase(), width: Math.round(r.width), height: Math.round(r.height), visible: r.width > 0 && r.height > 0 };
  });
  const stickyElements = domTree.filter((n) => n.style && (n.style.position === 'sticky' || n.style.position === 'fixed')).map((n) => ({
    nodeId: n.nodeId, tag: n.tag, position: n.style.position, box: n.style.box
  }));

  return {
    url: location.pathname || '/',
    route: location.pathname || '/',
    domTree,
    domHierarchy,
    computedStyles: {
      body: pickElStyle(document.body),
      header: header ? pickElStyle(header) : null,
      main: mainEl ? pickElStyle(mainEl) : null,
      footer: footer ? pickElStyle(footer) : null
    },
    stylesheets,
    mediaQueries: Array.from(new Set(mediaQueries)),
    cssVariables,
    boundingBoxes,
    loadedFonts,
    images,
    svgs,
    videos,
    interactiveTouchTargets,
    stickyElements,
    scrollWidth: document.documentElement.scrollWidth,
    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    scrollPosition: { x: Math.round(window.scrollX), y: Math.round(window.scrollY) },
    runtimeMetadata: {
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      devicePixelRatio: window.devicePixelRatio,
      userAgent: navigator.userAgent
    }
  };
}"""


def validate_record_completeness(record: dict[str, Any]) -> list[str]:
    """Validate evidence coverage and correctness across all DOM nodes, parent-child links, styles, and resources."""
    missing: list[str] = []
    for field in REQUIRED_RECORD_FIELDS:
        if field not in record or record[field] is None:
            missing.append(field)
    dom_tree = record.get("domTree")
    if isinstance(dom_tree, list):
        if len(dom_tree) == 0:
            missing.append("domTree.nonEmpty")
        else:
            seen_ids: set[str] = set()
            for idx, node in enumerate(dom_tree):
                if not isinstance(node, dict):
                    missing.append(f"domTree[{idx}].dict")
                    break
                nid = node.get("nodeId")
                pid = node.get("parentId")
                if not nid or nid in seen_ids:
                    missing.append(f"domTree[{idx}].uniqueNodeId")
                    break
                seen_ids.add(nid)
                if pid is not None and pid not in seen_ids:
                    missing.append(f"domTree[{idx}].validParentId")
                    break
                style = node.get("style")
                if not isinstance(style, dict) or not isinstance(style.get("box"), dict) or not style.get("fontFamily"):
                    missing.append(f"domTree[{idx}].styleCoverage")
                    break
    if isinstance(record.get("domHierarchy"), dict):
        if int(record["domHierarchy"].get("totalElements", 0)) <= 0:
            missing.append("domHierarchy.totalElements")
    if isinstance(record.get("computedStyles"), dict):
        if not record["computedStyles"].get("body"):
            missing.append("computedStyles.body")
    if isinstance(record.get("images"), list):
        for idx, img in enumerate(record["images"]):
            if not isinstance(img, dict) or "src" not in img:
                missing.append(f"images[{idx}].src")
                break
    return missing


def evaluate_completeness(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate completeness across all captured evidence records."""
    if not records:
        return {
            "schema": "deepcloner-evidence-completeness/v1",
            "status": "BLOCKED",
            "totalRecords": 0,
            "completeRecords": 0,
            "incompleteRecords": [],
            "reason": "No evidence records captured.",
        }

    incomplete: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        missing = validate_record_completeness(rec)
        if missing:
            incomplete.append({
                "index": idx,
                "device": rec.get("device"),
                "route": rec.get("route"),
                "interactionState": rec.get("interactionState"),
                "missingFields": missing,
            })

    status = "PASS" if not incomplete else "BLOCKED"
    return {
        "schema": "deepcloner-evidence-completeness/v1",
        "status": status,
        "totalRecords": len(records),
        "completeRecords": len(records) - len(incomplete),
        "incompleteRecords": incomplete,
    }


def write_completeness_report(report: dict[str, Any], md_path: Path, json_path: Path | None = None) -> None:
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "# Evidence Completeness Report",
        "",
        f"- **Status**: `{report['status']}`",
        f"- **Total Records**: {report['totalRecords']}",
        f"- **Complete Records**: {report['completeRecords']}",
        f"- **Incomplete Records**: {len(report['incompleteRecords'])}",
        "",
    ]
    if report["incompleteRecords"]:
        lines.append("## Missing Evidence")
        for item in report["incompleteRecords"]:
            lines.append(
                f"- `{item['device']}` `{item['route']}` (`{item['interactionState']}`): "
                f"missing {', '.join(item['missingFields'])}"
            )
    else:
        lines.append("All captured records satisfy required DOM tree, computed CSS, font, bounding-box, image, and runtime metadata checks.")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
