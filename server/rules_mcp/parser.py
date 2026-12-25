import hashlib
import json
import logging
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams
from pdfminer.pdfpage import PDFPage

from .glossary import parse_glossary
from .settings import Settings as Config

logger = logging.getLogger(__name__)

# Module-level, not per-instance: these patterns/helpers are pure text
# matching with no dependency on Config or any parser instance state, so
# compiling them once at import time (rather than per MTGRulesPDFParser())
# and keeping them free functions makes the actual hierarchy-building
# algorithm (build_rule_hierarchy, below) independently testable without a
# real PDF file or Config's data-directory side effects -- see
# server/tests/test_parser.py.
CHAPTER_PATTERN = re.compile(r"^(\d{1})\.\s+(.+)$", re.MULTILINE)
SECTION_PATTERN = re.compile(r"^(\d{3})\.\s+(.+)$", re.MULTILINE)
RULE_PATTERN = re.compile(r"^(\d{3}\.\d+)\.\s+(.+)$", re.MULTILINE)
SUBRULE_PATTERN = re.compile(r"^(\d{3}\.\d+[a-z])\.?\s+(.+)$", re.MULTILINE)


def _is_valid_chapter_heading(line: str) -> bool:
    return bool(re.match(r"^\d\.\s+[A-Z].*[a-zA-Z\)\"!]$", line.strip()))


def _is_valid_section_heading(line: str) -> bool:
    return bool(re.match(r"^\d{3}\.\s+[A-Z].*[a-zA-Z\)\"!]$", line.strip()))


def _ends_with_terminal(text: str) -> bool:
    return text.strip()[-1:] in {".", ")", '"'}


def _date_key(url: str) -> str:
    """Sort key for picking the newest rules PDF URL out of several candidates
    -- the 8-digit date embedded in the filename (e.g.
    "MagicCompRules%2020260807.pdf"), or a value that sorts first if a URL
    doesn't have one."""
    match = re.search(r"(\d{8})", url)
    return match.group(1) if match else "00000000"


_EFFECTIVE = re.compile(r"effective as of ([A-Z][a-z]+ \d{1,2}, \d{4})")


def rules_effective_date(pdf_path: Path) -> str | None:
    """The ISO date from the PDF's own "These rules are effective as of ..."
    line (first page), or None if the file is missing or the line isn't
    there."""
    try:
        text = extract_text(str(pdf_path), page_numbers=[0])
    except Exception as exc:  # pdfminer raises a zoo of types on a bad file
        logger.warning("Could not read the rules PDF's effective date: %s", exc)
        return None
    match = _EFFECTIVE.search(" ".join(text.split()))
    if not match:
        return None
    return datetime.strptime(match.group(1), "%B %d, %Y").date().isoformat()


def merge_pdf_lines(lines: list[str]) -> list[str]:
    """Joins pdfminer's raw per-line output back into one entry per logical
    heading/paragraph -- a heading line (chapter/section/rule/subrule) starts
    a new merged entry, anything else is appended (word-wrapped continuation
    text) to whatever entry is currently open."""
    merged: list[str] = []
    buffer = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if (
            CHAPTER_PATTERN.match(line)
            or SECTION_PATTERN.match(line)
            or RULE_PATTERN.match(line)
            or SUBRULE_PATTERN.match(line)
        ):
            if buffer:
                merged.append(buffer)
                buffer = ""
            buffer = line
        else:
            buffer += " " + line
    if buffer:
        merged.append(buffer)
    return merged


def build_rule_hierarchy(clean_text: list[str]) -> list[dict]:
    """Turns merged heading/paragraph lines (see merge_pdf_lines) into the
    nested chapter -> section -> rule -> subrule structure that gets written
    to the parsed-rules JSON and, from there, ingested into Chroma.

    Pure function, no I/O -- the whole point of pulling this out of
    parse_pdf() is so the actual parsing algorithm can be exercised directly
    in a test against small, realistic sample input instead of needing a
    real Comprehensive Rules PDF. See server/tests/test_parser.py, and
    CLAUDE.md's rules-mcp section (the parser bug) for why
    this specifically matters: a previous version of this same logic
    silently dropped ~30% of the whole Comprehensive Rules (807 rules parsed
    instead of ~1172) because of the exact "odd ending" case handled below.
    """
    hierarchy: list[dict] = []
    current_chapter: dict | None = None
    current_section: dict | None = None
    current_rule_id: str | None = None
    rule_text: list[str] = []
    subrule_buffer: list[dict[str, str]] = []

    def flush_rule() -> None:
        nonlocal current_rule_id, rule_text, subrule_buffer
        if current_rule_id and current_section:
            check_text = " ".join(rule_text).strip()
            # Many rules are just a short title with no terminal punctuation
            # -- e.g. "702.19. Trample" -- with the actual definition living
            # entirely in the lettered subrules underneath (702.19a, 702.19b,
            # ...). _ends_with_terminal() used to gate on this and silently
            # *drop the whole rule, subrules included* when it looked "odd" --
            # which is every keyword-ability rule in chapter 702 (~180 of
            # them) plus others like it elsewhere in the document. Keep the
            # rule regardless; only log if the ending looks off, since a
            # warning is a much cheaper mistake than losing real rules text.
            if check_text and not _ends_with_terminal(check_text):
                logger.warning("Odd rule ending detected (kept anyway) - %s", check_text)
            current_section["rules"].append(
                {
                    "rule_id": current_rule_id,
                    "text": check_text,
                    "subrules": subrule_buffer if subrule_buffer else [],
                }
            )
        current_rule_id = None
        rule_text = []
        subrule_buffer = []

    def flush_section() -> None:
        nonlocal current_section
        if current_section and current_chapter:
            current_chapter["sections"].append(current_section)
        current_section = None

    def flush_chapter() -> None:
        nonlocal current_chapter
        if current_chapter:
            hierarchy.append(current_chapter)
        current_chapter = None

    for line in clean_text:
        line = line.strip()
        if not line:
            continue

        subrule_match = SUBRULE_PATTERN.match(line)
        rule_match = RULE_PATTERN.match(line)
        section_match = SECTION_PATTERN.match(line)
        chapter_match = CHAPTER_PATTERN.match(line)

        if subrule_match:
            subrule_buffer.append(
                {"subrule_id": subrule_match.group(1), "text": subrule_match.group(2).strip()}
            )
        elif rule_match:
            flush_rule()
            current_rule_id = rule_match.group(1)
            rule_text = [rule_match.group(2).strip()]
            subrule_buffer = []
        elif section_match and _is_valid_section_heading(line):
            flush_rule()
            flush_section()
            current_section = {
                "section_id": section_match.group(1),
                "section_title": section_match.group(2),
                "rules": [],
            }
        elif chapter_match and _is_valid_chapter_heading(line):
            flush_rule()
            flush_section()
            flush_chapter()
            current_chapter = {"heading": line, "sections": []}
        else:
            if subrule_buffer:
                subrule_buffer[-1]["text"] += " " + line
            elif current_rule_id:
                rule_text.append(line)

    flush_rule()
    flush_section()
    flush_chapter()

    return hierarchy


class MTGRulesPDFParser:
    def __init__(self) -> None:
        self.data_dir = Path(Config.PDF_PARSER_DIR)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.pdf_path = self.data_dir / Config.RULES_PDF_FILENAME
        self.json_path = self.data_dir / Config.RULES_JSON_FILENAME
        self.glossary_path = self.data_dir / Config.GLOSSARY_JSON_FILENAME

        self.laparams = LAParams(
            line_overlap=0.5,
            char_margin=2.0,
            line_margin=0.5,
            word_margin=0.1,
        )

    def _get_latest_rules_url(self) -> str:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; MTG-Judge-Bot/1.0)"}
        try:
            response = requests.get(Config.MTG_RULES_INDEX_URL, timeout=30, headers=headers)
            response.raise_for_status()
            candidates = set(
                re.findall(
                    r'https?://media\.wizards\.com/\d{4}/downloads/(?:rules/)?MagicCompRules'
                    r'[^"\'\s]+\.pdf',
                    response.text,
                )
            )
            soup = BeautifulSoup(response.text, "html.parser")
            for link in soup.find_all("a", href=re.compile(r"MagicCompRules.*\.pdf")):
                href = link.get("href", "")
                # bs4's Tag.get() can theoretically return a list for a
                # multi-valued attribute -- href never is one in practice,
                # but narrow explicitly rather than assume.
                if isinstance(href, str) and href.endswith(".pdf"):
                    candidates.add(href)
            if candidates:
                latest = max(candidates, key=_date_key)
                logger.info("Found latest rules PDF link: %s", latest)
                return latest
            logger.warning("Could not find PDF link on rules index page, using fallback URL")
        except Exception as exc:
            logger.warning("Failed to fetch rules index page: %s", exc)
        logger.info("Using configured fallback rules URL: %s", Config.MTG_RULES_URL)
        return Config.MTG_RULES_URL

    def _file_needs_update(self) -> bool:
        if not self.pdf_path.exists():
            logger.info("Local PDF not found. Will download.")
            return True

        headers = {"User-Agent": "Mozilla/5.0 (compatible; MTG-Judge-Bot/1.0)"}
        try:
            url = self._get_latest_rules_url()
            response = requests.head(url, timeout=10, allow_redirects=True, headers=headers)
            if response.status_code == 200:
                remote_last_modified = response.headers.get("Last-Modified")
                local_mtime = self.pdf_path.stat().st_mtime
                if remote_last_modified:
                    try:
                        remote_dt = parsedate_to_datetime(remote_last_modified)
                        remote_ts = remote_dt.timestamp()
                        if remote_ts > local_mtime + 3600:
                            logger.info(
                                "Remote PDF updated (remote: %s, local mtime: %s)",
                                remote_last_modified,
                                datetime.fromtimestamp(local_mtime),
                            )
                            return True
                        logger.info("Local PDF is current based on Last-Modified header.")
                        return False
                    except Exception:
                        pass

                logger.info(
                    "Could not determine remote Last-Modified, falling back to content hash check"
                )
                response = requests.get(url, timeout=120, stream=True, headers=headers)
                if response.status_code == 200:
                    remote_hash = hashlib.md5()
                    for chunk in response.iter_content(chunk_size=8192):
                        remote_hash.update(chunk)
                    local_hash = hashlib.md5(self.pdf_path.read_bytes()).hexdigest()
                    return remote_hash.hexdigest() != local_hash
        except Exception as exc:
            logger.warning("Could not check for updates: %s", exc)
        return False

    def download_rules_pdf(self) -> bool:
        url = self._get_latest_rules_url()
        logger.info("Downloading MTG rules PDF from: %s", url)
        headers = {"User-Agent": "Mozilla/5.0 (compatible; MTG-Judge-Bot/1.0)"}
        try:
            response = requests.get(url, timeout=120, stream=True, headers=headers)
            response.raise_for_status()
            with open(self.pdf_path, "wb") as handle:
                for chunk in response.iter_content(chunk_size=8192):
                    handle.write(chunk)
            logger.info("Successfully downloaded rules PDF to: %s", self.pdf_path)
            return True
        except Exception as exc:
            logger.error("Failed to download rules PDF: %s", exc)
            return False

    def _extract_text(self) -> str | None:
        if not self.pdf_path.exists():
            logger.error("PDF file not found: %s", self.pdf_path)
            return None
        try:
            with open(self.pdf_path, "rb") as handle:
                total_pages = sum(1 for _ in PDFPage.get_pages(handle))
            page_indices = list(range(4, total_pages))
            return extract_text(
                str(self.pdf_path),
                page_numbers=page_indices,
                laparams=self.laparams,
            )
        except Exception as exc:
            logger.error("Failed to extract text from PDF: %s", exc)
            return None

    def write_glossary(self, text: str) -> int:
        """Writes the Glossary term index; returns how many entries it holds."""
        entries = [e.to_dict() for e in parse_glossary(text)]
        with open(self.glossary_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
        logger.info("Glossary: %d entries saved to %s", len(entries), self.glossary_path)
        return len(entries)

    def parse_glossary_only(self) -> bool:
        """For an index parsed before the glossary existed: builds just the
        glossary, without touching the rules JSON (so no re-ingest)."""
        text = self._extract_text()
        return text is not None and self.write_glossary(text) > 0

    def parse_pdf(self) -> dict | None:
        logger.info("Parsing PDF: %s", self.pdf_path)
        text = self._extract_text()
        if text is None:
            return None
        self.write_glossary(text)

        clean_text = merge_pdf_lines(text.splitlines())
        hierarchy = build_rule_hierarchy(clean_text)

        with open(self.json_path, "w", encoding="utf-8") as handle:
            json.dump(hierarchy, handle, ensure_ascii=False, indent=2)

        logger.info("Parsing complete. Saved to: %s", self.json_path)
        return {"chapters": len(hierarchy), "path": str(self.json_path)}


def refresh_if_needed() -> bool:
    """Download+parse the rules PDF only if missing or stale, else parse existing PDF
    only if the JSON output is missing. Safe to call on every server boot.

    Returns True if the JSON hierarchy was (re)written (i.e. downstream re-ingest into
    Chroma is needed), False if everything was already current.
    """
    parser = MTGRulesPDFParser()
    reparsed = False

    if parser._file_needs_update() or not parser.pdf_path.exists():
        logger.info("Rules PDF needs update. Downloading...")
        if parser.download_rules_pdf():
            logger.info("PDF downloaded. Parsing...")
            reparsed = parser.parse_pdf() is not None
        else:
            logger.error("Failed to download PDF. Using existing file if available.")
            if parser.pdf_path.exists():
                reparsed = parser.parse_pdf() is not None
    else:
        logger.info("Rules PDF is up to date.")
        if not parser.json_path.exists():
            logger.info("JSON not found. Parsing existing PDF...")
            reparsed = parser.parse_pdf() is not None

    if not parser.glossary_path.exists() and parser.pdf_path.exists():
        logger.info("Glossary not found. Building it from the existing PDF...")
        parser.parse_glossary_only()

    logger.info("Rules parser refresh complete.")
    return reparsed


def main() -> None:
    logging.basicConfig(level=getattr(logging, Config.LOG_LEVEL))
    refresh_if_needed()


if __name__ == "__main__":
    main()
