#!/usr/bin/env python3
"""
Stage implementations for Strategy Research CoPilot 2.0.
"""

import hashlib
import json
import logging
import re
import time
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import shutil
from urllib.parse import parse_qs, unquote, urlparse

from core_support import (
    ARTICLE_PROMPT_TEXT_LIMIT,
    HYPOTHESIS_DISCLAIMER,
    CHUNK_SIZE,
    DDGS,
    DIR_ANALYTICS,
    DIR_ARTICLES,
    DIR_IR_RESEARCH,
    DIR_MATERIALS,
    DIR_ORIGINALS,
    DIR_PEOPLE,
    MAX_CONTEXT_CHARS,
    _build_search_mode_instruction,
    _build_jurisdiction_blocks,
    _detect_jurisdiction,
    _detect_pdf_converter,
    _qp,
    browser_headers,
    call_claude,
    call_claude_with_files,
    chunk_file_list,
    chunk_fingerprint,
    chunk_text_blocks,
    collect_materials,
    split_large_markdown_files,
    rewrite_split_filenames,
    context_block,
    _extract_domain,
    _is_md_content_valid,
    _load_sources,
    _get_official_domains,
    convert_pdf_pages,
    format_confidence_report,
    parse_strategy_citations,
    score_confidence,
    download_pdf,
    record_source,
    remap_source_local_paths,
    estimate_text_size,
    extract_json_from_response,
    fetch_url_text,
    file_summaries,
    lang_suffix,
    lang_suffix_preserve_headings,
    load_prompt,
    requests,
    sanitize_filename,
    save_original_pages,
    is_too_many_redirects_error,
    strip_llm_conversational_wrappers,
    trafilatura,
    truncate_text_for_prompt,
    unique_output_path,
    validate_markdown_artifact,
    validate_citation_artifact,
    validate_stage_1_output,
    validate_stage_4_profile,
    validate_stage_4_selection,
    STAGE_4_PROFILE_MIN_CHARS,
    normalize_page_range,
    normalize_citation_filename,
)


# ── Research Substage (R0–R4) ─────────────────────────────────────────────

_R0_DOCUMENT_TYPES = {"annual_report", "presentation", "press_release", "strategic_doc"}
_R1_R2_DOCUMENT_TYPES = _R0_DOCUMENT_TYPES | {"other"}

# ── R0 Company Metadata ──────────────────────────────────────────────────
# Unified metadata table: market routing, known hosts, deterministic URLs,
# SEC CIK, disclosure hints.  Entries are matched by substring against the
# lowercased company name; longer patterns are checked first so that
# "мтс банк" matches before "мтс".


class _R0Meta:
    """Lightweight container for per-company IR discovery metadata."""
    __slots__ = ("market", "known_hosts", "issuer_type", "cik",
                 "disclosure_hint", "deterministic_urls", "ir_pages")

    def __init__(
        self,
        market: str,
        known_hosts: list[str],
        *,
        issuer_type: str = "",
        cik: str = "",
        disclosure_hint: str = "",
        deterministic_urls: list[str] | None = None,
        ir_pages: list[str] | None = None,
    ):
        self.market = market
        self.known_hosts = known_hosts
        self.issuer_type = issuer_type
        self.cik = cik
        self.disclosure_hint = disclosure_hint
        self.deterministic_urls = deterministic_urls or []
        self.ir_pages = ir_pages or []


# Entries keyed by lowercased name-substring.
# IMPORTANT: iteration order matters — longer/more-specific keys first.
_R0_COMPANY_META: dict[str, _R0Meta] = {}

def _reg(patterns: list[str], meta: _R0Meta) -> None:
    for p in patterns:
        _R0_COMPANY_META[p] = meta

# ── RU companies ──
# Sources for URL patterns: _perf/26-3-31 Ресеч оптимизации стадии поиска IR документов.md
_reg(["мтс банк", "mts bank"], _R0Meta(
    "RU", ["mtsbank.ru"],
    issuer_type="bank",
    disclosure_hint="e-disclosure.ru (id=1285)",
    deterministic_urls=[
        # Research: transliterated names, stable path pattern
        "https://mtsbank.ru/upload/static/o-banke/raskritie-informacii/year-reports/godovoj-otchet-mts-banka-{year}.pdf",
    ],
))
_reg(["мтс", "mts"], _R0Meta(
    "RU", ["ir.mts.ru", "mts.ru"],
    issuer_type="telecom",
    disclosure_hint="e-disclosure.ru",
    deterministic_urls=[
        # Research: stable content ID 10677 since 2017
        "https://mts.ru/upload/contents/10677/Annual_Report_{year}.pdf",
    ],
))
_reg(["сбербанк", "сбер", "sberbank", "sber"], _R0Meta(
    "RU", ["shareholder.sberbank.com", "sberbank.com"],
    issuer_type="bank",
    disclosure_hint="e-disclosure.ru (id=3043)",
    deterministic_urls=[
        # Research: shareholder microsite, no WAF (main sberbank.com has WAF)
        "https://shareholder.sberbank.com/AR{year_short}/files/download/Sberbank_AR_ESG_{year}_RUS.pdf",
    ],
))
_reg(["kaspi", "каспи"], _R0Meta(
    "Other", ["ir.kaspi.kz", "kaspi.kz"],
    issuer_type="bank",
    cik="0001985487",  # Research: dual-listed MOEX + NASDAQ (KSPI)
    ir_pages=["https://ir.kaspi.kz/"],  # 80+ PDFs under /media/
))
_reg(["ozon", "озон"], _R0Meta(
    "RU", ["ir.ozon.com", "corp.ozon.ru"],
    issuer_type="ecommerce",
    cik="0001822479",
))
_reg(["яндекс", "yandex"], _R0Meta(
    "RU", ["ir.yandex.com", "yastatic.net"],
    issuer_type="tech",
    ir_pages=["https://ir.yandex.com/financial-releases"],
))
_reg(["vk", "вк"], _R0Meta(
    "RU", ["vk.company", "corp.vkcdn.ru"],
    issuer_type="tech",
    ir_pages=["https://vk.company/ru/investors/reports/"],
))
_reg(["positive technologies", "позитив"], _R0Meta(
    "RU", ["group.ptsecurity.com", "static.ptsecurity.com"],
    issuer_type="tech",
    ir_pages=["https://group.ptsecurity.com/en/investors/reports-and-results/"],
))
_reg(["x5", "х5"], _R0Meta(
    "RU", ["x5.ru"],
    issuer_type="retail",
    ir_pages=["https://www.x5.ru/en/investors/results-and-reports/"],
))
_reg(["т-технологии", "t-technologies", "тинькофф", "tinkoff"], _R0Meta(
    "RU", ["tbank.ru", "cdn.tbank.ru"],
    issuer_type="bank",
    # Research: UUID-based CDN urls, not predictable → search-first only
))
_reg(["headhunter", "хедхантер"], _R0Meta(
    "RU", ["investor.hh.ru", "hh.ru"],
    issuer_type="tech",
    cik="0001770141",
    # Research: Bitrix iblock hashes, not predictable → search-first only
))

# ── US / EU / Dual-listed ──
_reg(["sap"], _R0Meta(
    "EU", ["sap.com"],
    issuer_type="tech",
    cik="0001000184",
    deterministic_urls=[
        # Research: "Эталон known_host_rule: URL 100% предсказуем"
        "https://www.sap.com/docs/download/investors/{year}/sap-{year}-integrated-report.pdf",
        "https://www.sap.com/docs/download/investors/{year}/sap-{year}-annual-report-form-20f.pdf",
    ],
))
_reg(["asml"], _R0Meta(
    "EU", ["asml.com", "ourbrand.asml.com"],
    issuer_type="semiconductor",
    cik="0000937966",
))
_reg(["adyen"], _R0Meta(
    "EU", ["adyen.com"],
    issuer_type="fintech",
))
_reg(["amazon"], _R0Meta(
    "US", ["ir.aboutamazon.com"],
    issuer_type="ecommerce",
    cik="0001018724",
))
_reg(["ebay"], _R0Meta(
    "US", ["investors.ebayinc.com"],
    issuer_type="ecommerce",
    cik="0001065088",
))
_reg(["paypal"], _R0Meta(
    "US", ["investor.pypl.com"],
    issuer_type="fintech",
    cik="0001633917",
))
_reg(["shopify"], _R0Meta(
    "US", ["investors.shopify.com"],
    issuer_type="ecommerce",
    cik="0001594805",
))
_reg(["mercadolibre", "mercado libre"], _R0Meta(
    "US", ["investor.mercadolibre.com"],
    issuer_type="ecommerce",
    cik="0001099590",
))

# Sort by key length descending so "мтс банк" matches before "мтс"
_R0_COMPANY_META = dict(sorted(_R0_COMPANY_META.items(), key=lambda kv: -len(kv[0])))

del _reg  # clean up module namespace

# CDN domains that often host IR documents — used for scoring search results
_R0_CDN_DOMAINS = frozenset([
    "q4cdn.com", "yastatic.net", "corp.vkcdn.ru", "static.ptsecurity.com",
    "cdn.tbank.ru", "ourbrand.asml.com",
])

# Filename tokens that signal high-value IR documents (for CDN scoring)
_R0_HIGH_VALUE_TOKENS = frozenset([
    "annual-report", "annual_report", "annualreport",
    "10-k", "10k", "20-f", "20f",
    "годовой-отчет", "годовой_отчет", "годовойотчет",
    "investor-presentation", "investor_presentation",
])


def _r0_direct_document_filename(url: str, fallback: str) -> str:
    parsed = urlparse(url)
    url_basename = Path(unquote(parsed.path)).name
    if url_basename.lower().endswith(".pdf") and len(url_basename) > 4:
        filename = sanitize_filename(url_basename, max_len=120, fallback=fallback)
    else:
        params = parse_qs(parsed.query)
        viewer_name = ""
        for key in ("rfn", "filename", "name", "dfn", "file"):
            values = params.get(key)
            if values:
                viewer_name = unquote(values[0])
                break
        filename = sanitize_filename(viewer_name or fallback, max_len=120, fallback=fallback)
    if not filename.lower().endswith(".pdf"):
        filename += ".pdf"
    return filename


def _r0_infer_document_type(text: str) -> str:
    lowered = text.lower()
    if any(token in lowered for token in ("annual report", "20-f", "20f", "10-k", "годовой отчет", "годовой отчёт")):
        return "annual_report"
    if any(token in lowered for token in ("presentation", "investor day", "strategy day", "презентац", "capital markets day")):
        return "presentation"
    if any(token in lowered for token in ("press release", "пресс-релиз", "results release")):
        return "press_release"
    return "strategic_doc"


def _r0_is_direct_document_url(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if path.endswith(".pdf"):
        return True
    if "docspreview" in path:
        params = parse_qs(parsed.query)
        for key in ("dfe", "pfe"):
            if any(value.lower() == "pdf" for value in params.get(key, [])):
                return True
        return True
    return False


def _r0_merge_documents(existing: list[dict], new_docs: list[dict]) -> list[dict]:
    """Merge two document lists, deduplicating by URL."""
    seen_urls: set[str] = {doc.get("url", "") for doc in existing if doc.get("url")}
    merged = list(existing)
    for doc in new_docs:
        url = doc.get("url", "")
        if url and url not in seen_urls:
            seen_urls.add(url)
            merged.append(doc)
    return merged


def _r0_ddg_search_urls(
    queries: list[str],
    max_results: int,
    logger: logging.Logger,
    *,
    validate_urls: bool = False,
    require_company_match: str | None = None,
) -> list[dict]:
    """Run DDG searches and return only direct document URLs (PDF / docspreview).

    When ``require_company_match`` is set (the company name), each candidate
    result is also pre-filtered: title + body + decoded URL must mention the
    company (full name, a distinctive token, or its Latin transliteration).
    Applied by callers that issue *unconstrained* DDG queries — broad fallback
    and market-specific aggregator search — because both can return wrong-company
    PDFs that DDG ranked as "related" via loose semantics. NOT applied by the
    known-host search (``site:<company's-own-IR-domain>``), where the domain
    constraint is tight enough that a generic-titled PDF is presumed relevant
    and pre-filtering would cause false negatives.

    Pre-filtered results are dropped silently from the discovered list — they do
    NOT count toward downstream "we have enough docs" thresholds, which is the
    whole point of the pre-filter.
    """
    if DDGS is None:
        return []
    discovered: list[dict] = []
    rejected_pre_filter = 0
    seen_urls: set[str] = set()
    try:
        with DDGS(timeout=30) as ddgs:
            for query in queries:
                try:
                    results = list(ddgs.text(query, max_results=max_results))
                except Exception as e:
                    logger.debug(f"  R0 DDG error for '{query}': {e!r}")
                    continue
                for result in results:
                    url = result.get("href", "") if isinstance(result, dict) else ""
                    if not url or url in seen_urls or not _r0_is_direct_document_url(url):
                        continue
                    title = result.get("title", "") if isinstance(result, dict) else ""
                    body = result.get("body", "") if isinstance(result, dict) else ""
                    text = " ".join(part for part in (title, body, unquote(url)) if part)
                    if require_company_match is not None and not _r0_candidate_mentions_company(
                        text, require_company_match
                    ):
                        seen_urls.add(url)  # don't reconsider on later queries
                        rejected_pre_filter += 1
                        logger.debug(
                            f"  R0 DDG pre-filter rejected (no company mention): {url}"
                        )
                        continue
                    if validate_urls and requests is not None and not _r0_validate_url(url, logger):
                        logger.debug(f"  R0 DDG rejected non-downloadable URL: {url}")
                        continue
                    seen_urls.add(url)
                    filename = _r0_direct_document_filename(
                        url,
                        fallback=sanitize_filename(title or "", max_len=80, fallback="document") or "document",
                    )
                    discovered.append({
                        "url": url,
                        "filename": filename,
                        "type": _r0_infer_document_type(text),
                        "description": (title or body or "Discovered via DDG search").strip(),
                    })
                    if len(discovered) >= 6:
                        if rejected_pre_filter:
                            logger.info(
                                f"  R0 DDG pre-filter: dropped {rejected_pre_filter} unrelated candidate(s)"
                            )
                        return discovered
    except Exception as e:
        logger.debug(f"  R0 DDG unavailable: {e!r}")
    if rejected_pre_filter:
        logger.info(
            f"  R0 DDG pre-filter: dropped {rejected_pre_filter} unrelated candidate(s)"
        )
    return discovered


def _r0_resolve_meta(company: str) -> _R0Meta | None:
    """Match company name against the metadata table (longest-match-first)."""
    company_lower = company.lower()
    for pattern, meta in _R0_COMPANY_META.items():
        if pattern in company_lower:
            return meta
    return None


def _r0_validate_url(url: str, logger: logging.Logger, timeout: int = 10) -> bool:
    """Probe a URL; return True only for URLs that resolve to PDF-like content."""
    if requests is None:
        return False
    headers = browser_headers(url, accept_pdf=True)
    try:
        resp = requests.head(url, timeout=timeout, allow_redirects=True, headers=headers)
        if resp.status_code == 200:
            ct = resp.headers.get("content-type", "")
            if "pdf" in ct or "octet-stream" in ct or url.lower().endswith(".pdf"):
                return True
        logger.debug(f"  R0 HEAD {url} → {resp.status_code}")
    except Exception as e:
        if is_too_many_redirects_error(e):
            logger.debug(f"  R0 HEAD redirect loop {url}")
        else:
            logger.debug(f"  R0 HEAD error {url}: {e!r}")

    try:
        get_headers = dict(headers)
        get_headers["Range"] = "bytes=0-0"
        with requests.get(url, timeout=timeout, allow_redirects=True, headers=get_headers, stream=True) as resp:
            if resp.status_code in (200, 206):
                ct = resp.headers.get("content-type", "")
                if "pdf" in ct or "octet-stream" in ct or url.lower().endswith(".pdf"):
                    return True
            logger.debug(f"  R0 GET {url} → {resp.status_code}")
    except Exception as e:
        if is_too_many_redirects_error(e):
            logger.debug(f"  R0 GET redirect loop {url}")
        else:
            logger.debug(f"  R0 GET error {url}: {e!r}")
    return False


def _r0_deterministic_check(
    meta: _R0Meta, company: str, logger: logging.Logger,
) -> list[dict]:
    """Try deterministic URL templates from metadata; validate with HEAD."""
    import datetime
    current_year = datetime.date.today().year
    docs: list[dict] = []
    for tmpl in meta.deterministic_urls:
        for year in (current_year, current_year - 1):
            url = tmpl.format(year=year, year_short=str(year)[2:], company=company)
            logger.debug(f"  R0 deterministic: trying {url}")
            if _r0_validate_url(url, logger):
                filename = _r0_direct_document_filename(url, fallback=f"{company}_{year}.pdf")
                text = f"{company} {year} {url}"
                docs.append({
                    "url": url,
                    "filename": filename,
                    "type": _r0_infer_document_type(text),
                    "description": f"Deterministic rule: {Path(url).name}",
                })
                logger.info(f"  R0 deterministic: validated {filename}")
                if len(docs) >= 3:
                    return docs
    return docs


def _r0_known_host_search(
    company: str, meta: _R0Meta | None, args: Namespace, logger: logging.Logger,
) -> list[dict]:
    """Targeted DDG search on known IR domains from metadata."""
    if meta is None or not meta.known_hosts:
        return []
    logger.debug(f"  R0 known-host: domains {meta.known_hosts} for '{company}'")
    queries: list[str] = []
    for domain in meta.known_hosts:
        queries.append(f'site:{domain} {company} annual report pdf')
        queries.append(f'site:{domain} {company} investor presentation pdf')
    max_results = max(getattr(args, "search_results_per_query", 5), 5)
    docs = _r0_ddg_search_urls(queries, max_results, logger, validate_urls=True)
    if docs:
        logger.info(f"  R0 known-host: found {len(docs)} document(s) via targeted search")
    return docs


def _r0_market_specific_search(
    company: str, meta: _R0Meta | None, args: Namespace, logger: logging.Logger,
) -> list[dict]:
    """Search market-specific aggregators based on metadata (not cyrillic heuristic)."""
    queries: list[str] = []
    market = meta.market if meta else ""

    if market == "RU":
        for domain in ("e-disclosure.ru", "disclosure.moex.com"):
            queries.append(f'site:{domain} {company} pdf')
    elif market in ("US", "EU"):
        if meta and meta.cik:
            queries.append(f'site:sec.gov "{company}" 10-K pdf')
        queries.append(f'site:q4cdn.com "{company}" annual report pdf')
    else:
        # Unknown market: try both directions
        queries.append(f'site:sec.gov "{company}" 10-K pdf')
        queries.append(f'site:e-disclosure.ru {company} pdf')

    if not queries:
        return []
    max_results = max(getattr(args, "search_results_per_query", 5), 5)
    # Market-specific aggregators (e-disclosure.ru, q4cdn, sec.gov) host filings for
    # many companies. A `site:e-disclosure.ru "Acme" pdf` DDG query can still return
    # unrelated companies' filings if DDG's relevance ranking is loose. Same pre-filter
    # rationale as the broad fallback applies — only known-host (the company's *own*
    # IR domain) is targeted enough to skip the check.
    docs = _r0_ddg_search_urls(
        queries, max_results, logger, validate_urls=True,
        require_company_match=company,
    )
    if docs:
        logger.info(f"  R0 market-specific: found {len(docs)} document(s)")
    return docs


def _r0_sec_search(
    meta: _R0Meta | None, company: str, logger: logging.Logger,
) -> list[dict]:
    """Query SEC EDGAR for filings if CIK is known."""
    if not meta or not meta.cik or requests is None:
        return []
    cik_padded = meta.cik.lstrip("0").zfill(10)
    url = f"https://data.sec.gov/submissions/CIK{cik_padded}.json"
    logger.debug(f"  R0 SEC: fetching {url}")
    try:
        resp = requests.get(url, timeout=15,
                            headers={"User-Agent": "StrategyResearchCoPilot/2.0 (research@example.com)"})
        if resp.status_code != 200:
            logger.debug(f"  R0 SEC: {resp.status_code} for CIK {meta.cik}")
            return []
        data = resp.json()
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])
        # Also try SEC CloudFront for direct PDF access
        cik_int = int(cik_padded)
        docs: list[dict] = []
        for i, form in enumerate(forms):
            if form not in ("10-K", "20-F", "10-Q", "8-K"):
                continue
            if i >= len(accessions) or i >= len(primary_docs):
                break
            acc_raw = accessions[i]
            acc = acc_raw.replace("-", "")
            doc_name = primary_docs[i]
            # Only accept direct PDF documents, NOT HTML filing pages.
            # HTML filings (10-K.htm etc.) break the R0 invariant of returning
            # downloadable document URLs.
            if not doc_name.lower().endswith(".pdf"):
                # Try SEC CloudFront as a PDF alternative for HTML filings
                cf_url = (
                    f"https://d18rn0p25nwr6d.cloudfront.net/"
                    f"CIK-{meta.cik}/{acc_raw}/{doc_name.rsplit('.', 1)[0]}.pdf"
                )
                logger.debug(f"  R0 SEC: skipping HTML filing {doc_name}, trying CloudFront PDF")
                if _r0_validate_url(cf_url, logger, timeout=8):
                    filing_url = cf_url
                else:
                    continue
            else:
                filing_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc}/{doc_name}"
            filename = _r0_direct_document_filename(
                filing_url, fallback=f"{company}_{form}_{i}.pdf"
            )
            docs.append({
                "url": filing_url,
                "filename": filename,
                "type": "annual_report" if form in ("10-K", "20-F") else "press_release",
                "description": f"SEC EDGAR {form} filing",
            })
            if len(docs) >= 3:
                break
        if docs:
            logger.info(f"  R0 SEC: found {len(docs)} filing(s) for CIK {meta.cik}")
        return docs
    except Exception as e:
        logger.debug(f"  R0 SEC error: {e!r}")
        return []


def _r0_parse_ir_pages(
    meta: _R0Meta | None, company: str, logger: logging.Logger,
) -> list[dict]:
    """Fetch known IR pages (SSR-only) and extract direct PDF links."""
    if not meta or not meta.ir_pages or requests is None:
        return []
    docs: list[dict] = []
    seen_urls: set[str] = set()
    for page_url in meta.ir_pages:
        logger.debug(f"  R0 IR-page: fetching {page_url}")
        try:
            resp = requests.get(page_url, timeout=15,
                                headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                logger.debug(f"  R0 IR-page: {resp.status_code} for {page_url}")
                continue
            html = resp.text
            if len(html) < 500 or html.count("<script") > html.count("<a "):
                logger.debug(f"  R0 IR-page: likely SPA, skipping {page_url}")
                continue
            # Extract PDF links from HTML
            for match in re.finditer(r'href=["\']([^"\']*\.pdf[^"\']*)["\']', html, re.IGNORECASE):
                href = match.group(1)
                if href.startswith("/"):
                    parsed_page = urlparse(page_url)
                    href = f"{parsed_page.scheme}://{parsed_page.netloc}{href}"
                if href in seen_urls:
                    continue
                if not _r0_validate_url(href, logger):
                    logger.debug(f"  R0 IR-page rejected non-downloadable URL: {href}")
                    continue
                seen_urls.add(href)
                filename = _r0_direct_document_filename(href, fallback=f"{company}_ir_doc.pdf")
                text = f"{company} {href}"
                docs.append({
                    "url": href,
                    "filename": filename,
                    "type": _r0_infer_document_type(text),
                    "description": f"Found on IR page: {page_url}",
                })
                if len(docs) >= 6:
                    return docs
        except Exception as e:
            logger.debug(f"  R0 IR-page error for {page_url}: {e!r}")
    if docs:
        logger.info(f"  R0 IR-page: extracted {len(docs)} PDF link(s)")
    return docs


def _r0_score_and_sort(documents: list[dict]) -> list[dict]:
    """Score and sort documents: CDN domains and high-value filenames rank higher."""
    def _score(doc: dict) -> int:
        url = doc.get("url", "").lower()
        score = 0
        parsed = urlparse(url)
        host = parsed.netloc
        # Boost known CDN / IR domains
        for cdn in _R0_CDN_DOMAINS:
            if cdn in host:
                score += 10
                break
        # Boost high-value filename tokens
        path_lower = unquote(parsed.path).lower().replace(" ", "-")
        for token in _R0_HIGH_VALUE_TOKENS:
            if token in path_lower:
                score += 5
                break
        # Boost direct PDF over viewer URLs
        if url.endswith(".pdf"):
            score += 3
        # Boost by document type
        doc_type = doc.get("type", "")
        if doc_type == "annual_report":
            score += 4
        elif doc_type == "presentation":
            score += 2
        return score

    return sorted(documents, key=_score, reverse=True)


def _r0_search_fallback_documents(company: str, args: Namespace, logger: logging.Logger) -> list[dict]:
    """General DDG search for direct IR document URLs (broad queries)."""
    company_ascii = re.sub(r"[^A-Za-z0-9]+", " ", company).strip().split()
    site_token = company_ascii[0].lower() if company_ascii else ""
    queries = [
        f'{company} annual report pdf',
        f'{company} investor presentation pdf',
        f'{company} financial results pdf',
        f'{company} годовой отчет pdf',
        f'{company} презентация для инвесторов pdf',
    ]
    if site_token:
        queries.extend([
            f'site:ir.{site_token}.com {company} pdf',
            f'site:ir.{site_token}.com/docspreview {company} pdf',
        ])
    max_results = max(getattr(args, "search_results_per_query", 5), 5)
    # Broad DDG fallback is the most failure-prone source: it ranks unrelated PDFs as
    # 'related' for queries like '<company> annual report pdf'. Pre-filter results so
    # candidates that don't mention the company on the snippet/URL never get
    # downloaded and never count toward the documents-found threshold.
    return _r0_ddg_search_urls(
        queries, max_results, logger, validate_urls=True,
        require_company_match=company,
    )


def stage_r0_discover_ir(
    company: str,
    company_dir: Path,
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
) -> list[Path]:
    """Discover and download IR materials (Stage R0).

    Deterministic-first pipeline:
      0. Manual override (--ir-pdf-url / --ir-url / --ir-domain)
      1. Deterministic URL builders + HEAD validation
      2. Known host rules (targeted DDG on known IR domains)
      3. General DDG search (broad PDF queries)
      4. Market-specific sources (SEC API, q4cdn, RU disclosure)
      5. IR page parse (SSR pages only)
      6. CDN-aware scoring / ranking
      7. Short Claude fallback (only if < 3 docs, with short timeout)
    """
    pdf_dir = company_dir / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)

    # Index PDFs already present in workdir root (exact filename match)
    workdir_pdfs: dict[str, Path] = {}
    if hasattr(args, "workdir") and args.workdir:
        for p in args.workdir.glob("*.pdf"):
            workdir_pdfs[p.name] = p

    meta = _r0_resolve_meta(company)
    if meta:
        logger.info(f"  R0 meta: market={meta.market}, hosts={meta.known_hosts}"
                     f"{', cik=' + meta.cik if meta.cik else ''}")
    else:
        logger.info(f"  R0 meta: no metadata match for '{company}'")

    min_docs_for_skip_claude = 3
    documents: list[dict] = []
    decision_log: list[str] = []

    # ── Step 0: Manual override ──
    ir_pdf_url = getattr(args, "ir_pdf_url", None)
    ir_url = getattr(args, "ir_url", None)
    ir_domain = getattr(args, "ir_domain", None)

    if ir_pdf_url:
        decision_log.append(f"override: --ir-pdf-url={ir_pdf_url}")
        filename = _r0_direct_document_filename(ir_pdf_url, fallback=f"{company}_override.pdf")
        documents.append({
            "url": ir_pdf_url,
            "filename": filename,
            "type": _r0_infer_document_type(ir_pdf_url),
            "description": "Manual override via --ir-pdf-url",
        })
        logger.info(f"  R0 override: using --ir-pdf-url {ir_pdf_url}")

    if ir_url and not documents:
        decision_log.append(f"override: --ir-url={ir_url}")
        logger.info(f"  R0 override: parsing --ir-url {ir_url}")
        override_meta = _R0Meta("", [], ir_pages=[ir_url])
        page_docs = _r0_parse_ir_pages(override_meta, company, logger)
        documents = _r0_merge_documents(documents, page_docs)

    if ir_domain and not documents:
        decision_log.append(f"override: --ir-domain={ir_domain}")
        logger.info(f"  R0 override: searching --ir-domain {ir_domain}")
        override_meta = _R0Meta("", [ir_domain])
        host_docs = _r0_known_host_search(company, override_meta, args, logger)
        documents = _r0_merge_documents(documents, host_docs)

    # ── Step 1: Deterministic URL builders + HEAD validation ──
    if len(documents) < min_docs_for_skip_claude and meta and meta.deterministic_urls:
        det_docs = _r0_deterministic_check(meta, company, logger)
        documents = _r0_merge_documents(documents, det_docs)
        decision_log.append(f"deterministic: {len(det_docs)} validated")
        if len(documents) >= min_docs_for_skip_claude:
            decision_log.append("deterministic sufficient → skip remaining steps")

    # ── Step 2: Known host rules (targeted DDG on known IR domains) ──
    if len(documents) < min_docs_for_skip_claude:
        host_docs = _r0_known_host_search(company, meta, args, logger)
        documents = _r0_merge_documents(documents, host_docs)
        decision_log.append(f"known-host: {len(host_docs)} found")

    # ── Step 3: General DDG search (broad PDF queries) ──
    if len(documents) < min_docs_for_skip_claude:
        ddg_docs = _r0_search_fallback_documents(company, args, logger)
        documents = _r0_merge_documents(documents, ddg_docs)
        decision_log.append(f"ddg-broad: {len(ddg_docs)} found")

    # ── Step 4: Market-specific sources (SEC API, q4cdn, disclosure) ──
    if len(documents) < min_docs_for_skip_claude:
        market_docs = _r0_market_specific_search(company, meta, args, logger)
        documents = _r0_merge_documents(documents, market_docs)
        decision_log.append(f"market-specific: {len(market_docs)} found")

    # ── Step 4b: SEC EDGAR API (if CIK known) ──
    if len(documents) < min_docs_for_skip_claude:
        sec_docs = _r0_sec_search(meta, company, logger)
        documents = _r0_merge_documents(documents, sec_docs)
        decision_log.append(f"sec-api: {len(sec_docs)} found")

    # ── Step 5: IR page parse (SSR pages only) ──
    if len(documents) < min_docs_for_skip_claude:
        page_docs = _r0_parse_ir_pages(meta, company, logger)
        documents = _r0_merge_documents(documents, page_docs)
        decision_log.append(f"ir-page-parse: {len(page_docs)} found")

    # ── Step 6: CDN-aware scoring / ranking ──
    if documents:
        documents = _r0_score_and_sort(documents)

    # ── Step 7: Short Claude fallback (only if < 3 docs) ──
    if len(documents) < min_docs_for_skip_claude:
        deterministic_count = len(documents)
        decision_log.append(
            f"escalating to Claude: {deterministic_count} deterministic doc(s) < {min_docs_for_skip_claude}"
        )
        logger.info(
            f"  R0: deterministic search found {deterministic_count} doc(s), "
            f"escalating to Claude fallback"
        )
        template = load_prompt("research_discover_ir", prompts_dir)
        context = context_block(args)
        lang_instr = lang_suffix(args.language)
        prompt = template.format(
            company=company,
            context=context,
            language_instruction=lang_instr,
        )
        _effort, _model = _qp(args, "research")
        r0_timeout = getattr(args, "r0_claude_timeout", 120)
        response = call_claude(
            prompt,
            model=_model,
            timeout=r0_timeout,
            logger=logger,
            allowed_tools=["WebSearch", "WebFetch"],
            effort=_effort,
        )
        if not response:
            logger.warning(f"  R0: Claude returned no results for {company}")
            decision_log.append("claude: no results")
        else:
            parsed_documents = extract_json_from_response(response)
            if not isinstance(parsed_documents, list):
                logger.warning(f"  R0: Invalid JSON from Claude for {company}")
                decision_log.append("claude: invalid JSON")
            else:
                claude_docs = [doc for doc in parsed_documents if isinstance(doc, dict)]
                documents = _r0_merge_documents(documents, claude_docs)
                decision_log.append(f"claude: {len(claude_docs)} found")
    else:
        decision_log.append(
            f"skipping Claude: {len(documents)} deterministic doc(s) >= {min_docs_for_skip_claude}"
        )

    # ── Decision tree log ──
    logger.info(f"  R0 decision tree: {' → '.join(decision_log)}")

    downloaded: list[Path] = []
    valid_documents = [doc for doc in documents if isinstance(doc, dict)]
    if len(valid_documents) > 6:
        logger.warning(f"  R0: discovered {len(valid_documents)} documents, truncating to 6")

    def _accept_pdf(pdf_path: Path, source_label: str) -> bool:
        """Apply company-relevance check to an IR PDF candidate.

        If irrelevant, quarantine the file under ``_processing/rejected_ir/`` with a
        ``.reason.txt`` sidecar instead of deleting. The heuristic only scans the
        first few pages and may have false-positives on parent/division reports,
        legal-name variants, or files where the company name appears past the cover.
        Manually placed files are *never* deleted: at worst they're moved to
        quarantine, where the user can recover them and override.
        """
        if _quick_relevance_check(pdf_path, company, logger):
            return True

        logger.warning(
            f"  R0: Rejected irrelevant IR document ({source_label}, "
            f"company name not found in first pages): {pdf_path.name} — quarantined"
        )
        quarantine_dir = args.processing_dir / "rejected_ir"
        try:
            quarantine_dir.mkdir(parents=True, exist_ok=True)
            target = quarantine_dir / pdf_path.name
            counter = 1
            # Avoid clobbering a same-named file from a previous rejected run.
            while target.exists():
                target = quarantine_dir / f"{pdf_path.stem}__{counter}{pdf_path.suffix}"
                counter += 1
            shutil.move(str(pdf_path), str(target))
            reason_path = target.with_suffix(target.suffix + ".reason.txt")
            reason_path.write_text(
                (
                    f"Rejected by R0 quick_relevance_check on {time.strftime('%Y-%m-%d %H:%M:%S')}.\n"
                    f"Company: {company}\n"
                    f"Source: {source_label}\n"
                    f"Reason: Company name not found in the first pages (heuristic scans the cover/intro only).\n"
                    f"\n"
                    f"If this is a false positive (parent-company report, division, legal-name "
                    f"variant, brand variant, or a doc where the company appears past page 3), "
                    f"move the file back to its original location to bypass the heuristic.\n"
                ),
                encoding="utf-8",
            )
        except Exception as e:
            logger.debug(f"  R0: Could not quarantine rejected file {pdf_path.name}: {e}")
        return False

    for doc in valid_documents[:6]:
        if not isinstance(doc, dict):
            continue
        url = doc.get("url")
        filename = doc.get("filename")
        doc_type = doc.get("type", "")
        if doc_type and doc_type not in _R0_DOCUMENT_TYPES:
            logger.warning(f"  R0: Skipping unsupported document type '{doc_type}' for {filename or url}")
            continue
        if not url or not filename:
            desc = doc.get("description", "")
            if not url:
                logger.info(f"  R0: Manual download needed: {desc}")
            continue
        filename = _r0_direct_document_filename(url, fallback=filename)
        pdf_path = pdf_dir / filename
        if pdf_path.exists():
            if _accept_pdf(pdf_path, "cached"):
                logger.info(f"  Already cached: {filename}")
                downloaded.append(pdf_path)
            continue
        if filename in workdir_pdfs:
            shutil.copy2(workdir_pdfs[filename], pdf_path)
            if _accept_pdf(pdf_path, "workdir-reuse"):
                logger.info(f"  Reused from workdir: {filename}")
                downloaded.append(pdf_path)
            continue
        result = download_pdf(url, pdf_path, logger)
        if result:
            if not _accept_pdf(result, "fresh-download"):
                continue
            downloaded.append(result)
            record_source(
                args.workdir,
                url=url,
                local_path=pdf_path,
                source_type="pdf",
                document_type=doc_type,
                title=doc.get("title", filename),
                description=doc.get("description", ""),
                is_official=True,
            )

    if valid_documents and not downloaded:
        logger.warning("  R0: discovered candidate IR documents, but none were downloadable")

    # Include any manually placed PDFs (also subject to the relevance check)
    for p in sorted(pdf_dir.glob("*.pdf")):
        if p in downloaded:
            continue
        if _accept_pdf(p, "manual-placement"):
            downloaded.append(p)

    # Log discovered IR materials
    if downloaded:
        logger.info(f"  R0: Found {len(downloaded)} IR document(s) for {company}:")
        for p in downloaded:
            logger.info(f"      \u2022 {p.name}")

    return downloaded


# Generic business-suffix tokens that should NOT be treated as distinctive markers
# (otherwise, e.g., a "МТС Банк" PDF would pass the relevance check for "Точка Банк"
# because they share the token "банк").
_GENERIC_NAME_TOKENS = frozenset({
    "банк", "банка", "банке", "банком", "холдинг", "групп", "группа", "группы",
    "company", "corp", "corporation", "inc", "ltd", "limited", "llc", "plc",
    "group", "holding", "holdings", "bank", "ао", "пао", "оао", "зао", "ооо",
})


# Basic Cyrillic→Latin transliteration so a distinctive Cyrillic token like
# "точка" also matches Latin URLs/snippets ("tochka.com", "Tochka Bank").
# Not a full GOST/ISO transliteration — just the common-case forms used in
# Russian brand domains and English-language press.
_RUS_TO_LAT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})


_NAME_TOKEN_RE = re.compile(r"[a-zа-яё0-9]+", re.IGNORECASE)


def _r0_distinctive_tokens(company: str) -> set[str]:
    """Distinctive matchable tokens for a company name.

    Drops generic suffixes (Bank/Group/ООО/etc.) and short tokens (<4 chars), then
    adds a Cyrillic→Latin transliteration for each remaining Cyrillic token so we
    can match Latin-script URLs and titles for Cyrillic-named companies (e.g.
    "точка" → also "tochka" — needed because Точка Банк's domain is tochka.com).

    Tokenisation uses a regex over alphanumerics so names with punctuation
    ("Acme, Inc." → ["acme", "inc"], not ["acme,", "inc."]) yield clean tokens
    that can actually match haystacks where the punctuation is absent.

    If the name is *only* generic tokens (rare, e.g. just "Bank"), falls back to
    every token of length ≥ 3 — better than rejecting everything.
    """
    name_lower = company.lower().strip()
    if not name_lower:
        return set()
    tokens = _NAME_TOKEN_RE.findall(name_lower)
    distinctive = [t for t in tokens if len(t) >= 4 and t not in _GENERIC_NAME_TOKENS]
    if not distinctive:
        # Pure generic-token name: fall back to anything ≥3 chars so we don't reject
        # everything outright (the post-download check is the safety net here).
        distinctive = [t for t in tokens if len(t) >= 3]
    out: set[str] = set()
    for token in distinctive:
        out.add(token)
        if any("а" <= ch <= "я" or ch == "ё" for ch in token):
            translit = token.translate(_RUS_TO_LAT)
            if translit and translit != token:
                out.add(translit)
    return out


def _r0_candidate_mentions_company(text: str, company: str) -> bool:
    """Cheap pre-download relevance check on a DDG result snippet.

    Returns True if any of these match against a lowercased ``text`` blob (built
    from title + body + decoded URL by the caller):

      - the full normalised company name appears verbatim (strongest signal), OR
      - any distinctive Cyrillic token (e.g. "точка"), OR
      - any transliterated Latin form of those tokens (e.g. "tochka").

    This is intentionally lenient: the goal is to filter the obvious garbage that
    DDG returns for queries like ``"Точка Банк" annual report pdf`` (it ranks
    unrelated MTS / Ren-Credit / Avtodom presentations as "related"). False
    positives are caught by the post-download ``_quick_relevance_check`` that
    actually parses the PDF cover.

    If the company name is purely generic ("Bank"), we fall back to requiring the
    generic token itself in the haystack — slightly conservative, but still much
    better than blindly downloading every "annual report" PDF DDG returns. The
    post-download check is the deeper safety net.
    """
    if not company.strip():
        return True
    if not text:
        return False
    haystack = text.lower()
    if company.strip().lower() in haystack:
        return True
    distinctive = _r0_distinctive_tokens(company)
    if not distinctive:
        return True
    return any(token in haystack for token in distinctive)


def _quick_relevance_check(
    pdf_path: Path,
    company_name: str,
    logger: logging.Logger,
    pages_to_scan: int = 3,
) -> bool:
    """Fast heuristic: scan the first few pages for the company name.

    Pass conditions (in order):
      1. The full normalised company name appears verbatim.
      2. For single-token names: that token appears at least once.
      3. For multi-token names: distinctive tokens (≥4 chars, not generic
         suffixes like "банк"/"group"/"corp") appear ≥3 times in total —
         single occurrences may be incidental Russian vocabulary
         (e.g. "точкам" in a disclaimer).

    On parse failure, assumes the doc is relevant (avoid false negatives).
    """
    try:
        import fitz  # PyMuPDF

        name_lower = company_name.strip().lower()
        if not name_lower:
            return True
        all_tokens = name_lower.split()
        distinctive_tokens = [
            t for t in all_tokens
            if len(t) >= 4 and t not in _GENERIC_NAME_TOKENS
        ]
        # If the name only consists of generic tokens (rare, e.g. just "Bank"),
        # fall back to any ≥4-char token — better than rejecting everything.
        if not distinctive_tokens:
            distinctive_tokens = [t for t in all_tokens if len(t) >= 4]
        # The strictness branch is decided by the ORIGINAL word count, not the
        # post-filter count: "Точка Банк" → multi-word name, even though only
        # "точка" survives the generic-suffix filter. This avoids the trap of
        # incidental Russian vocabulary (e.g. "точкам" in a disclaimer).
        is_multi_word_name = len(all_tokens) >= 2

        with fitz.open(pdf_path) as doc:
            if len(doc) == 0:
                return True  # empty PDF — let downstream handle it
            scan_limit = min(pages_to_scan, len(doc))
            text_parts = []
            for i in range(scan_limit):
                try:
                    text_parts.append(doc[i].get_text().lower())
                except Exception:
                    continue
            text = "\n".join(text_parts)

            # Strongest signal: full multi-word name appears verbatim somewhere.
            if name_lower in text:
                return True

            if not distinctive_tokens:
                return False

            # Single-word names: require the token (it's already known to be
            # distinctive — companies like "Озон", "Сбер", "Тинькофф").
            if not is_multi_word_name:
                return distinctive_tokens[0] in text

            # Multi-word names: a distinctive token appearing only once may be
            # incidental Russian vocabulary (e.g. "точкам" in a disclaimer).
            # Require ≥3 total occurrences of distinctive tokens.
            hits = sum(text.count(t) for t in distinctive_tokens)
            return hits >= 3
    except Exception as e:
        logger.debug(f"  Quick relevance check failed for {pdf_path.name}: {e}")
        return True  # on error, assume relevant to avoid false negatives


def stage_r1_r2_classify_and_pages(
    pdf_files: list[Path],
    md_dir: Path,
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
    company_name: str = "",
) -> list[dict]:
    """Classify documents and determine relevant page ranges (Stages R1–R2).

    Returns a list of dicts: ``{"pdf": Path, "md": Path, "page_range": str, "cached": bool}``.
    """
    template = load_prompt("research_classify_document", prompts_dir)
    context = context_block(args)
    lang_instr = lang_suffix(args.language)
    md_dir.mkdir(parents=True, exist_ok=True)
    company = company_name or args.company

    plan: list[dict] = []

    for pdf_path in pdf_files:
        md_path = md_dir / pdf_path.with_suffix(".md").name
        if md_path.exists() and _is_md_content_valid(md_path):
            logger.info(f"  R1: Already converted (cached): {md_path.name}")
            plan.append({"pdf": pdf_path, "md": md_path, "page_range": "", "cached": True})
            continue
        elif md_path.exists():
            logger.warning(f"  R1: Cached file has no real content, reconverting: {md_path.name}")
            md_path.unlink()

        # Determine total pages via PyMuPDF if available
        total_pages = _get_pdf_page_count(pdf_path, logger)
        if total_pages is None:
            logger.warning(f"  R1: Cannot read page count for {pdf_path.name}, will convert all")
            plan.append({"pdf": pdf_path, "md": md_path, "page_range": "1-999", "cached": False})
            continue

        # Short documents: quick relevance check, then convert entirely
        if total_pages <= 30:
            if company and not _quick_relevance_check(pdf_path, company, logger):
                logger.warning(f"  R1: Skipping irrelevant document (not about '{company}'): {pdf_path.name}")
                continue
            logger.info(f"  R1: Short document ({total_pages} pages), converting all: {pdf_path.name}")
            plan.append({"pdf": pdf_path, "md": md_path, "page_range": f"1-{total_pages}", "cached": False})
            continue

        # Long documents: ask Claude to classify and pick pages
        preview_pages = min(5, total_pages)
        prompt = template.format(
            filename=pdf_path.name,
            total_pages=total_pages,
            context=context,
            preview_pages=preview_pages,
            language_instruction=lang_instr,
            company=company,
        )

        _effort, _model = _qp(args, "relevance")
        response = call_claude(
            f"{prompt}\n\nRead this PDF file (first {preview_pages} pages): {pdf_path}",
            model=_model,
            timeout=args.timeout,
            logger=logger,
            extra_allowed_dirs=[pdf_path.parent],
            effort=_effort,
        )

        if not response:
            logger.warning(f"  R2: Classification failed for {pdf_path.name}, converting all")
            plan.append({"pdf": pdf_path, "md": md_path, "page_range": f"1-{total_pages}", "cached": False})
            continue

        classification = extract_json_from_response(response)
        if not isinstance(classification, dict):
            logger.warning(f"  R2: Invalid classification JSON for {pdf_path.name}, converting all")
            plan.append({"pdf": pdf_path, "md": md_path, "page_range": f"1-{total_pages}", "cached": False})
            continue

        if classification.get("relevant") is False:
            rationale = classification.get("rationale", "")
            logger.warning(f"  R2: Skipping irrelevant document (not about '{company}'): {pdf_path.name}")
            if rationale:
                logger.info(f"      Reason: {rationale}")
            continue

        if classification.get("convert_all", False):
            page_range = f"1-{total_pages}"
        else:
            page_range = classification.get("page_range", f"1-{total_pages}")
            normalized_page_range = normalize_page_range(page_range, total_pages)
            if normalized_page_range is None:
                logger.warning(f"  R2: Invalid page range '{page_range}' for {pdf_path.name}, converting all")
                page_range = f"1-{total_pages}"
            else:
                page_range = normalized_page_range

        rationale = classification.get("rationale", "")
        doc_type = classification.get("doc_type", "unknown")
        if doc_type not in _R1_R2_DOCUMENT_TYPES:
            logger.warning(f"  R2: Unsupported doc_type '{doc_type}' for {pdf_path.name}, using 'other'")
            doc_type = "other"
        logger.info(f"  R2: {pdf_path.name} — {doc_type}, pages: {page_range}")
        if rationale:
            logger.debug(f"      Rationale: {rationale}")

        plan.append({"pdf": pdf_path, "md": md_path, "page_range": page_range, "cached": False})

    return plan


def _get_pdf_page_count(pdf_path: Path, logger: logging.Logger) -> int | None:
    """Return the number of pages in a PDF, or None if PyMuPDF is unavailable."""
    try:
        import fitz  # PyMuPDF

        with fitz.open(pdf_path) as doc:
            return len(doc)
    except ImportError:
        logger.debug("  PyMuPDF (fitz) not installed — cannot count PDF pages")
        return None
    except Exception as e:
        logger.warning(f"  Could not read {pdf_path.name}: {e}")
        return None


def stage_r3_convert(
    conversion_plan: list[dict],
    args: Namespace,
    logger: logging.Logger,
) -> list[Path]:
    """Convert PDFs to Markdown based on R1-R2 plan (Stage R3)."""
    converted: list[Path] = []
    pdf_converter = args.pdf_converter or _detect_pdf_converter()

    # Separate cached items from items that need conversion.
    cached = [item for item in conversion_plan if item["cached"]]
    to_convert = [item for item in conversion_plan if not item["cached"]]

    for item in cached:
        converted.append(item["md"])

    if not to_convert:
        return converted

    model = args.model or "sonnet"
    r3_workers = min(len(to_convert), getattr(args, "research_workers", 2), 2)

    def _convert_one(item: dict) -> Path | None:
        return convert_pdf_pages(
            item["pdf"],
            item["md"],
            item["page_range"],
            logger,
            model=model,
            pdf_converter=pdf_converter,
        )

    if r3_workers <= 1:
        for item in to_convert:
            result = _convert_one(item)
            if result:
                converted.append(result)
            else:
                logger.warning(f"  R3: Conversion failed for {item['pdf'].name}")
    else:
        logger.info(f"  R3: Converting {len(to_convert)} PDF(s) with {r3_workers} workers")
        with ThreadPoolExecutor(max_workers=r3_workers) as pool:
            future_to_item = {pool.submit(_convert_one, item): item for item in to_convert}
            for future in as_completed(future_to_item):
                item = future_to_item[future]
                try:
                    result = future.result(timeout=args.timeout + args.future_timeout)
                    if result:
                        converted.append(result)
                    else:
                        logger.warning(f"  R3: Conversion failed for {item['pdf'].name}")
                except Exception as e:
                    logger.warning(f"  R3: Conversion error for {item['pdf'].name}: {e!r}")

    return converted


def stage_r4_copy_to_workdir(
    md_files: list[Path],
    pdf_files: list[Path],
    company_name: str,
    args: Namespace,
    logger: logging.Logger,
) -> list[Path]:
    """Copy converted MD files to the working directory (Stage R4).

    If research_dir is already inside workdir, skip copying — files are
    already accessible via collect_materials().
    """
    # Check if research_dir IS the expected Materials/IR Research/ path
    expected_ir_dir = (args.workdir / DIR_MATERIALS / DIR_IR_RESEARCH).resolve()
    try:
        args.research_dir.resolve().relative_to(expected_ir_dir)
        # research_dir is the standard Materials/IR Research/ — files are already in place
        logger.info(f"  R4: {company_name}: research_dir is inside Materials/IR Research, no copy needed ({len(md_files)} files)")
        return md_files
    except ValueError:
        pass  # research_dir is external or custom, need to copy

    materials_dir = (
        args.workdir
        / DIR_MATERIALS
        / DIR_IR_RESEARCH
        / company_name
    )
    pdf_dest_dir = materials_dir / "pdf"
    md_dest_dir = materials_dir / "md"
    pdf_dest_dir.mkdir(parents=True, exist_ok=True)
    md_dest_dir.mkdir(parents=True, exist_ok=True)

    copied: list[Path] = []
    path_map: dict[Path, Path] = {}
    for pdf_path in pdf_files:
        dest = pdf_dest_dir / pdf_path.name
        shutil.copy2(pdf_path, dest)
        path_map[pdf_path] = dest
        logger.debug(f"  R4: Copied {pdf_path.name} -> {dest}")
    for md_path in md_files:
        dest = md_dest_dir / md_path.name
        shutil.copy2(md_path, dest)
        copied.append(dest)
        path_map[md_path] = dest
        logger.debug(f"  R4: Copied {md_path.name} -> {dest}")

    remap_source_local_paths(args.workdir, path_map)
    logger.info(f"  R4: {company_name}: {len(copied)} MD files -> {materials_dir}")
    return copied


def run_research_substage(
    args: Namespace,
    logger: logging.Logger,
    prompts_dir: Path,
) -> list[Path]:
    """Execute the full Research substage (R0-R4) for configured companies.

    Returns the list of MD files copied into the working directory.
    """
    research_dir = args.research_dir
    if not research_dir.exists():
        research_dir.mkdir(parents=True, exist_ok=True)

    company_dirs = sorted(
        d for d in research_dir.iterdir()
        if d.is_dir() and d.name != "company_summaries"
    )

    # Filter by --research-companies if specified; otherwise default to the target company only.
    if args.research_companies:
        requested = {c.lower() for c in args.research_companies}
        company_dirs = [d for d in company_dirs if d.name.lower() in requested]
        if not company_dirs:
            logger.warning("Research substage: none of --research-companies matched directories")
            return []
    else:
        company_dirs = [d for d in company_dirs if d.name.lower() == args.company.lower()]
        if not company_dirs:
            # Auto-create the company directory for the target company
            company_dir = research_dir / sanitize_filename(args.company, max_len=120)
            company_dir.mkdir(parents=True, exist_ok=True)
            company_dirs = [company_dir]
            logger.info(f"Research substage: created directory for '{args.company}': {company_dir}")

    logger.info("=" * 60)
    logger.info(f"Research substage: processing {len(company_dirs)} company(ies)")
    logger.info("=" * 60)

    all_copied: list[Path] = []

    for company_dir in company_dirs:
        company_name = company_dir.name
        logger.info(f"\n--- Research: {company_name} ---")

        # R0: Discover and download
        logger.info("  Stage R0: IR materials discovery & download")
        pdf_files = stage_r0_discover_ir(company_name, company_dir, args, logger, prompts_dir)
        logger.info(f"  R0: {len(pdf_files)} PDF(s) available")

        md_dir = company_dir / "md"

        # Collect standalone md files already present in md/ (manually placed or from a prior run)
        # that have no corresponding PDF entry — they bypass R1-R3 and go directly to R4.
        pdf_stems = {p.stem.lower() for p in pdf_files}
        standalone_md: list[Path] = []
        if md_dir.exists():
            for md_path in sorted(md_dir.glob("*.md")):
                if md_path.stem.lower() not in pdf_stems and md_path.stat().st_size > 0:
                    standalone_md.append(md_path)
        if standalone_md:
            logger.info(f"  Found {len(standalone_md)} standalone MD file(s) in md/")

        if not pdf_files and not standalone_md:
            logger.info(f"  No PDF or MD files for {company_name}, skipping")
            continue

        # R1-R2: Classify and determine page ranges (PDF-backed files only)
        logger.info("  Stages R1-R2: Classify documents & determine page ranges")
        plan = stage_r1_r2_classify_and_pages(pdf_files, md_dir, args, logger, prompts_dir, company_name=company_name)

        # R3: Convert
        logger.info("  Stage R3: PDF -> MD conversion")
        md_files = stage_r3_convert(plan, args, logger)
        # Merge in standalone md files (they require no conversion)
        for sm in standalone_md:
            if sm not in md_files:
                md_files.append(sm)
        if not md_files:
            logger.warning(f"  No MD files produced for {company_name}")
            continue
        logger.info(f"  R3: {len(md_files)} MD file(s) ready")

        # R4: Copy to workdir
        logger.info("  Stage R4: Copy to working directory")
        copied = stage_r4_copy_to_workdir(md_files, pdf_files, company_name, args, logger)
        all_copied.extend(copied)

    logger.info(f"\nResearch substage done: {len(all_copied)} total MD files in workdir")
    return all_copied


# ── Stage helpers ─────────────────────────────────────────────────────────


def _split_stage_4_template(template: str) -> tuple[str, str] | None:
    marker = "# Stage 4b:"
    head, separator, tail = template.partition(marker)
    if not separator or not head.strip() or not tail.strip():
        return None
    return head, f"{marker}{tail}"


def _extract_tiered_source_urls(article_text: str) -> list[tuple[str, int]]:
    """Extract per-source URLs and tiers from a Claude Stage 2 article."""
    tiered_urls: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    pattern = re.compile(r"^\s*-\s*\[T([1-4])\]\s*\[[^\]]+\]\((https?://[^)]+)\)", re.MULTILINE)
    for match in pattern.finditer(article_text):
        tier = int(match.group(1))
        url = match.group(2).strip()
        key = (url, tier)
        if key in seen:
            continue
        seen.add(key)
        tiered_urls.append(key)
    return tiered_urls


def _infer_article_tier(
    article_text: str,
    *,
    official_domains: set[str],
) -> tuple[int, list[tuple[str, int]]]:
    """Determine article tier and preserve per-source tier mappings when available."""
    tiered_urls = _extract_tiered_source_urls(article_text)
    if tiered_urls:
        dominant_tier = min(tier for _, tier in tiered_urls)
        return dominant_tier, tiered_urls

    tier_match = re.search(r"<!--\s*source_tier:\s*(\d)\s*-->", article_text)
    fallback_tier = int(tier_match.group(1)) if tier_match and int(tier_match.group(1)) in (1, 2, 3, 4) else None

    raw_urls = [u.strip("()") for u in re.findall(r"\(https?://[^\)]+\)", article_text)]
    seen_urls: set[str] = set()
    deduped_urls: list[str] = []
    for url in raw_urls:
        if url in seen_urls:
            continue
        seen_urls.add(url)
        deduped_urls.append(url)

    if fallback_tier is None:
        fallback_tier = 3
        for src_url in deduped_urls:
            if _extract_domain(src_url) in official_domains:
                fallback_tier = 2
                break

    return fallback_tier, [(url, fallback_tier) for url in deduped_urls]


def _tier_to_document_type(source_tier: int) -> str:
    return {
        1: "strategic_doc",
        2: "press_release",
        3: "article",
        4: "secondary",
    }.get(source_tier, "article")


def _postprocess_citations(text: str, logger: logging.Logger, language: str = "en") -> str:
    """Deterministic post-processing: convert leftover [SRC:] tags to [^N] footnotes.

    If Claude's Pass 2 already produced proper [^N] footnotes, this is a no-op.
    If [SRC:] tags remain unconverted, they are collected into a footnote section.
    Also validates that footnote definitions reference actual filenames.
    """
    sources_header = "Источники" if language == "ru" else "Sources"
    stub_text = "источник не указан" if language == "ru" else "source not specified"

    # Check if there are unconverted [SRC:] tags
    src_pattern = re.compile(
        r"\[SRC:\s*([^\]]+)\]",
    )
    src_matches = list(src_pattern.finditer(text))
    if not src_matches:
        # No leftover [SRC:] tags — Claude did its job.
        # Validate: every [^N] ref has a matching [^N]: definition.
        fn_refs = set(re.findall(r"\[\^(\d+)\](?!:)", text))
        fn_defs = set(re.findall(r"^\[\^(\d+)\]:", text, re.MULTILINE))
        orphans = fn_refs - fn_defs
        if orphans:
            logger.warning(f"  Citation post-processing: {len(orphans)} orphan footnote(s) — adding stub definitions")
            # Ensure there's a Sources section
            if not re.search(r"^##\s*(Sources|Источники)", text, re.MULTILINE | re.IGNORECASE):
                text = text.rstrip() + f"\n\n## {sources_header}\n"
            stubs = "\n".join(f"[^{n}]: {stub_text}" for n in sorted(orphans, key=int))
            text = text.rstrip() + "\n" + stubs + "\n"
        return text

    logger.info(f"  Citation post-processing: converting {len(src_matches)} leftover [SRC:] tags to footnotes")

    # Collect unique SRC definitions and assign footnote numbers
    # Start numbering after any existing [^N] footnotes
    existing_fn = re.findall(r"\[\^(\d+)\]", text)
    next_fn = max((int(n) for n in existing_fn), default=0) + 1

    src_to_fn: dict[str, int] = {}
    fn_definitions: list[str] = []

    def _replace_src(m: re.Match) -> str:
        nonlocal next_fn
        src_content = m.group(1).strip()
        if src_content not in src_to_fn:
            src_to_fn[src_content] = next_fn
            # Parse directness marker
            evidence = ""
            for marker in ("INDIRECT", "DIRECT", "DECLARED", "SUPPORTED", "INFERRED"):
                if marker in src_content.upper():
                    if marker == "DIRECT":
                        evidence = "[DECLARED]"
                    elif marker == "INDIRECT":
                        evidence = "[INFERRED]"
                    else:
                        evidence = f"[{marker}]"
                    break
            if not evidence:
                evidence = "[SUPPORTED]"
            # Clean up the source reference and split into filename + location
            clean_ref = re.sub(r",?\s*(DIRECT|INDIRECT|DECLARED|SUPPORTED|INFERRED)\s*", "", src_content, flags=re.IGNORECASE).strip()
            # Split "file.md, стр. 5 / строки 10-20" into filename and location
            parts = re.split(r",\s*", clean_ref, maxsplit=1)
            filename_part = normalize_citation_filename(parts[0].strip())
            location_part = parts[1].strip() if len(parts) > 1 else ""
            # Format: `filename.md`, стр. X — matching Stage 7 parser expectations
            if location_part:
                fn_definitions.append(f"[^{next_fn}]: {evidence} `{filename_part}`, {location_part}")
            else:
                fn_definitions.append(f"[^{next_fn}]: {evidence} `{filename_part}`")
            next_fn += 1
        return f"[^{src_to_fn[src_content]}]"

    result = src_pattern.sub(_replace_src, text)

    # Append footnote definitions if we added any
    if fn_definitions:
        # Check if there's already a Sources section
        if not re.search(r"^##\s*(Sources|Источники)", result, re.MULTILINE | re.IGNORECASE):
            result = result.rstrip() + f"\n\n## {sources_header}\n\n"
        result = result.rstrip() + "\n" + "\n".join(fn_definitions) + "\n"

    return result


def _allowed_citation_filenames(materials: list[Path], workdir: Path) -> set[str]:
    aliases: set[str] = set()
    for path in materials:
        aliases.add(path.name)
        try:
            aliases.add(path.relative_to(workdir).as_posix())
        except ValueError:
            pass
    return aliases


def _select_citation_repair_materials(draft: str, materials: list[Path], workdir: Path) -> list[Path]:
    alias_to_path: dict[str, Path] = {}
    for path in materials:
        alias_to_path[path.name.lower()] = path
        try:
            alias_to_path[path.relative_to(workdir).as_posix().lower()] = path
        except ValueError:
            pass

    cited: list[Path] = []
    seen: set[Path] = set()
    for raw_name in re.findall(r"`([^`]+\.md)`", draft):
        cleaned = raw_name.strip().replace("\\", "/").strip("/").lower()
        candidate = alias_to_path.get(cleaned) or alias_to_path.get(normalize_citation_filename(raw_name).lower())
        if candidate and candidate not in seen:
            cited.append(candidate)
            seen.add(candidate)
    return cited or materials


_TRUNCATED_CITATION_RE = re.compile(r"`([^`\n]+\.md)`")


def _resolve_truncated_citations(text: str, materials: list[Path]) -> tuple[str, int]:
    """Replace abbreviated citation filenames with the actual material basename.

    Synthesis and repair LLMs sometimes shorten long filenames using ``...``
    when the corpus has very long basenames (real-world: Stage 2 articles named
    ``01_T1_claude_research_<long Russian title>.md`` ~80 chars each). The
    validator does an exact string match against the materials list, so an
    abbreviated form like ``01_T1_...Финансовые результаты...md`` is rejected
    despite being unambiguous from the leading ``NN_TM_`` prefix that Stage 2
    article naming uses by construction.

    For every backtick-wrapped ``*.md`` reference in *text* that contains
    ``...``, we extract the leading non-``...`` fragment and look for a single
    material whose basename starts with it. Exactly-one-match is substituted
    with the full basename; ambiguous (0 or 2+ matches) cases are left alone
    so the validator and LLM-repair can still flag them.

    Returns the rewritten text and the number of substitutions performed (for
    logging visibility — silent substitution would mask interesting cases).
    """
    if not materials or "..." not in text:
        return text, 0

    basenames = sorted({p.name for p in materials})
    substitutions = 0

    def _resolve(match: re.Match) -> str:
        nonlocal substitutions
        cited = match.group(1)
        if "..." not in cited:
            return match.group(0)
        # Take the part before the first "..."; strip any path prefix.
        leading = cited.split("...", 1)[0]
        leading = leading.rsplit("/", 1)[-1].strip()
        # Require a non-trivial prefix. "01_" (3 chars) is too generic and could
        # match multiple files in future corpora — bump to 5 chars to ensure the
        # prefix carries real identity. Stage 2 articles use "NN_TM_" (6 chars),
        # so legitimate cases still resolve. Marginal cases (4-char identifiers)
        # fall through to LLM repair.
        if len(leading) < 5:
            return match.group(0)
        candidates = [name for name in basenames if name.startswith(leading)]
        if len(candidates) == 1:
            substitutions += 1
            return f"`{candidates[0]}`"
        return match.group(0)

    return _TRUNCATED_CITATION_RE.sub(_resolve, text), substitutions


def _dump_failed_draft(
    processing_dir: Path,
    filename: str,
    content: str,
    issues: list[str],
    logger: logging.Logger,
) -> None:
    """Persist a citation-failed draft to ``_processing/`` for later diagnosis.

    Adds a comment header listing the validation issues so a human can see what
    was wrong without re-running the validator. Idempotent — overwrites any
    previous dump from a prior failed run with the same label.
    """
    try:
        processing_dir.mkdir(parents=True, exist_ok=True)
        path = processing_dir / filename
        header_lines = [
            "<!-- Citation validation failed; saved for diagnostics. -->",
            f"<!-- Issues: {len(issues)} -->",
        ]
        for issue in issues:
            header_lines.append(f"<!--   - {issue} -->")
        header_lines.append("")
        path.write_text("\n".join(header_lines) + "\n" + content, encoding="utf-8")
        logger.error(f"  Failed draft saved for diagnostics: {path}")
    except OSError as exc:
        logger.error(f"  Could not save failed draft to {filename}: {exc}")


def _repair_citation_artifact(
    draft: str,
    *,
    args: Namespace,
    logger: logging.Logger,
    materials: list[Path],
    require_evidence: bool = False,
    failure_dump_label: str | None = None,
) -> tuple[str, bool, list[str]]:
    """Validate and (if needed) repair markdown citations in a draft artifact.

    Pipeline:
      1. Deterministic ``...`` truncation resolver (fixes most LLM-shortened
         filenames before validation runs — cheap, no LLM call).
      2. Validate. On success, return.
      3. Save the post-resolver draft under ``_processing/<label>_initial_draft.md``
         so a human can inspect what synthesis produced after deterministic fixes.
      4. If issues are repairable, retry with an LLM call constrained to the
         actually-cited materials. Save the repaired draft on failure too.

    When ``failure_dump_label`` is provided, both diagnostic dumps include a
    header listing the validation issues — invaluable for debugging recurrent
    citation failures without rerunning the whole stage.
    """
    allowed_filenames = _allowed_citation_filenames(materials, args.workdir)

    # Deterministic pre-pass: many "unknown markdown filename" failures are LLM
    # shortening long basenames with ``...``. Resolve these by unique-prefix
    # match before triggering a costly LLM repair attempt.
    draft, substitutions = _resolve_truncated_citations(draft, materials)
    if substitutions:
        logger.info(
            f"  Citation resolver: substituted {substitutions} abbreviated filename(s) "
            f"with the matching basename from the materials list"
        )

    citations_ok, citation_issues = validate_citation_artifact(
        draft,
        require_evidence=require_evidence,
        allowed_filenames=allowed_filenames,
    )
    if citations_ok:
        return draft, True, []

    # Save the initial (pre-repair) draft so we can inspect what synthesis produced
    # and which footnotes were broken from the start.
    if failure_dump_label:
        _dump_failed_draft(
            args.processing_dir,
            f"{failure_dump_label}_initial_draft.md",
            draft,
            citation_issues,
            logger,
        )

    no_footnotes = any("no footnote references found" in issue for issue in citation_issues)
    repairable = any(
        "unknown markdown filename" in issue
        or "missing page/slide/line location" in issue
        or "missing an evidence marker" in issue
        or "no footnote references found" in issue
        for issue in citation_issues
    )
    if not repairable:
        return draft, False, citation_issues

    repair_materials = _select_citation_repair_materials(draft, materials, args.workdir)
    if no_footnotes and not repair_materials:
        repair_materials = materials[:10]
    logger.info(
        f"  Citation repair: retrying with {len(repair_materials)} source file(s) after {len(citation_issues)} validation issue(s)"
    )
    evidence_rule = (
        "- preserve or add exactly one evidence marker per footnote: [DECLARED], [SUPPORTED], or [INFERRED]\n"
        if require_evidence
        else ""
    )
    filename_verbatim_rule = (
        "**FILENAMES MUST BE COPIED VERBATIM from the file listing.** Do not abbreviate "
        "with `...`. Do not shorten. Do not translate. If a filename is 80 characters "
        "long, copy all 80 characters. An abbreviated filename will be rejected."
    )
    if no_footnotes:
        repair_prompt = (
            f"Add footnote citations to this markdown note about {args.company}.\n\n"
            "The document has NO footnote references — you MUST add them.\n\n"
            "Return the FULL markdown document with these changes:\n"
            "1. Add `[^N]` markers after every factual claim, figure, or metric in the body text\n"
            "2. Add a `## Sources` section at the end with footnote definitions\n"
            "3. Each footnote definition MUST reference the **exact source filename** from the file listing\n"
            f"4. {filename_verbatim_rule}\n"
            "5. Include a concrete location: `стр. X`, `слайд Y`, or `строки A-B`\n"
            "6. Format: `[^N]: \\`filename.md\\`, стр. X / строки Y–Z — краткое описание`\n"
            f"{evidence_rule}"
            "7. Convert any existing `[SRC: ...]` tags into proper `[^N]` footnotes\n"
            "8. Keep ALL body text and section structure intact — do not shorten or summarize\n\n"
            f"Draft markdown:\n\n{draft}"
        )
    else:
        repair_prompt = (
            f"Repair the citations in this markdown note about {args.company}.\n\n"
            "Return the FULL corrected markdown document.\n"
            "Keep all body text and section structure intact.\n\n"
            f"{filename_verbatim_rule}\n\n"
            "Rewrite footnote definitions conservatively so that every footnote:\n"
            "- cites only exact markdown basenames from the source file list (verbatim, no `...`)\n"
            "- includes a concrete location: `стр. X`, `слайд Y`, or `строки A-B`\n"
            "- uses line numbers for web articles when no page/slide marker exists\n"
            f"{evidence_rule}"
            "- does not invent unsupported facts or sources\n\n"
            "If a footnote already has correct content, keep it.\n\n"
            f"Draft markdown:\n\n{draft}"
        )
    repaired = call_claude_with_files(
        repair_prompt,
        repair_materials,
        args.model or "sonnet",
        args.timeout,
        logger,
        effort="medium",
    )
    if not repaired:
        return draft, False, citation_issues

    repaired = _postprocess_citations(repaired, logger, language=args.language)
    # Same deterministic resolver pass as on the initial draft — repair LLMs
    # can still emit "..."-abbreviated filenames despite the prompt rule, and
    # there's no point triggering a *third* LLM call when prefix-match resolves
    # them for free.
    repaired, repair_substitutions = _resolve_truncated_citations(repaired, materials)
    if repair_substitutions:
        logger.info(
            f"  Citation resolver (post-repair): substituted {repair_substitutions} "
            f"abbreviated filename(s) in the repaired draft"
        )
    citations_ok, repaired_issues = validate_citation_artifact(
        repaired,
        require_evidence=require_evidence,
        allowed_filenames=allowed_filenames,
    )
    if citations_ok:
        return repaired, True, []
    # Repair attempted but still invalid — preserve the repaired draft too so we
    # can compare what changed (or didn't) between initial and repair attempts.
    if failure_dump_label:
        _dump_failed_draft(
            args.processing_dir,
            f"{failure_dump_label}_repaired_draft.md",
            repaired,
            repaired_issues,
            logger,
        )
    return repaired, False, repaired_issues


def _two_pass_or_direct(
    materials: list[Path],
    args: Namespace,
    logger: logging.Logger,
    *,
    prompt: str,
    extract_prompt: str,
    extract_task: str,
    synthesize_task: str,
    reduction_instruction: str,
    reduction_task: str,
    extracted_data_label: str = "Extracted data",
    timeout_multiplier: int = 1,
) -> str | None:
    if not materials:
        logger.error("No materials available for synthesis")
        return None

    total_size = estimate_text_size(materials)
    logger.info(f"Materials: {len(materials)} files, ~{total_size // 1024} KB")
    if total_size <= 0:
        logger.error("No readable markdown content available for synthesis")
        return None

    if total_size <= args.max_context_chars:
        _effort, _model = _qp(args, synthesize_task)
        return call_claude_with_files(
            prompt, materials, _model, args.timeout * timeout_multiplier, logger, effort=_effort,
        )

    logger.info("Large material set — two-pass processing")
    # Pre-split any single .md file that exceeds chunk_size so a giant document
    # doesn't end up alone in one over-budget chunk.
    split_dir = args.processing_dir / "_splits" / extract_task
    materials_for_chunking, alias_map = split_large_markdown_files(
        materials, args.chunk_size, split_dir,
    )
    chunks = chunk_file_list(materials_for_chunking, args.chunk_size)
    _eff_extract, _mod_extract = _qp(args, extract_task)
    pass1_workers = min(len(chunks), args.pass1_workers)

    extracts, coverage_warning = _run_pass1_extract(
        chunks, args, logger,
        extract_prompt=extract_prompt,
        extract_task=extract_task,
        model=_mod_extract,
        effort=_eff_extract,
        pass1_workers=pass1_workers,
        alias_map=alias_map,
    )
    if not extracts:
        logger.error("Pass 1 produced no extracts — every chunk failed")
        return None

    combined = _reduce_extracts_to_fit_context(
        extracts, args, logger,
        reduction_instruction=reduction_instruction,
        reduction_task=reduction_task,
    )
    if not combined:
        return None
    # Belt-and-braces: rewrite any split filenames that survived reduction so the
    # final synthesis prompt only sees original corpus filenames.
    if alias_map:
        combined = rewrite_split_filenames(combined, alias_map)

    if coverage_warning:
        # Surface partial-failure context to the synthesizing model so it can
        # qualify confidence in the final artifact (and to humans reading the doc).
        combined = f"{coverage_warning}\n\n{combined}"

    full_prompt = f"{prompt}\n\n{extracted_data_label}:\n{combined}"
    _effort, _model = _qp(args, synthesize_task)
    result = call_claude(full_prompt, _model, args.timeout * timeout_multiplier, logger, effort=_effort)
    if result and coverage_warning:
        # Prepend a visible coverage banner to the final artifact too — synthesis
        # prompts may not reproduce the warning verbatim.
        result = f"{coverage_warning}\n\n{result}"
    return result


_PASS1_FAILURE_THRESHOLD = 0.20  # >20% chunk failures → fail Stage 5/6


def _run_pass1_extract(
    chunks: list[list[Path]],
    args: Namespace,
    logger: logging.Logger,
    *,
    extract_prompt: str,
    extract_task: str,
    model: str,
    effort: str,
    pass1_workers: int,
    alias_map: dict[str, str] | None = None,
    failure_threshold: float = _PASS1_FAILURE_THRESHOLD,
) -> tuple[list[str], str | None]:
    """Run Pass 1 extraction across chunks with on-disk caching and partial-failure tolerance.

    Cached extracts in ``_processing/_extracts_<task>/`` survive crashes mid-pass. The
    fingerprint over the chunk list invalidates the cache when:
      - any input file's content (not just size) changes,
      - the extraction prompt template, model, effort, or language changes,
      - the chunk layout changes.

    A single chunk failure no longer aborts the whole pass — it is logged and skipped.
    However, if more than ``failure_threshold`` of chunks fail (default 20%), the pass
    is treated as failed and an empty extract list is returned: this protects the
    user-facing Stage 5/6 artifacts from silently being synthesized from a partial
    corpus. Just below the threshold, a coverage warning string is returned alongside
    the extracts so downstream code can prepend it to the final artifact.

    Returns ``(extracts, coverage_warning)``. ``coverage_warning`` is ``None`` when
    every chunk succeeded and a human-readable banner string otherwise.
    """
    cache_dir = args.processing_dir / f"_extracts_{extract_task}"
    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_dir / "manifest.json"

    # Cross-cutting parameters that change the *meaning* of a cached extract even
    # when the input bytes are identical: prompt template, model, effort, language.
    extra = "\n".join([
        f"prompt_sha1={hashlib.sha1(extract_prompt.encode('utf-8')).hexdigest()}",
        f"model={model}",
        f"effort={effort}",
        f"language={getattr(args, 'language', '') or ''}",
        f"task={extract_task}",
    ])
    fingerprint = chunk_fingerprint(chunks, extra=extra)

    cached_fingerprint: str | None = None
    if manifest_path.exists():
        try:
            cached_fingerprint = json.loads(manifest_path.read_text(encoding="utf-8")).get("fingerprint")
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            cached_fingerprint = None

    if cached_fingerprint != fingerprint:
        # Drop stale cache (chunking changed → indices no longer aligned).
        for stale in cache_dir.glob("chunk_*.md"):
            try:
                stale.unlink()
            except OSError:
                pass
        try:
            manifest_path.write_text(
                json.dumps({"fingerprint": fingerprint}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _chunk_path(idx: int) -> Path:
        return cache_dir / f"chunk_{idx:03d}.md"

    def _load_cached(idx: int) -> str | None:
        path = _chunk_path(idx)
        if not path.exists():
            return None
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return None
        return text if text.strip() else None

    def _save(idx: int, text: str) -> None:
        try:
            _chunk_path(idx).write_text(text, encoding="utf-8")
        except OSError:
            pass

    def _process(idx: int, chunk: list[Path]) -> tuple[int, str | None]:
        cached = _load_cached(idx)
        if cached is not None:
            logger.info(f"  Pass 1 — chunk {idx}/{len(chunks)} (cached)")
            return idx, cached
        logger.info(f"  Pass 1 — chunk {idx}/{len(chunks)}")
        try:
            resp = call_claude_with_files(
                extract_prompt, chunk, model, args.timeout, logger, effort=effort,
            )
        except Exception as exc:
            logger.error(f"  Pass 1 — chunk {idx}/{len(chunks)} crashed: {exc}")
            return idx, None
        if resp:
            _save(idx, resp)
        return idx, resp

    indexed: list[tuple[int, str]] = []
    failed: list[int] = []

    if pass1_workers <= 1:
        for i, chunk in enumerate(chunks, 1):
            idx, resp = _process(i, chunk)
            if resp:
                indexed.append((idx, resp))
            else:
                failed.append(idx)
    else:
        logger.info(f"  Pass 1 — {len(chunks)} chunks with {pass1_workers} parallel workers")
        with ThreadPoolExecutor(max_workers=pass1_workers) as pool:
            futures = {pool.submit(_process, i, ch): i for i, ch in enumerate(chunks, 1)}
            for future in as_completed(futures):
                submitted_idx = futures[future]
                try:
                    idx, resp = future.result()
                except Exception as exc:
                    logger.error(f"  Pass 1 — chunk {submitted_idx}/{len(chunks)} raised: {exc}")
                    failed.append(submitted_idx)
                    continue
                if resp:
                    indexed.append((idx, resp))
                else:
                    failed.append(idx)

    coverage_warning: str | None = None
    if failed:
        failure_rate = len(failed) / len(chunks) if chunks else 0.0
        sorted_failed = sorted(failed)
        if failure_rate > failure_threshold:
            logger.error(
                f"  Pass 1 — {len(failed)}/{len(chunks)} chunk(s) failed "
                f"({failure_rate * 100:.0f}% > {failure_threshold * 100:.0f}% threshold). "
                f"Failed chunks: {sorted_failed}. Aborting Pass 1 to avoid synthesizing "
                f"a partial-corpus artifact that looks complete."
            )
            return [], None
        logger.warning(
            f"  Pass 1 — {len(failed)}/{len(chunks)} chunk(s) failed "
            f"({failure_rate * 100:.0f}%, within {failure_threshold * 100:.0f}% threshold). "
            f"Failed chunks: {sorted_failed}. Continuing with {len(indexed)} successful extract(s)."
        )
        coverage_warning = (
            f"> ⚠️ **Coverage warning:** {len(failed)}/{len(chunks)} source chunk(s) failed "
            f"extraction during Pass 1 (chunks {sorted_failed}). The synthesis below was "
            f"produced from a **partial corpus** ({len(indexed)} of {len(chunks)} chunks "
            f"= {(1 - failure_rate) * 100:.0f}% coverage). Confidence levels in the document "
            f"should be read with this gap in mind."
        )

    ordered = [text for _, text in sorted(indexed)]
    if alias_map:
        # Rewrite [SRC: foo__partNN.md, ...] → [SRC: foo.md, ...] so downstream
        # citation validation (which knows only original corpus filenames) accepts them.
        ordered = [rewrite_split_filenames(text, alias_map) for text in ordered]

    return ordered, coverage_warning


def _reduce_extracts_to_fit_context(
    extracts: list[str],
    args: Namespace,
    logger: logging.Logger,
    *,
    reduction_instruction: str,
    reduction_task: str,
) -> str | None:
    blocks = [extract.strip() for extract in extracts if extract and extract.strip()]
    if not blocks:
        return None

    round_number = 1
    combined = "\n\n---\n\n".join(blocks)
    while len(combined) > args.max_context_chars and len(blocks) > 1:
        logger.info(
            f"  Reduction pass {round_number}: extracted data is {len(combined)} chars, compacting before final synthesis"
        )
        reduced_blocks: list[str] = []
        _effort, _model = _qp(args, reduction_task)
        for i, chunk in enumerate(chunk_text_blocks(blocks, args.max_context_chars), 1):
            logger.info(f"    Reduce chunk {i}")
            prompt = (
                f"{reduction_instruction}\n\n"
                "Preserve concrete facts, names, dates, uncertainty markers, and [SRC: ...] source tags. Remove repetition.\n\n"
                f"Extracted data:\n{chunk}"
            )
            reduced = call_claude(prompt, _model, args.timeout, logger, effort=_effort)
            if reduced and reduced.strip():
                reduced_blocks.append(reduced.strip())
            else:
                reduced_blocks.append(chunk[: args.max_context_chars].rstrip())

        reduced_combined = "\n\n---\n\n".join(reduced_blocks)
        if len(reduced_combined) >= len(combined):
            logger.warning("  Reduction did not shrink the extracted data; applying a hard cap for final synthesis")
            return reduced_combined[: args.max_context_chars].rstrip()

        blocks = reduced_blocks
        combined = reduced_combined
        round_number += 1

    return combined[: args.max_context_chars].rstrip()


def stage_1_scan_and_queries(args: Namespace, logger: logging.Logger, prompts_dir: Path) -> list[str] | None:
    logger.info("=" * 60)
    logger.info("Stage 1/6: Scan and generate search queries")
    logger.info("=" * 60)

    materials = collect_materials(args.workdir)
    logger.info(f"Found {len(materials)} files in {args.workdir}")

    if args.skip_search:
        logger.info("Web search skipped (--skip-search)")
        return []

    template = load_prompt("stage_1_scan_and_queries", prompts_dir)
    summaries = file_summaries(materials[:30])
    context = context_block(args)
    lang_instr = lang_suffix(args.language)
    use_claude_search = args.search_engine == "claude"
    search_mode_instruction = _build_search_mode_instruction(args.search_engine)
    jurisdiction = _detect_jurisdiction(args.company, args.parent_company, getattr(args, "context", "") or "")
    claude_jurisdiction_block, ddg_jurisdiction_block = _build_jurisdiction_blocks(jurisdiction, args.company)
    logger.info(f"Stage 1: jurisdiction resolved as '{jurisdiction}'")

    prompt = template.format(
        company=args.company,
        parent_company=args.parent_company or "",
        context=context,
        summaries=summaries or "(empty — no materials yet)",
        search_mode_instruction=search_mode_instruction,
        jurisdiction=jurisdiction,
        claude_jurisdiction_block=claude_jurisdiction_block,
        ddg_jurisdiction_block=ddg_jurisdiction_block,
        language_instruction=lang_instr,
    )

    _effort, _model = _qp(args, "query")
    response = call_claude(prompt, _model, args.timeout, logger, effort=_effort)
    if not response:
        logger.error("Failed to generate search queries/themes")
        return None

    def _dump_raw_response(reason: str) -> None:
        """Persist Claude's raw output so the failure is debuggable after the fact."""
        try:
            dump_path = args.processing_dir / "stage_1_raw_response.txt"
            dump_path.write_text(
                f"# {reason}\n# search_engine={args.search_engine}\n\n{response}",
                encoding="utf-8",
            )
            logger.error(f"  Raw Claude response saved to {dump_path}")
        except OSError as exc:
            logger.error(f"  Could not save raw response: {exc}")

    queries = extract_json_from_response(response)
    if not isinstance(queries, list):
        logger.error("Claude returned invalid JSON")
        _dump_raw_response("Stage 1 failure: extract_json_from_response did not return a list")
        return None

    queries = [q for q in queries if isinstance(q, str)]
    if not validate_stage_1_output(args.search_engine, queries):
        logger.error(
            f"Claude returned invalid Stage 1 output for {args.search_engine} mode "
            f"(got {len(queries)} item(s); see stage_1_raw_response.txt for the response)"
        )
        _dump_raw_response(
            f"Stage 1 failure: validator rejected len={len(queries)} for mode={args.search_engine}"
        )
        return None

    label = "research themes" if use_claude_search else "search queries"
    logger.info(f"Generated {len(queries)} {label}")

    queries_path = args.processing_dir / "stage_1_queries.json"
    queries_path.write_text(json.dumps(queries, ensure_ascii=False, indent=2), encoding="utf-8")
    return queries


def stage_2_claude_web_search(
    themes: list[str] | None, args: Namespace, logger: logging.Logger, prompts_dir: Path
) -> list[Path] | None:
    logger.info("=" * 60)
    logger.info("Stage 2/6: Web research via Claude WebSearch")
    logger.info("=" * 60)

    if args.skip_search:
        logger.info("Web search skipped")
        return []
    if not themes:
        logger.error("No research themes available for Stage 2")
        return None

    template = load_prompt("stage_2_web_research_claude", prompts_dir)
    articles_dir = args.workdir / DIR_MATERIALS / DIR_ARTICLES
    articles_dir.mkdir(parents=True, exist_ok=True)
    originals_dir = articles_dir / DIR_ORIGINALS
    originals_dir.mkdir(parents=True, exist_ok=True)

    saved_articles: list[Path] = []
    ok_count = 0
    fail_count = 0
    lang_instr = lang_suffix(args.language)
    parent_note = f" (division of {args.parent_company})" if args.parent_company else ""
    context = context_block(args)

    def _research(item: tuple[int, str]) -> tuple[int, str, str | None]:
        idx, theme = item
        t0 = time.time()
        prompt = template.format(
            company=args.company,
            parent_company=parent_note,
            context=context,
            theme=theme,
            language_instruction=lang_instr,
        )
        _effort, _model = _qp(args, "research")
        result = call_claude(
            prompt,
            model=_model,
            timeout=args.timeout,
            logger=logger,
            allowed_tools=["WebSearch", "WebFetch"],
            effort=_effort,
        )
        elapsed = time.time() - t0
        logger.debug(f"  Research [{idx}/{len(themes)}] {elapsed:.1f}s: {theme[:60]}")
        return (idx, theme, result)

    logger.info(f"Parallel research ({len(themes)} themes, {args.research_workers} threads)...")
    with ThreadPoolExecutor(max_workers=args.research_workers) as pool:
        future_to_theme = {pool.submit(_research, (i, t)): t for i, t in enumerate(themes, 1)}
        for future in as_completed(future_to_theme):
            theme_text = future_to_theme[future]
            try:
                idx, theme, result = future.result(timeout=args.timeout + args.future_timeout)
                if validate_markdown_artifact(result or "", min_chars=200):
                    ok_count += 1
                    safe_theme = sanitize_filename(theme, max_len=60)
                    official_domains = _get_official_domains(_load_sources(args.workdir))
                    tier, tiered_source_urls = _infer_article_tier(result, official_domains=official_domains)
                    safe_domain = "claude_research"
                    filename = f"{idx:02d}_T{tier}_{safe_domain}_{safe_theme}.md"
                    article_path = unique_output_path(articles_dir / filename)
                    article_path.write_text(result, encoding="utf-8")
                    save_original_pages(result, originals_dir, ok_count, logger)
                    saved_articles.append(article_path)
                    # Record all extracted source URLs with their individual tiers when available.
                    for src_url, src_tier in tiered_source_urls:
                        record_source(
                            args.workdir,
                            url=src_url,
                            local_path=article_path,
                            source_type="article",
                            document_type=_tier_to_document_type(src_tier),
                            title=theme[:60],
                            source_tier=src_tier,
                        )
                    if not tiered_source_urls:
                        record_source(
                            args.workdir,
                            url=f"claude_websearch://{safe_theme}",
                            local_path=article_path,
                            source_type="article",
                            document_type=_tier_to_document_type(tier),
                            title=theme[:60],
                            source_tier=tier,
                        )
                    logger.info(f"  [{ok_count + fail_count}/{len(themes)}] Done (T{tier}): {theme[:60]} ({len(result)} chars)")
                else:
                    fail_count += 1
                    logger.warning(f"  [{ok_count + fail_count}/{len(themes)}] Empty: {theme[:60]}")
            except TimeoutError:
                fail_count += 1
                logger.warning(f"  TIMEOUT: {theme_text[:60]}")
            except Exception as e:
                fail_count += 1
                logger.warning(f"  ERROR: {theme_text[:60]} — {e!r}")

    logger.info(f"Research done: {ok_count} articles, {fail_count} errors")
    return saved_articles if saved_articles else None


def stage_2_ddg_search(
    queries: list[str] | None, args: Namespace, logger: logging.Logger, prompts_dir: Path
) -> list[Path] | None:
    logger.info("=" * 60)
    logger.info("Stage 2/6: Web search via DuckDuckGo")
    logger.info("=" * 60)

    if args.skip_search:
        logger.info("Web search skipped")
        return []
    if not queries:
        logger.error("No search queries available for Stage 2")
        return None

    if DDGS is None:
        logger.error("duckduckgo-search not installed: pip install duckduckgo-search")
        return None
    if trafilatura is None:
        logger.error("trafilatura not installed: pip install trafilatura")
        return None
    if requests is None:
        logger.error("requests not installed: pip install requests")
        return None

    template = load_prompt("stage_2_web_research_ddg", prompts_dir)
    lang_instr = lang_suffix(args.language)
    context = context_block(args)
    articles_dir = args.workdir / DIR_MATERIALS / DIR_ARTICLES
    articles_dir.mkdir(parents=True, exist_ok=True)

    all_results: list[dict] = []
    seen_urls: set[str] = set()

    def _search(query: str) -> list[dict]:
        try:
            with DDGS(timeout=30) as ddgs:
                results = list(ddgs.text(query, max_results=args.search_results_per_query))
            return [
                {"url": r.get("href", ""), "title": r.get("title", ""), "body": r.get("body", "")}
                for r in results
                if r.get("href")
            ]
        except Exception as e:
            logger.warning(f"  DDG search error for '{query[:60]}': {e!r}")
            return []

    logger.info(f"Parallel search ({len(queries)} queries, {args.download_workers} threads)...")
    with ThreadPoolExecutor(max_workers=args.download_workers) as pool:
        future_to_query = {pool.submit(_search, q): q for q in queries}
        for future in as_completed(future_to_query):
            query = future_to_query[future]
            try:
                results = future.result(timeout=args.future_timeout)
                for r in results:
                    url = r["url"]
                    if url not in seen_urls:
                        seen_urls.add(url)
                        all_results.append(r)
                logger.info(f"  '{query[:60]}' → {len(results)} results")
            except Exception as e:
                logger.warning(f"  Search error for '{query[:60]}': {e!r}")

    logger.info(f"Search done: {len(all_results)} unique URLs")
    search_results_path = args.processing_dir / "stage_2_search_results.json"
    search_results_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")

    raw_dir = args.processing_dir / "stage_2_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[dict] = []

    def _download(r: dict) -> dict | None:
        try:
            text = fetch_url_text(r["url"], max_bytes=args.http_max_bytes, timeout=30)
            if not text:
                return None
            return {**r, "text": text}
        except Exception as e:
            logger.debug(f"  Download error {r['url'][:80]}: {e!r}")
            return None

    urls_to_download = all_results[: args.max_articles * 3]
    logger.info(f"Downloading {len(urls_to_download)} pages ({args.download_workers} threads)...")
    with ThreadPoolExecutor(max_workers=args.download_workers) as pool:
        future_to_url = {pool.submit(_download, r): r["url"] for r in urls_to_download}
        for future in as_completed(future_to_url):
            try:
                result = future.result(timeout=args.future_timeout)
                if result:
                    downloaded.append(result)
                    logger.info(f"  Downloaded: {result.get('title', result['url'])[:60]} ({len(result['text'])} chars)")
            except Exception as e:
                logger.debug(f"  Download error: {e!r}")

    logger.info(f"Download done: {len(downloaded)} pages")
    saved_articles: list[Path] = []
    processed = 0

    for r in downloaded:
        if processed >= args.max_articles:
            break

        text = truncate_text_for_prompt(r["text"], max_chars=ARTICLE_PROMPT_TEXT_LIMIT)

        prompt = template.format(
            company=args.company,
            context=context,
            url=r["url"],
            title=r.get("title", "N/A"),
            text=text,
            language_instruction=lang_instr,
        )

        logger.info(f"  Processing: {r.get('title', r['url'])[:60]}...")
        _effort, _model = _qp(args, "relevance")
        response = call_claude(prompt, _model, args.timeout, logger, effort=_effort)
        if not response:
            continue

        data = extract_json_from_response(response)
        if not isinstance(data, dict) or not data.get("relevant"):
            logger.debug("  Not relevant, skipping")
            continue

        date = sanitize_filename(data.get("date", "00-00"), max_len=10, fallback="00-00")
        author = sanitize_filename(data.get("author", ""))
        title = sanitize_filename(data.get("title", "Article"))
        content = data.get("content", "")
        if not content:
            continue

        # Determine source tier (1-4) with domain-based fallback
        source_tier = data.get("source_tier", 4)
        if not isinstance(source_tier, int) or source_tier not in (1, 2, 3, 4):
            source_tier = 4
        domain = _extract_domain(r["url"])
        official_domains = _get_official_domains(_load_sources(args.workdir))
        if domain in official_domains and source_tier > 2:
            source_tier = 2  # official domain → at least tier 2

        # Map tier to document_type for sources.json
        doc_type = _tier_to_document_type(source_tier)

        # New filename format: T{tier}_{domain}_{title}.md
        safe_domain = sanitize_filename(domain.split(".")[0] if domain else "web", max_len=20)
        filename = f"{processed + 1:02d}_T{source_tier}_{safe_domain}_{title}.md"
        article_path = unique_output_path(articles_dir / filename)
        full_content = f"[Source]({r['url']})\n\n{content}"
        article_path.write_text(full_content, encoding="utf-8")
        saved_articles.append(article_path)
        processed += 1
        logger.info(f"  Saved: {article_path.name} (tier {source_tier})")
        # Extract published_year from date (format: "YY-MM" or "YYYY-MM")
        raw_date = data.get("date", "")
        pub_year = None
        if raw_date:
            ym = re.match(r"(\d{2,4})-", raw_date)
            if ym:
                y = int(ym.group(1))
                pub_year = y if y > 100 else 2000 + y

        record_source(
            args.workdir,
            url=r["url"],
            local_path=article_path,
            source_type="article",
            document_type=doc_type,
            title=data.get("title", r.get("title", "")),
            source_tier=source_tier,
            published_year=pub_year,
        )

    logger.info(f"Total saved: {len(saved_articles)} articles")
    return saved_articles if saved_articles else None


# Phase 4 / M1 — number of 3a regeneration attempts on schema-violation or
# blocking M1 finding before the stage fails without artifact (per T4/T12).
# Two attempts (one initial + one retry) is the calibrated default: enough
# to recover from a transient schema-shape miss, not enough to mask a
# systematic prompt bug.
MAX_STAGE_3A_RETRIES = 2


def _stage_3a_payload(
    args: Namespace,
    logger: logging.Logger,
    *,
    materials: list[Path],
    prompt_3a: str,
) -> tuple[dict | None, str | None]:
    """Run Stage 3a (LLM → JSON) once.

    Returns ``(parsed, raw)``: ``parsed`` is the JSON object on success
    (and ``None`` when Claude returned nothing or a non-object); ``raw``
    is the unparsed model response (or ``None`` when the call yielded
    no response at all). The caller uses ``raw`` to persist unparseable
    attempts on retry exhaustion (Phase 4.1.5 / T24).

    Schema violation is NOT a ``parsed=None`` return — that is a
    recoverable signal handled by the caller via ``parse_and_validate_schema``.
    """

    raw = _two_pass_or_direct(
        materials, args, logger,
        prompt=prompt_3a,
        extract_prompt=(
            f"Extract ALL mentions of people, positions, departments, "
            f"reporting lines, and appointments for {args.company} from the "
            f"provided files. Preserve uncertainty explicitly."
        ),
        extract_task="extract",
        synthesize_task="synthesize",
        reduction_instruction=(
            f"Consolidate extracted organizational evidence for "
            f"{args.company} into a compact working note."
        ),
        reduction_task="extract",
    )
    if not raw:
        return None, raw
    parsed = extract_json_from_response(raw)
    if isinstance(parsed, dict):
        return parsed, raw
    if logger:
        logger.warning(
            "Stage 3a: model response is not a JSON object (got %s)",
            type(parsed).__name__ if parsed is not None else "None",
        )
    return None, raw


def _dump_stage_3_failed_attempts(
    target_dir: Path,
    attempts: list[dict],
    logger: logging.Logger,
) -> None:
    """Persist all retry attempts under ``_processing/stage_3_failed_attempts/``
    when the 3a → validator loop exhausts without a clean payload (T24).

    Per-attempt file layout (``{n}`` is 1-based attempt index):

    * unparseable raw response → ``{n}.txt`` (raw text).
    * schema-violating but parseable JSON → ``{n}.json`` (parsed dict)
      plus ``{n}.schema_errors.txt`` (one error per line).
    * schema-valid + blocking M1 finding → ``{n}.json`` (parsed dict)
      plus ``{n}.findings.json`` (M1 findings as a list of dicts).

    Caller is expected to have cleared ``target_dir`` at the start of
    the stage run; this function only writes.
    """

    if not attempts:
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    for idx, entry in enumerate(attempts, start=1):
        kind = entry.get("kind")
        if kind == "unparseable":
            (target_dir / f"{idx}.txt").write_text(
                entry.get("raw") or "",
                encoding="utf-8",
            )
        elif kind == "schema_fail":
            (target_dir / f"{idx}.json").write_text(
                json.dumps(entry["payload"], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            errors = entry.get("schema_errors") or []
            (target_dir / f"{idx}.schema_errors.txt").write_text(
                "\n".join(errors),
                encoding="utf-8",
            )
        elif kind == "blocking_findings":
            (target_dir / f"{idx}.json").write_text(
                json.dumps(entry["payload"], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            (target_dir / f"{idx}.findings.json").write_text(
                json.dumps(entry.get("findings") or [], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        else:
            logger.warning(
                "Stage 3: unknown failed-attempt kind %r at index %d; skipping",
                kind, idx,
            )


def stage_3_org_structure(args: Namespace, logger: logging.Logger, prompts_dir: Path):
    """Stage 3 with Phase-4 M1 gating: ``3a (LLM→JSON) → schema check →
    M1 domain validator → retry-on-failure → 3b (LLM→markdown)``.

    Returns ``(output_path, m1_outcome)`` on success, ``None`` on failure.
    The orchestrator surfaces ``m1_outcome`` to Stage 8a via
    ``run_consistency_review(precomputed_issues=...)``.

    Failure modes (T4 / T12):
    - 3a never returned a usable JSON payload after ``MAX_STAGE_3A_RETRIES``
      attempts → return None, no artifact written, Stage 8a NOT invoked.
    - 3b call returned nothing → return None, no artifact, Stage 8a NOT
      invoked.
    """

    # Late import keeps the import graph one-way (stages → stages_m1 →
    # stages_review; not the other direction).
    import stages_m1
    from stages_review import load_rule_pack

    logger.info("=" * 60)
    logger.info("Stage 3/6: Organizational structure")
    logger.info("=" * 60)

    materials = collect_materials(args.workdir, exclude_dirs={DIR_ANALYTICS})
    template_3a = load_prompt("stage_3a_org_structure_json", prompts_dir)
    template_3b = load_prompt("stage_3b_org_structure_render", prompts_dir)
    context = context_block(args)
    lang_instr = lang_suffix(args.language)
    output_path = args.workdir / f"Org Structure (Hypothesis) {args.company}.md"

    # Phase 4.1.5 / T24 — observability slice.
    #
    # `stage_3_payload.json` is the last schema-valid 3a payload that fed
    # 3b. We delete it (and the failed-attempts cache) at the start of
    # every Stage 3 run, and only rewrite payload after a successful 3b.
    # This guarantees the FORWARD direction `payload exists → its content
    # is the JSON that produced the current artifact`, which is what
    # Phase 5 patcher needs.
    #
    # The reverse direction (`artifact exists → payload exists`) is NOT
    # guaranteed: a kill between the two write_text calls below leaves an
    # artifact without a matching payload. Phase 4.1.5 is observability,
    # not a transaction — Phase 5 will add explicit snapshots
    # (`_processing/stage_8b_snapshots/`, proposal T22) when atomicity
    # actually matters.
    #
    # Failed-attempts cache is dumped only if the 3a → validator loop
    # exhausts without a clean payload (T4/T12).
    processing_dir: Path = args.processing_dir
    processing_dir.mkdir(parents=True, exist_ok=True)
    payload_path = processing_dir / "stage_3_payload.json"
    failed_attempts_dir = processing_dir / "stage_3_failed_attempts"
    if failed_attempts_dir.exists():
        shutil.rmtree(failed_attempts_dir)
    if payload_path.exists():
        payload_path.unlink()
    failed_attempts: list[dict] = []

    # Rule pack for the M1 validator (needs ENTITY_001 / NUMERIC_001 /
    # METHODOLOGY_001 severities). Setup failure here → stage fails.
    try:
        rule_pack, _ = load_rule_pack("stage_3", args.rule_packs_dir) if hasattr(args, "rule_packs_dir") else load_rule_pack("stage_3", Path(__file__).parent / "rule_packs")
    except Exception as exc:  # noqa: BLE001 — setup error, surface verbatim
        logger.error("Stage 3 setup error: cannot load rule_packs/stage_3.yaml: %r", exc)
        return None

    # Use .replace instead of .format — the 3a template contains literal
    # `{` / `}` characters in its JSON schema example that would otherwise
    # confuse the formatter (same pattern as stages_review._build_review_prompt).
    base_prompt_3a = (
        template_3a
        .replace("{company}", args.company)
        .replace("{parent_company}", args.parent_company or "")
        .replace("{context}", context)
        .replace("{language_instruction}", lang_instr)
    )

    feedback_block = ""
    last_outcome: "stages_m1.M1ValidationOutcome | None" = None
    payload: dict | None = None

    for attempt in range(1, MAX_STAGE_3A_RETRIES + 1):
        prompt_3a = (
            base_prompt_3a if not feedback_block
            else base_prompt_3a + "\n\n## Retry feedback\n\n" + feedback_block
        )
        logger.info("Stage 3a: attempt %d/%d", attempt, MAX_STAGE_3A_RETRIES)
        candidate, raw_response = _stage_3a_payload(
            args, logger, materials=materials, prompt_3a=prompt_3a,
        )
        if candidate is None:
            failed_attempts.append({"kind": "unparseable", "raw": raw_response})
            feedback_block = (
                "Your previous response did not contain a parseable JSON "
                "object. Return exactly one fenced JSON block matching the "
                "schema."
            )
            continue

        # Schema check (T7 case #2).
        schema_res = stages_m1.parse_and_validate_schema(candidate, logger=logger)
        if not schema_res.ok:
            logger.warning(
                "Stage 3a attempt %d: schema validation failed with %d error(s); "
                "retrying with feedback.",
                attempt,
                len(schema_res.errors),
            )
            failed_attempts.append({
                "kind": "schema_fail",
                "payload": candidate,
                "schema_errors": list(schema_res.errors),
            })
            feedback_block = schema_res.feedback
            continue

        # Domain rules (T7 case #3).
        try:
            outcome = stages_m1.validate_stage_3_entities(
                candidate, rule_pack=rule_pack, logger=logger,
            )
        except ValueError as exc:
            # T7 case #1 — setup failure (missing rule, bad severity). Stage
            # fails immediately; retry won't help.
            logger.error("Stage 3 M1 setup error: %r", exc)
            return None
        if outcome.blocking_findings:
            logger.warning(
                "Stage 3a attempt %d: M1 found %d blocking finding(s); "
                "retrying with feedback.",
                attempt,
                len(outcome.blocking_findings),
            )
            failed_attempts.append({
                "kind": "blocking_findings",
                "payload": candidate,
                "findings": stages_m1.m1_findings_to_dicts(outcome),
            })
            feedback_block = stages_m1.render_blocking_feedback(outcome)
            last_outcome = outcome
            continue

        # Success: schema OK + no blocking findings (non-blocking findings
        # are surfaced via precomputed_issues by the orchestrator).
        payload = candidate
        last_outcome = outcome
        break

    if payload is None:
        logger.error(
            "Stage 3: 3a → validator loop exhausted after %d attempt(s) "
            "without a clean JSON payload; failing without artifact.",
            MAX_STAGE_3A_RETRIES,
        )
        _dump_stage_3_failed_attempts(failed_attempts_dir, failed_attempts, logger)
        return None

    # Stage 3b — render markdown from the validated JSON.
    json_text = json.dumps(payload, ensure_ascii=False, indent=2)
    prompt_3b = (
        template_3b
        .replace("{company}", args.company)
        .replace("{parent_company}", args.parent_company or "")
        .replace("{context}", context)
        .replace("{language}", args.language)
        .replace("{language_instruction}", lang_instr)
        .replace("{json_payload}", json_text)
    )
    _effort, _model = _qp(args, "synthesize")
    markdown = call_claude(
        prompt_3b, _model, args.timeout, logger, effort=_effort,
    )
    if not markdown:
        logger.error("Stage 3b returned no markdown — failing without artifact.")
        return None

    disclaimer = HYPOTHESIS_DISCLAIMER["org_structure"][args.language]
    output_path.write_text(f"{disclaimer}\n\n{markdown}", encoding="utf-8")
    # Phase 4.1.5 / T24 — persist the 3a payload that fed this artifact.
    # Written AFTER the artifact: a kill between these two calls leaves
    # an artifact without a payload (acceptable for observability), but
    # never the other way around. So `payload_path exists` always
    # implies its content is the JSON that produced the artifact on
    # disk — which is the direction Phase 5 patcher relies on.
    payload_path.write_text(json_text, encoding="utf-8")
    logger.info(f"Org structure saved: {output_path.name}")
    return output_path, last_outcome or stages_m1.M1ValidationOutcome(findings=[])


def stage_4_people_profiles(args: Namespace, logger: logging.Logger, prompts_dir: Path) -> list[Path] | None:
    logger.info("=" * 60)
    logger.info("Stage 4/6: Key people profiles")
    logger.info("=" * 60)

    org_file = args.workdir / f"Org Structure (Hypothesis) {args.company}.md"
    if not org_file.exists():
        logger.warning("Org structure file not found, skipping Stage 4")
        return None

    template = load_prompt("stage_4_people_profiles", prompts_dir)
    template_parts = _split_stage_4_template(template)
    if template_parts is None:
        logger.error("Stage 4 prompt template is missing the required '# Stage 4b:' marker")
        return None
    select_template, profile_template = template_parts
    select_prompt = select_template.format(
        org_structure_path=str(org_file),
        company=args.company,
    )

    _effort, _model = _qp(args, "select")
    people: list[dict] = []
    for attempt in range(2):
        response = call_claude_with_files(select_prompt, [org_file], _model, args.timeout, logger, effort=_effort)
        if not response:
            if attempt == 0:
                logger.warning("Selection attempt 1 returned no response, retrying...")
                continue
            logger.error("Failed to identify key people")
            return None

        parsed = extract_json_from_response(response)
        if not isinstance(parsed, list):
            if attempt == 0:
                logger.warning("Selection attempt 1 returned invalid JSON, retrying...")
                continue
            logger.error("Invalid JSON for people list")
            return None
        people = [p for p in parsed if isinstance(p, dict) and p.get("name") and p.get("position")]
        if validate_stage_4_selection(people):
            break
        if attempt == 0:
            logger.warning(
                f"Selection attempt 1: got {len(people)} people (need 2-10), retrying..."
            )
            people = []
        else:
            logger.error(
                "Stage 4 selection payload does not match the expected contract"
                f" (got {len(people)} people, need 2-10)"
            )
            return None

    logger.info(f"Identified {len(people)} key executives")
    people_dir = args.workdir / DIR_MATERIALS / DIR_PEOPLE
    people_dir.mkdir(parents=True, exist_ok=True)

    saved: list[Path] = []
    all_materials = collect_materials(args.workdir)

    # Pre-read file contents for name-based filtering (read once, reuse for every person).
    _material_texts: dict[Path, str] = {}
    for p in all_materials:
        if p == org_file:
            continue
        try:
            _material_texts[p] = p.read_text(encoding="utf-8", errors="replace")[:60_000]
        except Exception:
            pass

    # Profile validation checks for English section headings, so we use a heading-preserving
    # language instruction that translates content but keeps headings in English.
    lang_instr = lang_suffix_preserve_headings(args.language)
    context = context_block(args)
    web_allowed = not args.skip_search
    min_local_files_for_no_web = args.stage4_min_local_files
    profile_timeout = min(args.timeout, 300)

    _eff_profile, _mod_profile = _qp(args, "profile")

    def _process_person(i: int, person: dict) -> Path | None:
        name = person.get("name", "")
        position = person.get("position", "")
        if not name:
            return None

        logger.info(f"  [{i}/{len(people)}] {name} — {position}")

        # Select materials relevant to this person: org structure + files mentioning their name.
        name_lower = name.lower()
        name_parts = [part.lower() for part in name.split() if len(part) > 2]
        targeted_files = [org_file]
        other_files = []
        for p, text in _material_texts.items():
            text_lower = text.lower()
            if name_lower in text_lower or any(part in text_lower for part in name_parts):
                targeted_files.append(p)
            else:
                other_files.append(p)

        # Decide web search: escalate only when few targeted local files found.
        use_web = web_allowed and len(targeted_files) < min_local_files_for_no_web
        if use_web:
            logger.info(f"    Only {len(targeted_files)} targeted files — escalating to web search")

        # Cap at 10 relevant files; fill remaining slots with general materials.
        person_files = targeted_files[:]
        max_person_files = 10
        if len(person_files) < max_person_files:
            remaining = max_person_files - len(person_files)
            person_files.extend(other_files[:remaining])
        else:
            person_files = person_files[:max_person_files]
        logger.debug(f"    Materials: {len(person_files)} files selected ({len(targeted_files)} targeted)")

        prompt = profile_template.format(
            name=name,
            position=position,
            company=args.company,
            context=context,
            web_search_enabled="enabled" if use_web else "disabled",
            web_search_instruction=(
                f'Perform web search for "{name} {args.company}" and "{name} interview appointment career".'
                if use_web
                else "Do not use web search. Use only provided local materials."
            ),
            language_instruction=lang_instr,
        )

        tools = ["WebSearch", "WebFetch"] if use_web else None
        result = call_claude_with_files(
            prompt,
            person_files,
            _mod_profile,
            profile_timeout,
            logger,
            allowed_tools=tools,
            effort=_eff_profile,
        )

        # Fallback: retry without web search and with shorter timeout on failure.
        if not result or len(result) < STAGE_4_PROFILE_MIN_CHARS or not validate_stage_4_profile(result):
            if use_web:
                logger.info("    Retrying without web search...")
                fallback_prompt = profile_template.format(
                    name=name,
                    position=position,
                    company=args.company,
                    context=context,
                    web_search_enabled="disabled",
                    web_search_instruction="Do not use web search. Use only provided local materials.",
                    language_instruction=lang_instr,
                )
                result = call_claude_with_files(
                    fallback_prompt,
                    person_files,
                    _mod_profile,
                    min(profile_timeout, 180),
                    logger,
                    effort=_eff_profile,
                )

        if not result or len(result) < STAGE_4_PROFILE_MIN_CHARS or not validate_stage_4_profile(result):
            logger.warning("    Profile too short, skipping...")
            return None

        disclaimer = HYPOTHESIS_DISCLAIMER["profile"][args.language]
        result = f"{disclaimer}\n\n{result}"

        safe_name = sanitize_filename(name)
        profile_path = people_dir / f"{safe_name}.md"
        profile_path.write_text(result, encoding="utf-8")
        logger.info(f"    Saved: {profile_path.name}")
        return profile_path

    stage4_workers = min(len(people), args.stage4_workers)
    if stage4_workers <= 1:
        for i, person in enumerate(people, 1):
            path = _process_person(i, person)
            if path:
                saved.append(path)
    else:
        logger.info(f"  Processing {len(people)} profiles with {stage4_workers} parallel workers")
        with ThreadPoolExecutor(max_workers=stage4_workers) as pool:
            futures = {pool.submit(_process_person, i, p): i for i, p in enumerate(people, 1)}
            for future in as_completed(futures):
                try:
                    path = future.result()
                    if path:
                        saved.append(path)
                except Exception as e:
                    logger.warning(f"    Profile generation error: {e!r}")
    saved.sort(key=lambda p: p.name)

    logger.info(f"Total saved: {len(saved)} profiles")
    return saved if saved else None


def stage_5_facts_and_figures(args: Namespace, logger: logging.Logger, prompts_dir: Path) -> Path | None:
    logger.info("=" * 60)
    logger.info("Stage 5/6: Facts and figures")
    logger.info("=" * 60)

    # Stage 5 must not re-ingest its own previous output on rerun, so exclude Analytics/.
    # Stage 6 keeps Analytics/ in scope (default) because it consumes Facts and Figures.md.
    materials = collect_materials(args.workdir, exclude_dirs={DIR_ANALYTICS})
    template = load_prompt("stage_5_facts_figures", prompts_dir)
    context = context_block(args)
    lang_instr = lang_suffix(args.language)
    analytics_dir = args.workdir / DIR_ANALYTICS
    analytics_dir.mkdir(parents=True, exist_ok=True)
    output_path = analytics_dir / "Facts and Figures.md"

    prompt = template.format(
        company=args.company,
        context=context,
        language_instruction=lang_instr,
    )
    result = _two_pass_or_direct(
        materials, args, logger,
        prompt=prompt,
        extract_prompt=(
            f"Extract ALL quantitative facts, figures, metrics, dates, market shares, targets, and guidance for "
            f"{args.company} from the provided files. "
            f"For EVERY fact, tag with source: [SRC: filename.md, стр. X / строки Y–Z]. "
            f"**Copy each filename verbatim from the file listing — do NOT abbreviate with `...`, "
            f"do NOT shorten, do NOT translate. Long Russian/English filenames must be reproduced "
            f"in full, including the entire suffix.** "
            f"Preserve page markers like <!-- Страницы X–Y -->."
        ),
        extract_task="extract",
        synthesize_task="synthesize",
        reduction_instruction=(
            f"Consolidate extracted facts and figures for {args.company} into a compact analyst note. "
            f"Preserve all [SRC: ...] source tags **with their full verbatim filenames — never replace "
            f"any part of a filename with `...`**."
        ),
        reduction_task="extract",
        timeout_multiplier=2,
    )
    if not validate_markdown_artifact(result or "", min_chars=200):
        logger.error("Failed to compile facts and figures")
        return None

    result = _postprocess_citations(result, logger, language=args.language)
    result, citations_ok, citation_issues = _repair_citation_artifact(
        result,
        args=args,
        logger=logger,
        materials=materials,
        failure_dump_label="stage_5_facts",
    )
    if not citations_ok:
        logger.error("Facts and figures citation validation failed:")
        for issue in citation_issues:
            logger.error(f"  - {issue}")
        return None
    result = strip_llm_conversational_wrappers(result)
    output_path.write_text(result, encoding="utf-8")
    logger.info(f"Facts and figures saved: {output_path.name}")
    return output_path


def stage_6_generate_strategy(args: Namespace, logger: logging.Logger, prompts_dir: Path) -> Path | None:
    logger.info("=" * 60)
    logger.info("Stage 6/6: Strategy generation")
    logger.info("=" * 60)

    materials = collect_materials(args.workdir)
    template = load_prompt("stage_6_strategy_generation", prompts_dir)
    context = context_block(args)
    lang_instr = lang_suffix(args.language)
    parent_note = f"This is a division of {args.parent_company}. " if args.parent_company else ""
    output_path = args.workdir / f"Strategy (Hypothesis) {args.company}.md"

    prompt = template.format(
        company=args.company,
        parent_company=parent_note,
        context=context,
        language_instruction=lang_instr,
    )
    result = _two_pass_or_direct(
        materials, args, logger,
        prompt=prompt,
        extract_prompt=(
            f"Extract key strategic theses for {args.company} from the provided files. Group findings by "
            f"winning aspiration, where to play, how to win, capabilities, management systems, market trends, "
            f"and risks. Preserve concrete figures. "
            f"For EVERY thesis, tag with source: [SRC: filename.md, стр. X / строки Y–Z]. "
            f"**Copy each filename verbatim from the file listing — do NOT abbreviate with `...`, "
            f"do NOT shorten, do NOT translate. Long Russian/English filenames must be reproduced "
            f"in full, including the entire suffix.** "
            f"Preserve page markers like <!-- Страницы X–Y -->. "
            f"Mark each source as DIRECT (company explicitly states this strategy/target) or INDIRECT "
            f"(inferred from actions/data): [SRC: filename.md, стр. X, DIRECT] or [SRC: filename.md, стр. X, INDIRECT]."
        ),
        extract_task="extract_strategy",
        synthesize_task="synthesize_strategy",
        reduction_instruction=(
            f"Consolidate extracted strategic theses for {args.company} into a compact strategy working note. "
            f"Preserve all [SRC: ...] source tags **with their full verbatim filenames — never replace "
            f"any part of a filename with `...`**."
        ),
        reduction_task="extract_strategy",
        extracted_data_label="Extracted strategic theses",
        timeout_multiplier=2,
    )
    if not validate_markdown_artifact(result or "", min_chars=500):
        logger.error("Failed to generate strategy")
        return None

    result = _postprocess_citations(result, logger, language=args.language)
    result, citations_ok, citation_issues = _repair_citation_artifact(
        result,
        args=args,
        logger=logger,
        materials=materials,
        require_evidence=True,
        failure_dump_label="stage_6_strategy",
    )
    if not citations_ok:
        logger.error("Strategy citation validation failed:")
        for issue in citation_issues:
            logger.error(f"  - {issue}")
        return None
    result = strip_llm_conversational_wrappers(result)
    disclaimer = HYPOTHESIS_DISCLAIMER["strategy"][args.language]
    result = f"{disclaimer}\n\n{result}"
    output_path.write_text(result, encoding="utf-8")
    logger.info(f"Strategy saved: {output_path.name}")
    return output_path


def stage_7_confidence(args: Namespace, logger: logging.Logger) -> Path | None:
    """Stage 7: Evidence-based confidence scoring of the generated strategy.

    Pure Python — zero Claude calls. Parses footnotes from Strategy.md,
    matches them to sources.json metadata, and computes per-section scores.
    """
    logger.info("=" * 60)
    logger.info("Stage 7/7: Strategy confidence scoring")
    logger.info("=" * 60)

    strategy_path = args.workdir / f"Strategy (Hypothesis) {args.company}.md"
    if not strategy_path.exists():
        logger.error(f"Strategy file not found: {strategy_path}")
        return None

    # Staleness guard: if Strategy.md predates the newest source material, the score
    # may not reflect the current corpus. Warn loudly so the operator can decide to rerun.
    try:
        strategy_mtime = strategy_path.stat().st_mtime
        source_materials = collect_materials(args.workdir, exclude_dirs={DIR_ANALYTICS})
        newest_source_mtime = 0.0
        newest_source: Path | None = None
        for src in source_materials:
            # Skip downstream pipeline artifacts and the strategy file itself:
            # Sanity-check Reports and Patch Diffs are written by Stage 8a/8b
            # after Strategy.md, so they would always look newer than the corpus.
            if src == strategy_path:
                continue
            if src.name.endswith(" Sanity-check Report.md"):
                continue
            if src.name.endswith(" Patch Diff.md"):
                continue
            try:
                m = src.stat().st_mtime
            except OSError:
                continue
            if m > newest_source_mtime:
                newest_source_mtime = m
                newest_source = src
        if newest_source is not None and newest_source_mtime > strategy_mtime + 1:
            logger.warning(
                f"Strategy file is older than newest source material ({newest_source.name}); "
                f"confidence scoring may not reflect current corpus. Consider rerunning with "
                f"--from-stage 5."
            )
    except OSError:
        pass

    strategy_text = strategy_path.read_text(encoding="utf-8")
    sources_data = _load_sources(args.workdir)

    parsed = parse_strategy_citations(strategy_text)
    logger.info(
        f"  Parsed: {len(parsed['sections'])} sections, "
        f"{len(parsed['footnotes'])} footnotes"
    )

    scores = score_confidence(parsed, sources_data)
    report = format_confidence_report(scores, args.company, args.language)

    output_path = args.workdir / DIR_ANALYTICS / f"Strategy Confidence {args.company}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report, encoding="utf-8")

    # Also save raw scores as JSON for programmatic use
    json_path = output_path.with_suffix(".json")
    json_path.write_text(
        json.dumps(scores, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    logger.info(f"  Overall confidence: {scores['overall']}/100 ({scores['label']})")
    for name, data in sorted(scores["sections"].items(), key=lambda x: -x[1]["score"]):
        logger.info(f"    {name}: {data['score']}/100 ({data['label']})")
    logger.info(f"  Report saved: {output_path.name}")
    logger.info(f"  JSON saved: {json_path.name}")
    return output_path
