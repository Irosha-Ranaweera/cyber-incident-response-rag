"""
data_collector.py
-----------------
Utilities for fetching raw data from each of the four sources:
  1. NIST SP 800-61r2 (PDF)
  2. CISA Cybersecurity Advisories (HTML scraping)
  3. Stack Exchange Information Security API
  4. MITRE ATT&CK STIX JSON

All functions return a list of dicts with at minimum:
  { "text": str, "source": str, "url": str, "date": str }
"""

import os
import json
import time
import re
import logging
from pathlib import Path
from typing import List, Dict, Optional

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (compatible; RAG-Research-Bot/1.0; "
        "research project; +https://github.com/Irosha-Ranaweera/cyber-incident-response-rag)"
    )
})


def _get(url: str, timeout: int = 30, retries: int = 3, **kwargs) -> requests.Response:
    """GET with retry/back-off logic."""
    for attempt in range(retries):
        try:
            resp = SESSION.get(url, timeout=timeout, **kwargs)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            if attempt == retries - 1:
                raise
            wait = 2 ** attempt
            logger.warning("Request failed (%s), retrying in %ds…", exc, wait)
            time.sleep(wait)


# ---------------------------------------------------------------------------
# 1. NIST SP 800-61r2
# ---------------------------------------------------------------------------

NIST_URL = (
    "https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-61r2.pdf"
)


def fetch_nist_pdf(raw_dir: str) -> List[Dict]:
    """Download NIST SP 800-61r2 and extract text page-by-page."""
    raw_dir = Path(raw_dir)
    pdf_path = raw_dir / "nist_800_61r2.pdf"

    if not pdf_path.exists():
        logger.info("Downloading NIST SP 800-61r2…")
        resp = _get(NIST_URL, timeout=60)
        pdf_path.write_bytes(resp.content)
        logger.info("Saved %d bytes to %s", len(resp.content), pdf_path)
    else:
        logger.info("NIST PDF already downloaded, skipping.")

    records = []
    try:
        import pdfplumber
        with pdfplumber.open(str(pdf_path)) as pdf:
            for i, page in enumerate(tqdm(pdf.pages, desc="Extracting NIST pages")):
                text = page.extract_text() or ""
                if len(text.strip()) < 50:
                    continue
                records.append({
                    "text": text,
                    "source": "NIST SP 800-61r2",
                    "url": NIST_URL,
                    "date": "2012-08-01",
                    "section": f"page_{i+1}",
                })
    except ImportError:
        logger.warning("pdfplumber not available, falling back to PyPDF2")
        import PyPDF2
        with open(str(pdf_path), "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for i, page in enumerate(tqdm(reader.pages, desc="Extracting NIST pages")):
                text = page.extract_text() or ""
                if len(text.strip()) < 50:
                    continue
                records.append({
                    "text": text,
                    "source": "NIST SP 800-61r2",
                    "url": NIST_URL,
                    "date": "2012-08-01",
                    "section": f"page_{i+1}",
                })

    logger.info("Extracted %d pages from NIST PDF.", len(records))
    return records


# ---------------------------------------------------------------------------
# 2. CISA Advisories
# ---------------------------------------------------------------------------

CISA_BASE = "https://www.cisa.gov"
CISA_ADVISORIES_URL = f"{CISA_BASE}/news-events/cybersecurity-advisories"


_CISA_KNOWN_ADVISORIES = [
    "/news-events/cybersecurity-advisories/aa24-038a",
    "/news-events/cybersecurity-advisories/aa23-347a",
    "/news-events/cybersecurity-advisories/aa23-250a",
    "/news-events/cybersecurity-advisories/aa23-061a",
    "/news-events/cybersecurity-advisories/aa22-321a",
    "/news-events/cybersecurity-advisories/aa22-277a",
    "/news-events/cybersecurity-advisories/aa22-040a",
    "/news-events/cybersecurity-advisories/aa22-265a",
    "/news-events/cybersecurity-advisories/aa21-321a",
    "/news-events/cybersecurity-advisories/aa21-209a",
    "/news-events/cybersecurity-advisories/aa20-245a",
    "/news-events/cybersecurity-advisories/aa20-049a",
    # New advisories
    "/news-events/cybersecurity-advisories/aa24-190a",
    "/news-events/cybersecurity-advisories/aa24-131a",
    "/news-events/cybersecurity-advisories/aa24-109a",
    "/news-events/cybersecurity-advisories/aa24-060b",
    "/news-events/cybersecurity-advisories/aa23-325a",
    "/news-events/cybersecurity-advisories/aa23-319a",
    "/news-events/cybersecurity-advisories/aa23-239a",
    "/news-events/cybersecurity-advisories/aa23-215a",
    "/news-events/cybersecurity-advisories/aa23-131a",
    "/news-events/cybersecurity-advisories/aa23-108a",
    "/news-events/cybersecurity-advisories/aa23-075a",
    "/news-events/cybersecurity-advisories/aa23-040a",
    "/news-events/cybersecurity-advisories/aa22-335a",
    "/news-events/cybersecurity-advisories/aa22-320a",
    "/news-events/cybersecurity-advisories/aa22-257a",
    "/news-events/cybersecurity-advisories/aa22-228a",
    "/news-events/cybersecurity-advisories/aa22-174a",
    "/news-events/cybersecurity-advisories/aa22-158a",
    "/news-events/cybersecurity-advisories/aa22-137a",
    "/news-events/cybersecurity-advisories/aa22-131a",
    "/news-events/cybersecurity-advisories/aa22-074a",
    "/news-events/cybersecurity-advisories/aa22-057a",
    "/news-events/cybersecurity-advisories/aa21-265a",
    "/news-events/cybersecurity-advisories/aa21-243a",
    "/news-events/cybersecurity-advisories/aa21-131a",
    "/news-events/cybersecurity-advisories/aa20-283a",
    "/news-events/cybersecurity-advisories/aa20-258a",
    "/news-events/cybersecurity-advisories/aa20-133a",
    "/news-events/cybersecurity-advisories/aa20-006a",
]


def _parse_advisory_links(html: str) -> List[str]:
    """Extract advisory page URLs from the CISA listing page."""
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/news-events/cybersecurity-advisories/" in href and "?" not in href and href != "/news-events/cybersecurity-advisories":
            full = href if href.startswith("http") else CISA_BASE + href
            if full not in links:
                links.append(full)
    # Listing page is JavaScript-rendered; fall back to known advisory URLs
    if not links:
        links = [CISA_BASE + path for path in _CISA_KNOWN_ADVISORIES]
    return links


def _extract_advisory_text(html: str, url: str) -> Optional[Dict]:
    """Parse a single advisory HTML page."""
    soup = BeautifulSoup(html, "html.parser")

    # Title
    title_tag = soup.find("h1") or soup.find("h2")
    title = title_tag.get_text(strip=True) if title_tag else "Untitled Advisory"

    # Date — try common meta/time patterns
    date = ""
    time_tag = soup.find("time")
    if time_tag:
        date = time_tag.get("datetime", time_tag.get_text(strip=True))
    if not date:
        meta_date = soup.find("meta", {"name": "date"}) or soup.find(
            "meta", {"property": "article:published_time"}
        )
        if meta_date:
            date = meta_date.get("content", "")

    # Body — look for main content containers
    body = ""
    for selector in ["main", "article", ".views-row", ".field--type-text-with-summary"]:
        container = soup.select_one(selector)
        if container:
            body = container.get_text(separator="\n", strip=True)
            break
    if not body:
        body = soup.get_text(separator="\n", strip=True)

    if len(body.strip()) < 100:
        return None

    return {
        "text": f"{title}\n\n{body}",
        "source": "CISA Advisory",
        "url": url,
        "date": date,
        "section": title,
    }


def fetch_cisa_advisories(raw_dir: str, max_advisories: int = 50) -> List[Dict]:
    """Scrape CISA advisory listing page and fetch individual advisory pages."""
    cache_path = Path(raw_dir) / "cisa_advisories.json"
    if cache_path.exists():
        logger.info("Loading CISA advisories from cache.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    try:
        logger.info("Fetching CISA advisory listing…")
        resp = _get(CISA_ADVISORIES_URL, timeout=30)
        links = _parse_advisory_links(resp.text)

        # Also try paginated results
        for page_num in range(1, 4):
            try:
                paged_url = f"{CISA_ADVISORIES_URL}?page={page_num}"
                presp = _get(paged_url, timeout=20)
                links += _parse_advisory_links(presp.text)
            except Exception:
                break

        # Always include all known advisory slugs
        known_links = [CISA_BASE + path for path in _CISA_KNOWN_ADVISORIES]
        for lnk in known_links:
            if lnk not in links:
                links.append(lnk)

        # Deduplicate
        links = list(dict.fromkeys(links))[:max_advisories]
        logger.info("Found %d advisory links, fetching…", len(links))

        for url in tqdm(links, desc="Fetching CISA advisories"):
            try:
                aresp = _get(url, timeout=20)
                record = _extract_advisory_text(aresp.text, url)
                if record:
                    records.append(record)
                time.sleep(0.5)  # polite delay
            except Exception as exc:
                logger.warning("Failed to fetch %s: %s", url, exc)

    except Exception as exc:
        logger.warning("CISA scraping failed (%s). Using fallback synthetic data.", exc)
        records = _cisa_fallback()

    if not records:
        logger.warning("No CISA records fetched. Using fallback.")
        records = _cisa_fallback()

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Saved %d CISA records.", len(records))
    return records


def _cisa_fallback() -> List[Dict]:
    """Minimal synthetic CISA-style records used if scraping fails."""
    return [
        {
            "text": (
                "Alert AA22-040A: Apache Log4j Vulnerabilities\n\n"
                "CISA encourages organizations to review the Apache Log4j Vulnerability "
                "Guidance and prioritize patching. Organizations should enumerate any "
                "external-facing assets that run Log4j and upgrade to Log4j 2.15.0 or later. "
                "Apply patches immediately and monitor for signs of exploitation. "
                "Implement network segmentation and log network traffic for anomalous activity."
            ),
            "source": "CISA Advisory (fallback)",
            "url": "https://www.cisa.gov/news-events/cybersecurity-advisories/aa22-040a",
            "date": "2022-02-09",
            "section": "AA22-040A Log4j",
        },
        {
            "text": (
                "Alert AA21-321A: Iranian Government-Sponsored APT Actors\n\n"
                "FBI and CISA have observed a group of Iranian government-sponsored APT actors "
                "exploiting Fortinet and Microsoft Exchange vulnerabilities. "
                "Recommended mitigations include: patch all systems, implement multi-factor "
                "authentication, segment networks to limit lateral movement, and review "
                "logs for indicators of compromise provided in this advisory."
            ),
            "source": "CISA Advisory (fallback)",
            "url": "https://www.cisa.gov/news-events/cybersecurity-advisories/aa21-321a",
            "date": "2021-11-17",
            "section": "AA21-321A Iranian APT",
        },
        {
            "text": (
                "Ransomware Guide (September 2020)\n\n"
                "This guide provides best practices for ransomware prevention and response. "
                "Maintain offline, encrypted backups. Implement a cyber incident response plan. "
                "Use application allowlisting. Apply the Principle of Least Privilege. "
                "During an incident: isolate infected systems, report to CISA and FBI, "
                "do not pay the ransom. After containment, restore from clean backups and "
                "conduct a lessons-learned review."
            ),
            "source": "CISA Advisory (fallback)",
            "url": "https://www.cisa.gov/sites/default/files/publications/CISA_MS-ISAC_Ransomware%20Guide_S508C.pdf",
            "date": "2020-09-30",
            "section": "Ransomware Guide",
        },
    ]


# ---------------------------------------------------------------------------
# 3. Stack Exchange Information Security
# ---------------------------------------------------------------------------

SE_API = "https://api.stackexchange.com/2.3"

_SE_TAGS = ["incident-response", "malware", "forensics", "ransomware", "threat-hunting"]


def fetch_stackexchange(raw_dir: str, pagesize: int = 100) -> List[Dict]:
    """Fetch top incident-response Q&As from security.stackexchange.com across multiple tags."""
    cache_path = Path(raw_dir) / "stackexchange_ir.json"
    if cache_path.exists():
        logger.info("Loading Stack Exchange data from cache.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    all_questions: Dict[str, Dict] = {}  # question_id -> question object

    try:
        # Collect questions across all tags, deduplicating by question_id
        for tag in _SE_TAGS:
            logger.info("Fetching Stack Exchange questions for tag: %s", tag)
            try:
                params = {
                    "site": "security",
                    "tagged": tag,
                    "sort": "votes",
                    "order": "desc",
                    "pagesize": pagesize,
                    "filter": "withbody",
                    "page": 1,
                }
                resp = _get(f"{SE_API}/questions", params=params, timeout=30)
                data = resp.json()
                for q in data.get("items", []):
                    qid = str(q["question_id"])
                    if qid not in all_questions:
                        all_questions[qid] = q
                logger.info("Tag '%s': got %d questions (total unique so far: %d)",
                            tag, len(data.get("items", [])), len(all_questions))
                time.sleep(0.5)
            except Exception as exc:
                logger.warning("Failed to fetch questions for tag '%s': %s", tag, exc)

        question_ids = list(all_questions.keys())
        logger.info("Total unique questions across all tags: %d", len(question_ids))

        # Fetch answers in batches of 30
        for i in tqdm(range(0, len(question_ids), 30), desc="Fetching SE answers"):
            batch = question_ids[i: i + 30]
            ids_str = ";".join(batch)
            ans_params = {
                "site": "security",
                "sort": "votes",
                "order": "desc",
                "filter": "withbody",
                "pagesize": 5,
            }
            try:
                ans_resp = _get(
                    f"{SE_API}/questions/{ids_str}/answers",
                    params=ans_params,
                    timeout=30,
                )
                answers_by_qid: Dict[str, List] = {}
                for ans in ans_resp.json().get("items", []):
                    qid = str(ans["question_id"])
                    if qid not in answers_by_qid:
                        answers_by_qid[qid] = []
                    answers_by_qid[qid].append(ans)
            except Exception as exc:
                logger.warning("Failed to fetch answers batch: %s", exc)
                answers_by_qid = {}
            time.sleep(0.3)

            for qid in batch:
                q = all_questions[qid]
                q_body = BeautifulSoup(q.get("body", ""), "html.parser").get_text()
                q_title = q.get("title", "")
                text_parts = [f"Q: {q_title}\n\n{q_body}"]

                for ans in answers_by_qid.get(qid, [])[:3]:
                    a_body = BeautifulSoup(ans.get("body", ""), "html.parser").get_text()
                    text_parts.append(f"A (score {ans.get('score', 0)}): {a_body}")

                records.append({
                    "text": "\n\n".join(text_parts),
                    "source": "Stack Exchange Security",
                    "url": q.get("link", ""),
                    "date": "",
                    "section": q_title,
                })

    except Exception as exc:
        logger.warning("Stack Exchange fetch failed: %s", exc)
        records = _se_fallback()

    if not records:
        records = _se_fallback()

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Saved %d Stack Exchange records.", len(records))
    return records


def _se_fallback() -> List[Dict]:
    return [
        {
            "text": (
                "Q: What are the first steps when you discover a ransomware infection?\n\n"
                "A (score 142): Immediately isolate the infected machine by disconnecting from "
                "the network (unplug ethernet, disable WiFi). Do NOT power off — volatile memory "
                "may contain encryption keys or attacker artifacts. Notify your incident response "
                "team and document the time of discovery. Identify the ransomware variant using "
                "ID Ransomware (https://id-ransomware.malwarehunterteam.com/). Check for decryptors "
                "at NoMoreRansom.org before considering paying. Preserve all logs immediately."
            ),
            "source": "Stack Exchange Security (fallback)",
            "url": "https://security.stackexchange.com/questions/example1",
            "date": "",
            "section": "First steps for ransomware",
        },
        {
            "text": (
                "Q: How do you perform a proper post-incident review?\n\n"
                "A (score 98): A post-incident review (PIR), also called a lessons-learned meeting, "
                "should be held within 1–2 weeks of incident closure while details are fresh. "
                "Key agenda items: timeline reconstruction, root cause analysis (5-whys), what worked "
                "well, what failed, and action items with owners and deadlines. Document findings in "
                "an after-action report. Update the incident response plan and runbooks based on gaps."
            ),
            "source": "Stack Exchange Security (fallback)",
            "url": "https://security.stackexchange.com/questions/example2",
            "date": "",
            "section": "Post-incident review",
        },
    ]


# ---------------------------------------------------------------------------
# 4. MITRE ATT&CK
# ---------------------------------------------------------------------------

MITRE_URL = (
    "https://raw.githubusercontent.com/mitre/cti/master/"
    "enterprise-attack/enterprise-attack.json"
)


def fetch_mitre_attack(raw_dir: str) -> List[Dict]:
    """Fetch MITRE ATT&CK STIX bundle and extract techniques + mitigations."""
    raw_dir = Path(raw_dir)
    cache_path = raw_dir / "mitre_attack_techniques.json"

    if cache_path.exists():
        logger.info("Loading MITRE ATT&CK from cache.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    stix_path = raw_dir / "enterprise-attack.json"
    if not stix_path.exists():
        logger.info("Downloading MITRE ATT&CK STIX bundle (~200 MB)…")
        resp = _get(MITRE_URL, timeout=120, stream=True)
        total = int(resp.headers.get("content-length", 0))
        chunk_size = 1024 * 1024  # 1 MB
        with open(stix_path, "wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, desc="Downloading ATT&CK"
        ) as bar:
            for chunk in resp.iter_content(chunk_size=chunk_size):
                f.write(chunk)
                bar.update(len(chunk))
        logger.info("Saved STIX bundle to %s", stix_path)

    logger.info("Parsing MITRE ATT&CK STIX bundle…")
    records = []

    with open(stix_path, "r", encoding="utf-8") as f:
        bundle = json.load(f)

    objects = bundle.get("objects", [])
    logger.info("Total STIX objects: %d", len(objects))

    # Build mitigation lookup: relationship -> mitigations
    mitigations_by_technique: Dict[str, List[str]] = {}
    mitigation_texts: Dict[str, str] = {}

    for obj in objects:
        if obj.get("type") == "course-of-action":
            mitigation_texts[obj["id"]] = obj.get("description", "")

    for obj in objects:
        if obj.get("type") == "relationship" and obj.get("relationship_type") == "mitigates":
            target = obj.get("target_ref", "")
            source = obj.get("source_ref", "")
            if source in mitigation_texts:
                mitigations_by_technique.setdefault(target, []).append(
                    mitigation_texts[source]
                )

    # Extract techniques
    for obj in tqdm(objects, desc="Parsing ATT&CK techniques"):
        if obj.get("type") != "attack-pattern":
            continue

        # Only include enterprise techniques
        phases = [p.get("phase_name", "") for p in obj.get("kill_chain_phases", [])]
        # if not any("mitre-attack" in obj.get("id", "")):
        #     pass  # keep all attack-patterns

        name = obj.get("name", "")
        description = obj.get("description", "")
        detection = obj.get("x_mitre_detection", "")
        mitigations = mitigations_by_technique.get(obj["id"], [])

        text_parts = [f"Technique: {name}"]
        if description:
            text_parts.append(f"Description: {description}")
        if detection:
            text_parts.append(f"Detection: {detection}")
        if mitigations:
            text_parts.append("Mitigations:\n" + "\n".join(f"- {m[:500]}" for m in mitigations[:3]))

        full_text = "\n\n".join(text_parts)
        if len(full_text.strip()) < 80:
            continue

        # External ID (e.g. T1059)
        ext_id = ""
        for ref in obj.get("external_references", []):
            if ref.get("source_name") == "mitre-attack":
                ext_id = ref.get("external_id", "")
                break

        records.append({
            "text": full_text,
            "source": "MITRE ATT&CK",
            "url": f"https://attack.mitre.org/techniques/{ext_id}/",
            "date": "",
            "section": f"{ext_id}: {name}",
        })

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Extracted %d ATT&CK technique records.", len(records))
    return records


# ---------------------------------------------------------------------------
# ACSC / NCSC / ENISA pages
# ---------------------------------------------------------------------------

ACSC_PAGES = [
    # NCSC (UK)
    ("https://www.ncsc.gov.uk/collection/incident-management", "NCSC Incident Management", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/phishing", "NCSC Phishing Guidance", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/mitigating-malware-and-ransomware-attacks", "NCSC Malware Mitigation", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/vulnerability-management", "NCSC Vulnerability Management", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/ransomware-extortion-and-the-cyber-crime-ecosystem", "NCSC Ransomware Extortion", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/common-cyber-attacks-reducing-the-impact", "NCSC Common Cyber Attacks", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/introduction-logging-security-purposes", "NCSC Logging for Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/network-monitoring", "NCSC Network Monitoring", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/malware-protection-guidance-introduction", "NCSC Malware Protection", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/email-security-and-anti-spoofing", "NCSC Email Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/10-steps-to-cyber-security", "NCSC 10 Steps to Cyber Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/zero-trust-architecture", "NCSC Zero Trust Architecture", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/supply-chain-security", "NCSC Supply Chain Security", "NCSC"),
    ("https://www.ncsc.gov.uk/guidance/multi-factor-authentication-online-services", "NCSC MFA Guidance", "NCSC"),
    # ENISA (EU Cybersecurity Agency)
    ("https://www.enisa.europa.eu/topics/incident-management", "ENISA Incident Management", "ENISA"),
    ("https://www.enisa.europa.eu/topics/csirts-in-europe/csirt-capabilities", "ENISA CSIRT Capabilities", "ENISA"),
    ("https://www.enisa.europa.eu/topics/cyber-threats/threat-landscape", "ENISA Threat Landscape", "ENISA"),
    ("https://www.enisa.europa.eu/topics/incident-response", "ENISA Incident Response", "ENISA"),
    ("https://www.enisa.europa.eu/topics/cyber-hygiene", "ENISA Cyber Hygiene", "ENISA"),
    ("https://www.enisa.europa.eu/topics/csirts-in-europe/good-practice", "ENISA CSIRT Good Practice", "ENISA"),
]


def fetch_acsc(raw_dir: str) -> List[Dict]:
    """Scrape NCSC (UK) and ENISA guidance pages."""
    cache_path = Path(raw_dir) / "acsc_records.json"
    if cache_path.exists():
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if data:  # only use cache if non-empty
            logger.info("Loading cached NCSC/ENISA records.")
            return data

    records = []
    for entry in ACSC_PAGES:
        url, section, source_label = entry
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
                tag.decompose()
            # Try progressive content extraction
            text = ""
            for selector in ["main", "article", '[role="main"]', ".content", ".page-content",
                             ".guidance-content", "#content", "div.field--type-text-with-summary"]:
                container = soup.select_one(selector)
                if container:
                    paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3", "h4"])]
                    text = "\n".join(p for p in paragraphs if len(p) > 30)
                    if len(text) > 300:
                        break
            # Broad fallback: all meaningful text from body
            if len(text) < 300:
                body = soup.find("body") or soup
                paragraphs = [p.get_text(" ", strip=True) for p in body.find_all(["p", "li"])]
                text = "\n".join(p for p in paragraphs if len(p) > 30)
            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": source_label,
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("%s: fetched '%s' (%d chars)", source_label, section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("Fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d NCSC/ENISA records.", len(records))
    return records


# ---------------------------------------------------------------------------
# Microsoft Security Documentation
# ---------------------------------------------------------------------------

MICROSOFT_SECURITY_PAGES = [
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-overview", "Incident Response Overview"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-phishing", "Phishing Incident Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-ransomware", "Ransomware Incident Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-compromised-malicious-app", "Compromised App Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-password-spray", "Password Spray Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-dart-ransomware-approach", "DART Ransomware Approach"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-app-consent-grant", "App Consent Grant Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-credential-theft", "Credential Theft Response"),
    ("https://learn.microsoft.com/en-us/security/operations/incident-response-playbook-malware", "Malware Incident Response"),
    ("https://learn.microsoft.com/en-us/security/operations/security-operations-guide/security-operations-introduction", "Security Operations Guide"),
    ("https://learn.microsoft.com/en-us/azure/security/fundamentals/incident-response", "Azure Incident Response"),
    ("https://learn.microsoft.com/en-us/azure/security/fundamentals/best-practices-and-patterns", "Azure Security Best Practices"),
    ("https://learn.microsoft.com/en-us/security/zero-trust/zero-trust-overview", "Zero Trust Overview"),
    ("https://learn.microsoft.com/en-us/defender-endpoint/investigate-incidents", "Defender Investigate Incidents"),
    ("https://learn.microsoft.com/en-us/security/operations/siem-xdr-overview", "SIEM XDR Overview"),
]


def fetch_microsoft_security(raw_dir: str) -> List[Dict]:
    """Scrape Microsoft Security incident response documentation."""
    cache_path = Path(raw_dir) / "microsoft_security_records.json"
    if cache_path.exists():
        logger.info("Loading cached Microsoft Security records.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    for url, section in MICROSOFT_SECURITY_PAGES:
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            for tag in soup(["script", "style", "nav", "footer", "aside"]):
                tag.decompose()

            main = soup.find("main") or soup.find("article") or soup.find("div", {"id": "main-content"})
            container = main or soup
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3", "h4"])]
            text = "\n".join(p for p in paragraphs if len(p) > 40)

            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": "Microsoft Security",
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("Microsoft Security: fetched '%s' (%d chars)", section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("Microsoft Security fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d Microsoft Security records.", len(records))
    return records


# ---------------------------------------------------------------------------
# SANS Incident Response Resources
# ---------------------------------------------------------------------------

SANS_PAGES = [
    ("https://www.sans.org/white-papers/33901/", "SANS Incident Handler's Handbook"),
    ("https://www.sans.org/white-papers/36240/", "SANS Sliding Scale of Cyber Security"),
    ("https://www.sans.org/white-papers/38775/", "SANS Shell Scripting for IR"),
    ("https://www.sans.org/white-papers/39290/", "SANS SSRF Detection"),
    ("https://www.sans.org/white-papers/32998/", "SANS Building IR Capability"),
    ("https://www.sans.org/white-papers/34840/", "SANS IR Planning"),
    ("https://www.sans.org/white-papers/36967/", "SANS Memory Forensics"),
    ("https://www.sans.org/white-papers/37765/", "SANS Email Forensics"),
]


def fetch_sans(raw_dir: str) -> List[Dict]:
    """Scrape SANS incident response blog posts and guides."""
    cache_path = Path(raw_dir) / "sans_records.json"
    if cache_path.exists():
        logger.info("Loading cached SANS records.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    for url, section in SANS_PAGES:
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()

            main = (soup.find("main") or soup.find("article") or
                    soup.find("div", class_=re.compile(r"post|content|entry|blog", re.I)))
            container = main or soup
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3"])]
            text = "\n".join(p for p in paragraphs if len(p) > 40)

            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": "SANS",
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("SANS: fetched '%s' (%d chars)", section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("SANS fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d SANS records.", len(records))
    return records


# ---------------------------------------------------------------------------
# OWASP
# ---------------------------------------------------------------------------

OWASP_PAGES = [
    ("https://owasp.org/www-community/Incident_Response", "OWASP Incident Response"),
    ("https://owasp.org/www-community/attacks/Phishing", "OWASP Phishing"),
    ("https://owasp.org/www-community/attacks/Denial_of_Service", "OWASP DoS"),
    ("https://owasp.org/www-project-web-security-testing-guide/", "OWASP Web Security Testing"),
    ("https://owasp.org/www-community/attacks/SQL_Injection", "OWASP SQL Injection"),
    ("https://owasp.org/www-community/attacks/Cross_Site_Scripting_(XSS)", "OWASP XSS"),
    ("https://owasp.org/www-community/controls/Blocking_Brute_Force_Attacks", "OWASP Brute Force Defense"),
    ("https://owasp.org/www-community/attacks/Command_Injection", "OWASP Command Injection"),
]


def fetch_owasp(raw_dir: str) -> List[Dict]:
    """Scrape OWASP incident response and attack reference pages."""
    cache_path = Path(raw_dir) / "owasp_records.json"
    if cache_path.exists():
        logger.info("Loading cached OWASP records.")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    records = []
    for url, section in OWASP_PAGES:
        try:
            resp = _get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()

            main = soup.find("main") or soup.find("article") or soup.find("div", class_=re.compile(r"content|body", re.I))
            container = main or soup
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li", "h2", "h3"])]
            text = "\n".join(p for p in paragraphs if len(p) > 40)

            if len(text) > 200:
                records.append({
                    "text": text,
                    "source": "OWASP",
                    "url": url,
                    "date": "",
                    "section": section,
                })
                logger.info("OWASP: fetched '%s' (%d chars)", section, len(text))
            time.sleep(1)
        except Exception as exc:
            logger.warning("OWASP fetch failed for %s: %s", url, exc)

    cache_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Fetched %d OWASP records.", len(records))
    return records


