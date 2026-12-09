import os
import re
import html
import json
import hashlib
import urllib.parse
import requests
from bs4 import BeautifulSoup
from datetime import datetime
import logging
from scraper.config import PDF_DIR, HTTP_HEADERS, REQUEST_TIMEOUT, CATEGORY_KEYWORDS

logger = logging.getLogger("Extractor")

class DataExtractor:
    def __init__(self, pdf_dir=PDF_DIR):
        self.pdf_dir = pdf_dir
        os.makedirs(self.pdf_dir, exist_ok=True)
        self.known_acronyms = {
            'rbi': 'RBI', 'sebi': 'SEBI', 'rbisebi': 'RBI SEBI', 'gst': 'GST',
            'vat': 'VAT', 'mvat': 'MVAT', 'llp': 'LLP', 'fema': 'FEMA', 'tds': 'TDS',
            'tcs': 'TCS', 'indas': 'Ind AS', 'roc': 'ROC', 'nsc': 'NSC', 'hra': 'HRA',
            'nbfc': 'NBFC', 'nbfcs': 'NBFCs', 'cgst': 'CGST', 'sgst': 'SGST',
            'igst': 'IGST', 'utgst': 'UTGST', 'ifrs': 'IFRS', 'ifsc': 'IFSC',
            'micr': 'MICR', 'hsn': 'HSN', 'mrp': 'MRP', 'cst': 'CST',
            'cenvat': 'CENVAT', 'rera': 'RERA', 'mca': 'MCA', 'so': 'SO',
            'cbdt': 'CBDT', 'cbic': 'CBIC', 'ita': 'ITA', 'ibc': 'IBC', 'itr': 'ITR',
            'icai': 'ICAI', 'icwai': 'ICWAI', 'icsi': 'ICSI', 'pf': 'PF', 'epf': 'EPF',
            'esi': 'ESI', 'esic': 'ESIC', 'emi': 'EMI', 'ipo': 'IPO', 'nri': 'NRI',
            'pan': 'PAN', 'tan': 'TAN', 'din': 'DIN', 'cin': 'CIN', 'st': 'ST',
            'pan': 'PAN', 'tan': 'TAN', 'din': 'DIN', 'cin': 'CIN', 'sip': 'SIP', 'st': 'ST',
            'it': 'IT', 'f_e_m_a': 'FEMA'
        }
        self.roman_numerals = {
            'i', 'ii', 'iii', 'iv', 'v', 'vi', 'via', 'vib', 'vii', 'viii',
            'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv', 'xvi', 'xvii', 'xviii', 'xix', 'xx'
        }
        self.generic_titles = {
            "notification/circular search", "notification search", "circular search",
            "advance search", "advanced search", "search", "home", "homepage", "home page",
            "welcome", "dashboard", "default page", "default", "index", "main", "main page",
            "login", "log in", "sign in", "signin", "sign up", "signup", "register",
            "registration", "forgot password", "query", "knowledge bank", "knowledge hub",
            "knowledge bank entry", "summary", "about us", "about", "contact us", "contact",
            "our team", "team", "careers", "career", "services", "our services", "faq", "faqs",
            "help", "privacy policy", "terms and conditions", "terms & conditions",
            "terms of use", "terms of service", "sitemap", "site map", "page 1",
            "view details", "details", "detail", "read more", "more", "click here",
            "download", "downloads", "print", "back", "next", "previous", "untitled",
            "untitled document", "loading", "loading...", "error", "404", "not found",
            "page not found", "access denied", "menu", "navigation", "toggle navigation",
            "fully amortized", "important notes", "notes", "note", "disclaimer",
            "instructions", "notificationdetail", "notification detail", "notification details",
            "pdf", "word", "excel", "open the calendar popup", "open the calendar popup.",
            "section / rule number", "section / rule number content", "sr. no.", "s.no.",
            "particulars", "description", "action", "actions", "form library", "overview",
            "introduction", "related links", "related services", "related articles",
            "related posts", "popular posts", "recent posts", "featured services",
            "our vision", "apply here",
            # HTML / CSS structural and layout labels when appearing standalone
            "class", "classes", "container", "containers", "row", "rows", "col", "cols",
            "column", "columns", "wrapper", "wrap", "section", "sections", "header",
            "footer", "nav", "navbar", "sidebar", "topbar", "div", "span", "table",
            "thead", "tbody", "tfoot", "tr", "td", "th", "form", "input", "select",
            "button", "label", "fieldset", "legend", "iframe", "article", "aside",
            "widget", "panel", "card", "box", "block", "grid", "list", "item", "items",
            "title", "heading", "subheading", "subtitle", "caption", "body", "text",
            "data", "value", "values", "result", "results", "group", "division",
            "sub-class", "subclass", "content", "contents", "placeholder", "sample",
            "test", "null", "undefined", "none", "n/a", "na"
        }
        self._html_tag_names = {
            "html", "head", "body", "div", "span", "p", "a", "ul", "ol", "li",
            "table", "thead", "tbody", "tfoot", "tr", "th", "td", "h1", "h2",
            "h3", "h4", "h5", "h6", "form", "input", "select", "option",
            "textarea", "button", "label", "fieldset", "legend", "section",
            "article", "aside", "header", "footer", "nav", "main", "img",
            "svg", "iframe", "script", "style", "meta", "link"
        }
        self._css_selector_re = re.compile(
            r'^(?:\.[a-z_-][a-z0-9_-]*|#[a-z_-][a-z0-9_-]*|'
            r'(?:col|row|btn|nav|modal|card|container|wrapper|flex|grid|bg|text|border|d|w|h|p|m|px|py|mx|my)-[a-z0-9-]+|'
            r'(?:main|page|content|nav|header|footer|side|top|sub|inner|outer|card|form|table|btn|list)[-_](?:wrapper|wrap|container|box|area|panel|menu|bar|header|footer|body|row|col|item|title|heading|holder|fluid))$',
            re.I
        )
        self._stopword_tokens = {
            "a", "an", "the", "of", "and", "or", "for", "in", "on", "to", "with",
            "by", "from", "at", "as", "is", "are", "was", "were", "be", "under",
            "into", "this", "that", "these", "those", "all", "any", "new"
        }
        # Broad category/index labels that should yield to any specific document/section title
        self.broad_category_labels = {
            "bulletins", "bulletin", "calculators", "calculator", "forms", "form",
            "utilities", "utility", "links", "link", "laws", "law", "acts", "act",
            "rules", "rule", "notifications", "circulars"
        }
        self.known_firm_brands = {
            "suresh chandra & associates", "sca", "suresh chandra and associates",
            "sca's services", "the sca vision", "pankaj lunker & associates",
            "nexus advisors", "shah sol", "shahsol advisors", "shahsol advisors private limited",
            "sujata bharti", "step ladder", "step ladder business solutions",
            "sunil kapoor & associates", "virendra associates", "skymap alliance",
            "ppd & company", "srg finserv"
        }
        self._domain_re = re.compile(
            r'^(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.'
            r'(?:com|in|co\.in|org|net|edu|gov|gov\.in|nic\.in|info|biz|io|co|uk|us|au|ca|ai|org\.in|net\.in|ac\.in|firm\.in)'
            r'(?:/[^\s]*)?$',
            re.IGNORECASE
        )
        self._brand_fluff_words = {
            "welcome", "to", "official", "website", "site", "portal", "home",
            "page", "chartered", "accountants", "accountant", "associates",
            "advisors", "advisory", "consultants", "consulting", "solutions",
            "business", "services", "company", "co", "finserv", "alliance",
            "private", "limited", "pvt", "ltd", "llp", "and", "the", "of"
        }
        self._empty_data_patterns = [
            re.compile(r'\bno\s+records?\s+(?:found|available|exist|exists|to\s+display|to\s+show|matching)\b', re.I),
            re.compile(r'\bno\s+data\s+(?:found|available|exist|exists|to\s+display|to\s+show)\b', re.I),
            re.compile(r'\bno\s+(?:notifications?|circulars?|bulletins?|updates?|items?|entries)\s+(?:found|available|to\s+display|to\s+show)\b', re.I),
            re.compile(r'\bno\s+results?\s+(?:found|available|to\s+display|to\s+show)\b', re.I),
            re.compile(r'\b(?:0|zero)\s+results?(?:\s+found)?\b', re.I),
            re.compile(r'\b(?:0|zero)\s+records?(?:\s+found)?\b', re.I),
            re.compile(r'\btotal\s+(?:search|records?|results?)\s*(?:found)?\s*[:\-]\s*0\b', re.I),
            re.compile(r'\bno\s+(?:information|content)\s+(?:found|available)\b', re.I),
            re.compile(r'\b(?:content|data|information|records?)\s+(?:is\s+)?not\s+available\b', re.I),
            re.compile(r'\b(?:nothing|none)\s+(?:found|to\s+display|to\s+show)\b', re.I),
            re.compile(r'\bno\s+matching\s+(?:records?|results?|data)\b', re.I),
            re.compile(r'\bthere\s+(?:are|were)\s+no\s+(?:records?|results?|notifications?|circulars?|items?|entries|data)\b', re.I),
        ]
        self._placeholder_patterns = [
            re.compile(r'\b(?:content|page|section|data|details|information)?\s*coming\s+soon\b', re.I),
            re.compile(r'\b(?:site|website|page|section)?\s*under\s+construction\b', re.I),
            re.compile(r'\b(?:site|website|page|section|temporarily)?\s*under\s+maintenance\b', re.I),
            re.compile(r'\bdown\s+for\s+maintenance\b', re.I),
            re.compile(r'\bwill\s+be\s+(?:updated|uploaded|available)\s+soon\b', re.I),
            re.compile(r'\b(?:page|section)\s+(?:is\s+)?being\s+updated\b', re.I),
        ]
        self._soft_error_patterns = [
            re.compile(r"server\s+error\s+in\s+['\"/\w\s.-]*\s+application", re.I),
            re.compile(r'\bobject\s+reference\s+not\s+set(?:\s+to\s+an\s+instance\s+of\s+an\s+object)?\b', re.I),
            re.compile(r'\b(?:error\s*404|404\s*[-–:]?\s*(?:not\s+found|page\s+not\s+found)|page\s+not\s+found)\b', re.I),
            re.compile(r'\bthe\s+resource\s+(?:you\s+are\s+looking\s+for\s+)?cannot\s+be\s+found\b', re.I),
            re.compile(r'\ban\s+error\s+occurred\s+while\s+processing\s+your\s+request\b', re.I),
            re.compile(r'\b(?:runtime\s+error|internal\s+server\s+error|unhandled\s+exception|http\s+error\s+404)\b', re.I),
        ]
        self._validation_boilerplate_re = re.compile(
            r'\b(?:'
            r'notification\s*/\s*circular\s*search|notification\s+search|circular\s+search|'
            r'advance[d]?\s+search|open\s+the\s+calendar\s+popup|from\s+date|to\s+date|'
            r'date\s+from|date\s+to|search\s+for|total\s+search\s+found(?:\s*:\s*\d+)?|'
            r'you\s+are\s+viewing\s+page\s+\d+\s+of\s+\d+|page\s+\d+\s+of\s+\d+|'
            r'items?\s+\d+\s+to\s+\d+\s+of\s+\d+|first\s+prev(?:ious)?\s+next\s+last|'
            r'section\s*/\s*rule\s*number|circular\s*/\s*notification\s*(?:number|date)|page\s+name|'
            r'please\s+select|sr\.?\s*no\.?|s\.?\s*no\.?|sl\.?\s*no\.?|particulars|'
            r'action[s]?|search|reset|submit|clear|back|home|print|loading\.{0,3}|'
            r'copyright(?:\s+all\s+rights\s+reserved)?|all\s+rights\s+reserved'
            r')\b',
            re.I
        )
        self._table_header_tokens = {
            "sr. no.", "sr.no.", "sr no", "s.no.", "s. no.", "s no", "sl. no.", "sl no",
            "serial no", "serial no.", "particulars", "description", "details", "detail",
            "action", "actions", "view", "download", "downloads", "pdf", "word", "excel",
            "title", "subject", "heading", "date", "published date", "effective date",
            "notification no", "notification no.", "circular no", "circular no.",
            "page name", "circular/notification number", "circular/notification date",
            "section / rule number", "section / rule number content", "section", "rule number",
            "content", "link", "links", "from date", "to date", "date from", "date to",
            "keyword", "keywords", "category", "sub category", "search", "reset", "select",
            "please select", "status", "remarks"
        }

    def _clean_whitespace(self, text):
        if not text:
            return ""
        cleaned = html.unescape(str(text))
        if "&" in cleaned:
            cleaned = html.unescape(cleaned)
        cleaned = cleaned.replace("\xa0", " ")
        cleaned = re.sub(r'[\r\n\t]+', ' ', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned

    def normalize_title_text(self, text):
        """Normalizes whitespace, HTML entities, decorative punctuation, raw slugs, and ALL-CAPS strings."""
        t = self._clean_whitespace(text)
        if not t:
            return ""

        # Strip leading/trailing decorative symbols without damaging internal parentheses/dots
        t = re.sub(r'^[\s\-_:|•·»›«‹*/]+|[\s\-_:|•·»›«‹*/]+$', '', t).strip()
        if not t:
            return ""

        # Convert raw filename/slug candidates (e.g. "Income_Tax_Forms", "TDSCalculator2026", "Quick_Links-MVAT")
        has_underscore_slug = ('_' in t and ' ' not in t) or (t.count('_') >= 2 and len(t.split()) <= 2)
        is_single_camelcase = (' ' not in t and bool(re.search(r'[a-z][A-Z]', t)) and 'ind as' not in t.lower())
        is_cal_prefix = t.lower().startswith(('cal_', 'cal '))

        if has_underscore_slug or is_single_camelcase or is_cal_prefix:
            slug_converted = self.clean_slug_to_title(t)
            if slug_converted:
                t = slug_converted

        # Normalize ALL-CAPS titles (>5 alpha chars) into readable Title Case preserving acronyms & Roman numerals
        # Normalize ALL-CAPS words (>3 chars with vowels, not known acronyms/Roman numerals) even inside mixed-case titles (e.g. 'Lumpsum CALCULATOR' -> 'Lumpsum Calculator')
        words = t.split()
        norm_words = []
        alpha_only = re.sub(r'[^a-zA-Z]', '', t)
        all_caps_title = bool(alpha_only and alpha_only.isupper() and len(alpha_only) > 5)
        for idx, w in enumerate(words):
            core = w.strip(".,:;()[]{}\"'")
            if not core:
                norm_words.append(w)
                continue
            prefix = w[:len(w) - len(w.lstrip(".,:;()[]{}\"'"))]
            suffix = w[len(w.rstrip(".,:;()[]{}\"'")):]
            c_lower = core.lower()
            if c_lower in self.known_acronyms:
                new_core = self.known_acronyms[c_lower]
            elif c_lower in self.roman_numerals:
                new_core = core.upper()
            elif all_caps_title:
                if idx > 0 and c_lower in {'of', 'and', 'the', 'for', 'in', 'on', 'to', 'with', 'under', 'by', 'u/s'}:
                    new_core = c_lower
                else:
                    new_core = core.capitalize()
            elif len(words) <= 4 and core.isalpha() and core.isupper() and len(core) > 5 and re.search(r'[AEIOU]', core):
                new_core = core.capitalize()
            else:
                new_core = core
            norm_words.append(f"{prefix}{new_core}{suffix}")
        t = " ".join(norm_words)
        t = re.sub(r'\s+:\s+', ': ', t)

        return re.sub(r'\s+', ' ', t).strip()

    def _extract_site_brand_info(self, soup, default_url=""):
        """Dynamically infers domain and brand tokens from the target URL and page chrome."""
        hosts = set()
        brand_phrases = set()
        brand_slugs = set()

        if default_url:
            parsed = urllib.parse.urlparse(default_url)
            host = (parsed.netloc or "").lower().split(":")[0]
            if host:
                hosts.add(host)
                bare = host[4:] if host.startswith("www.") else host
                hosts.add(bare)
                brand_slugs.add(re.sub(r'[^a-z0-9]', '', bare))
                stem = bare.split(".")[0]
                if len(stem) >= 3:
                    brand_slugs.add(re.sub(r'[^a-z0-9]', '', stem))

        if soup:
            for attr_key, attr_val in [("property", "og:site_name"), ("name", "application-name")]:
                meta = soup.find("meta", attrs={attr_key: attr_val})
                if meta and meta.get("content"):
                    val = self._clean_whitespace(meta.get("content"))
                    if 2 <= len(val) <= 80:
                        brand_phrases.add(val.lower())
                        brand_slugs.add(re.sub(r'[^a-z0-9]', '', val.lower()))

            for el in soup.select(".navbar-brand, .site-title, .brand-name, header .logo"):
                txt = self._clean_whitespace(el.get_text(" ", strip=True))
                if 2 <= len(txt) <= 80 and not self._domain_re.match(txt):
                    brand_phrases.add(txt.lower())
                    brand_slugs.add(re.sub(r'[^a-z0-9]', '', txt.lower()))
                img = el.find("img", alt=True)
                if img and img.get("alt"):
                    alt = self._clean_whitespace(img.get("alt"))
                    if 2 <= len(alt) <= 80:
                        brand_phrases.add(alt.lower())
                        brand_slugs.add(re.sub(r'[^a-z0-9]', '', alt.lower()))

        return {
            "hosts": hosts,
            "brand_phrases": brand_phrases,
            "brand_slugs": {s for s in brand_slugs if len(s) >= 3}
        }

    def _is_domain_or_url(self, text, brand_info=None):
        t = self._clean_whitespace(text).strip("/")
        if not t or " " in t:
            return False
        t_lower = t.lower()
        if brand_info and (t_lower in brand_info["hosts"] or t_lower.lstrip("www.") in brand_info["hosts"]):
            return True
        if t_lower.startswith(("http://", "https://", "www.")):
            return True
        if self._domain_re.match(t_lower):
            return True
        return False

    def _is_pure_branding(self, text, default_url="", brand_info=None):
        """
        Distinguishes pure website branding (e.g. 'pankajlunkerassociates.com', 'Suresh Chandra & Associates',
        'Welcome to XYZ Advisors') from meaningful content titles that mention an organization name.
        """
        t = self._clean_whitespace(text)
        if not t:
            return True
        t_lower = t.lower().rstrip(":.,;!")
        t_slug = re.sub(r'[^a-z0-9]', '', t_lower)

        if self._is_domain_or_url(t, brand_info):
            return True

        if t_lower in self.known_firm_brands:
            return True

        # Strip common welcome/official framing around a brand name
        framed = re.sub(r'^(?:welcome\s+to|about|official\s+(?:website|portal)\s+of)\s+', '', t_lower).strip()
        framed = re.sub(r'\s+(?:official\s+(?:website|portal)|home\s*page|home|portal)$', '', framed).strip()
        framed_slug = re.sub(r'[^a-z0-9]', '', framed)

        if framed in self.known_firm_brands:
            return True

        if brand_info:
            if t_lower in brand_info["brand_phrases"] or framed in brand_info["brand_phrases"]:
                return True
            if t_slug in brand_info["brand_slugs"] or framed_slug in brand_info["brand_slugs"]:
                return True

            # Check if candidate only consists of brand words + generic firm/welcome fluff
            words = [w for w in re.findall(r'[a-z0-9]+', framed) if w]
            if words:
                non_fluff = [w for w in words if w not in self._brand_fluff_words]
                joined_non_fluff = "".join(non_fluff)
                if not non_fluff:
                    return True
                for b_slug in brand_info["brand_slugs"]:
                    if joined_non_fluff == b_slug or (len(b_slug) >= 5 and "".join(words) == b_slug):
                        return True
                # If a brand phrase is embedded, check whether >= 2 meaningful content words remain
                for b_phrase in brand_info["brand_phrases"]:
                    if b_phrase and b_phrase in framed:
                        rem = framed.replace(b_phrase, "").strip()
                        rem_words = [w for w in re.findall(r'[a-z0-9]+', rem) if w not in self._brand_fluff_words]
                        if len(rem_words) < 2:
                            return True

        # Check known firm names only when there is no substantial non-brand content
        for firm in ["suresh chandra", "pankaj lunker", "nexus advisors", "shahsol", "stepladder", "sunil kapoor", "virendra associates", "skymap alliance", "ppd & company", "srg finserv"]:
            if firm in t_lower:
                rem = re.sub(r'\b(?:' + re.escape(firm) + r'|&|and|associates|advisors|private|limited|pvt|ltd|llp|welcome|to|official|website|portal|home|services|vision)\b', ' ', t_lower)
                rem_words = re.findall(r'[a-z0-9]{2,}', rem)
                if len(rem_words) < 2:
                    return True

        return False

    def get_title_rejection_reason(self, text, default_url="", brand_info=None):
        """
        Context-aware validation returning '' if title is valid, or a descriptive
        rejection reason if the candidate is an HTML/CSS token, generic label,
        branding-only string, widget artifact, or incomplete fragment.
        """
        if not text:
            return "empty"
        t = self._clean_whitespace(text)
        t = re.sub(r'^[\s\-_:|•·»›«‹*/]+|[\s\-_:|•·»›«‹*/]+$', '', t).strip()
        if len(t) < 2 or len(t) > 180:
            return "invalid_length"

        t_lower = t.lower().rstrip(":.,;!")
        # Reject pure numbers or symbol-only placeholders like "--%" or "---"
        if not re.search(r'[a-zA-Z]{2,}', t):
            return "no_alpha_chars"

        # Reject HTML attribute snippets like class="container" or <div ...>
        if re.search(r'\b(?:class|id|style|href|src)\s*=\s*["\']', t_lower) or re.search(r'<\s*/?\s*[a-z][a-z0-9]*\b', t_lower):
            return "html_markup_or_attribute"

        # Reject empty-state, placeholder, and soft-error messages masquerading as titles
        if len(t) <= 120 and (
            any(p.search(t) for p in (self._empty_data_patterns + self._placeholder_patterns + self._soft_error_patterns))
            or re.search(r'\bno\s+(?:records?|data|results?|notifications?|circulars?|items?|entries)\s+to\s+(?:display|show)\b', t_lower)
        ):
            return "empty_placeholder_or_error_message"

        # Reject explicit CSS selectors / framework utility classes (e.g. .main-wrapper, #content-box, col-md-12)
        if self._css_selector_re.match(t.strip()):
            return "css_selector_or_utility_class"
        # Reject multi-token CSS class strings where every token is a CSS class/kebab/BEM identifier
        raw_tokens = t.strip().split()
        if 1 <= len(raw_tokens) <= 4 and all(
            (tok.startswith((".", "#")) or ("-" in tok and not re.search(r'\d{4}', tok)) or "__" in tok)
            and re.fullmatch(r'[.#]?[a-z][a-z0-9_-]*', tok)
            and any(k in tok.lower() for k in ("col-", "row-", "btn-", "nav-", "container", "wrapper", "wrap", "header", "footer", "sidebar", "card-", "modal-", "flex-", "grid-"))
            for tok in raw_tokens
        ):
            return "css_selector_or_utility_class"

        if t_lower in self._html_tag_names or t_lower in self.generic_titles or t.lower() in self.generic_titles:
            return "generic_or_layout_keyword"

        # Reject layout/structural token + number alone (e.g. "Row 1", "Column 2", "Container 3")
        if re.fullmatch(r'(?:class|container|row|col|column|wrapper|div|span|table|card|panel|box|block|item)\s*\d*', t_lower):
            return "generic_or_layout_keyword"

        if "notification/circular search" in t_lower or "notificationdetail" in t_lower:
            return "generic_search_or_detail_label"
        if re.match(r'^welcome\s+to\b', t_lower) and len(t.split()) <= 8:
            return "generic_welcome_banner"

        t_slug = re.sub(r'[^a-z0-9]', '', t_lower)
        if t_slug in {'notificationdetail', 'notificationdetails', 'notificationsearch', 'circularsearch', 'advancesearch', 'advancedsearch', 'opensthecalendarpopup', 'openthecalendarpopup'}:
            return "generic_search_or_detail_label"

        # Reject incomplete single-stopword or dangling conjunction fragments
        alpha_words = re.findall(r'[a-zA-Z]+', t_lower)
        if len(alpha_words) == 1 and alpha_words[0] in self._stopword_tokens:
            return "incomplete_fragment"
        if len(alpha_words) >= 2 and re.search(r'\b(?:of|and|the|for|in|on|to|with|under|by)\s*$', t_lower) and len(t) < 20:
            return "incomplete_fragment"

        if self._is_pure_branding(t, default_url=default_url, brand_info=brand_info):
            return "pure_branding_or_domain"

        # Calendar date picker artifacts like <<<November 2026>>>, &lt;&lt;&lt;November 2026&gt;&gt;&gt;
        if re.search(r'(<|&lt;)+.*?(>|&gt;)+', str(text), re.I):
            return "calendar_widget"
        if re.match(r'^(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4}$', t_lower):
            return "calendar_widget"
        if re.search(r'\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4}\b', t_lower) and len(t.split()) <= 3:
            return "calendar_widget"

        # Calculator outputs / form label dumps
        if re.search(r':\s*(?:rs\.?\s*)?\d+', t_lower):
            return "calculator_output_widget"
        if (
            t.count(":") >= 3
            or (t.count(":") == 2 and " - " not in t and not re.search(r'\b(?:section|division|chapter|part|article|rule|notification|circular)\b', t_lower))
            or re.search(r'\b(?:please select|investment amount|maturity amount)\s*:', t_lower)
        ):
            return "calculator_output_widget"

        return ""

    def is_generic_or_widget(self, text, default_url="", brand_info=None):
        """Checks if a string is a generic heading, HTML/CSS layout token, website branding/domain, navigation artifact, or widget."""
        return bool(self.get_title_rejection_reason(text, default_url=default_url, brand_info=brand_info))

    def _split_compound_title(self, raw_title, default_url="", brand_info=None):
        """
        Splits compound titles like 'Page Title | Brand' or 'Brand - Page Title'.
        Returns (valid_parts, dropped_any) where dropped_any is True if any segment
        was rejected as branding/domain/generic noise.
        """
        cleaned = self._clean_whitespace(raw_title)
        if not cleaned:
            return [], False

        parts = [p.strip() for p in re.split(r'\s*(?:\||–|—|::|»|•)\s*|\s+-\s+', cleaned) if p and p.strip()]
        valid_parts = []
        dropped_any = False
        for part in parts:
            norm = self.normalize_title_text(part)
            if norm and not self.is_generic_or_widget(norm, default_url=default_url, brand_info=brand_info):
                valid_parts.append(norm)
            else:
                dropped_any = True
        return valid_parts, dropped_any

    def _clean_soup_for_content(self, soup):
        """Clones soup and strips site-wide navigation, footers, sidebars, and calendar widgets while preserving article headers."""
        soup_clean = BeautifulSoup(str(soup), "html.parser")
        for tag in soup_clean.find_all(["script", "style", "noscript", "iframe", "svg"]):
            tag.decompose()

        for tag in soup_clean.find_all(["nav", "footer", "aside"]):
            tag.decompose()

        # Only decompose site-chrome <header> tags, NOT <header> inside <article> or <main>
        for hdr in soup_clean.find_all("header"):
            if not hdr.find_parent(["article", "main"]):
                has_article_title = hdr.find(class_=re.compile(r'entry-title|post-title|page-title|article-title', re.I))
                if not has_article_title:
                    hdr.decompose()

        noise_classes = (
            "navbar", "nav-", "footer", "topbar", "sidebar", "menu-container",
            "radpicker", "radcalendar", "calendar", "rctable", "rcmaintable",
            "rctitle", "rctitlebar", "datepicker", "rgpager",
            "breadcrumb", "cookie", "modal"
        )
        for tag in list(soup_clean.find_all(True)):
            if not getattr(tag, "attrs", None):
                continue
            cls_str = " ".join(tag.get("class", [])) if isinstance(tag.get("class"), list) else str(tag.get("class", ""))
            id_str = str(tag.get("id", ""))
            role_str = str(tag.get("role", "")).lower()
            style_str = str(tag.get("style", "")).lower().replace(" ", "")
            aria_hidden = str(tag.get("aria-hidden", "")).lower()

            # Protect primary root content containers, but still strip child calendar/datepicker widgets
            is_widget_id = any(k in id_str.lower() for k in ("calendar", "datepicker", "radpicker", "datefrom", "dateto", "headercontrol", "menucontrol", "footerrcontrol"))
            is_widget_cls = any(k in cls_str.lower() for k in ("radpicker", "radcalendar", "calendar", "rctable", "rcmaintable", "rctitle", "rctitlebar", "datepicker", "rgpager"))
            is_primary_container = bool(re.fullmatch(r'(?:HomepagecontentControl|content_?control\w*|main_?content\w*|ContentPlaceHolder\w*)', id_str, re.I))
            if is_primary_container and not is_widget_id and not is_widget_cls:
                continue

            if role_str in ("navigation", "banner", "contentinfo"):
                tag.decompose()
                continue
            if aria_hidden == "true" or "display:none" in style_str or "visibility:hidden" in style_str:
                tag.decompose()
                continue
            if any(k in cls_str.lower() for k in noise_classes):
                tag.decompose()
                continue
            if is_widget_id:
                tag.decompose()
                continue

        # Identify primary content container dynamically (supports nested & multi-placeholder layouts)
        content_root = None
        container_selectors = [
            {"id": re.compile(r'^HomepagecontentControl$', re.I)},
            {"id": re.compile(r'content_?control|main_?content|ContentPlaceHolder', re.I)},
            {"name": "main"},
            {"attrs": {"role": "main"}},
            {"name": "article"},
            {"class_": re.compile(r'\b(?:main[-_]?content|entry[-_]?content|post[-_]?content|post[-_]?body|article[-_]?body|document[-_]?content|page[-_]?content|blog[-_]?content|news[-_]?content|bulletin[-_]?content|single[-_]?content|td-post-content|elementor-widget-theme-post-content|content-area)\b', re.I)},
            {"id": re.compile(r'^(?:content|main|primary)$', re.I)},
        ]
        fallback_cand = None
        for sel in container_selectors:
            if "name" in sel:
                matches = soup_clean.find_all(sel["name"])
            elif "attrs" in sel:
                matches = soup_clean.find_all(attrs=sel["attrs"])
            else:
                matches = soup_clean.find_all(**sel)
            if not matches:
                continue
            # Prefer candidate with richest text / tables / lists
            best = max(
                matches,
                key=lambda el: len(el.get_text(strip=True)) + (len(el.find_all("table")) * 200) + (len(el.find_all("li")) * 40)
            )
            txt_len = len(best.get_text(strip=True))
            has_rich_structure = bool(best.find(["table", "ul", "ol", "p"]))
            if txt_len >= 60 or (txt_len >= 15 and has_rich_structure):
                content_root = best
                break
            if txt_len >= 5 and fallback_cand is None:
                fallback_cand = best

        if not content_root:
            content_root = fallback_cand or soup_clean.body or soup_clean

        return soup_clean, content_root

    def _extract_document_or_law_heading(self, content_root, default_url="", brand_info=None):
        """
        Extracts document, notification, or law section headings from structured page content
        (e.g., ASP.NET law section tables, notification subject lines, rdCenter headers, captions).
        """
        if not content_root:
            return []

        results = []

        # 1. Prominent table title cell (e.g. <td class="rdCenter">Income Tax Act 2025</td>)
        for td in content_root.find_all(["td", "caption", "div", "span"], class_=re.compile(r'\b(?:rdCenter|main-heading|doc-title|notification-title|circular-title|page-heading|content-heading)\b', re.I)):
            if td.find(["table", "form", "input", "select", "textarea", "button"]):
                continue
            txt = self.normalize_title_text(td.get_text(" ", strip=True))
            if txt and "section / rule number" not in txt.lower() and not self.is_generic_or_widget(txt, default_url, brand_info):
                results.append((txt, 82))

        # 2. Law / Section / Rule detail table rows (e.g. /laws/221/Income_Tax_Act.aspx)
        # Skip outer layout rows with nested tables and index pages listing multiple chapters
        data_rows = []
        seen_rows = set()
        for tr in content_root.find_all("tr"):
            if tr.find("table"):
                continue
            row_text = self._clean_whitespace(tr.get_text(" ", strip=True))
            if not row_text or row_text in seen_rows:
                continue
            low = row_text.lower()
            if any(skip in low for skip in ("section / rule number", "sr. no.", "s.no.", "particulars", "open the calendar")):
                continue
            if tr.find(class_=re.compile(r'subHeaderNew', re.I)):
                continue
            if len(row_text) >= 4:
                seen_rows.add(row_text)
                data_rows.append(row_text)

        is_law_url = "/laws/" in (default_url or "").lower()
        chapter_rows = [r for r in data_rows if re.match(r'^chapter\b', r, re.I)]
        if is_law_url and len(data_rows) >= 2 and not chapter_rows:
            # First row is often the Act/Rule header (e.g. 'Income_Tax_Act'), subsequent row(s) are the section
            parent_label = self.normalize_title_text(data_rows[0])
            section_rows = [r for r in data_rows[1:] if len(r) >= 4]
            if len(section_rows) == 1:
                sec_text = self._clean_whitespace(section_rows[0])
                if len(sec_text) > 95:
                    sec_text = sec_text[:95].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
                parent_singular = re.sub(r'\brules\b', 'rule', re.sub(r'\bacts\b', 'act', parent_label.lower())) if parent_label else ""
                sec_singular = re.sub(r'\brules\b', 'rule', re.sub(r'\bacts\b', 'act', sec_text.lower()))
                parent_alnum = re.sub(r'[^a-z0-9\s]', ' ', parent_singular)
                sec_alnum = re.sub(r'[^a-z0-9\s]', ' ', sec_singular)
                parent_alnum = re.sub(r'\s+', ' ', parent_alnum).strip()
                sec_alnum = re.sub(r'\s+', ' ', sec_alnum).strip()
                if parent_label and not self.is_generic_or_widget(parent_label, default_url, brand_info) and parent_alnum not in sec_alnum:
                    combined = f"{parent_label} - {sec_text}"
                else:
                    combined = sec_text if (len(sec_text) >= len(parent_label) and parent_alnum and parent_alnum in sec_alnum) else (parent_label or sec_text)
                if not self.is_generic_or_widget(combined, default_url, brand_info):
                    results.append((combined, 84))

        # 3. Prominent table section/banner header rows (e.g. colspan="2+" or bold section/division banner at top of data table)
        for tbl in content_root.find_all("table", limit=6):
            if tbl.find("table"):
                continue
            banner_parts = []
            for tr in tbl.find_all("tr", limit=4):
                cells = tr.find_all(["td", "th"])
                if len(cells) == 1:
                    cell = cells[0]
                    try:
                        colspan_val = int(cell.get("colspan") or 1)
                    except (TypeError, ValueError):
                        colspan_val = 1
                    has_bold = bool(cell.find(["b", "strong", "h1", "h2", "h3", "h4"]) or cell.name == "th")
                    raw_banner = self._clean_whitespace(cell.get_text(" ", strip=True))
                    norm_banner = self.normalize_title_text(raw_banner)
                    if (colspan_val >= 2 or has_bold) and norm_banner and 4 <= len(norm_banner) <= 150:
                        if not self.is_generic_or_widget(norm_banner, default_url, brand_info):
                            banner_parts.append(norm_banner)
            if banner_parts:
                if len(banner_parts) >= 2 and len(banner_parts[0]) + len(banner_parts[1]) <= 130:
                    results.append((f"{banner_parts[0]} - {banner_parts[1]}", 82))
                results.append((banner_parts[0], 80))
                if len(banner_parts) >= 2:
                    results.append((banner_parts[1], 79))
                break

        # 4. Notification / Circular subject lines in first ~1200 chars of content
        content_lines = [self._clean_whitespace(line) for line in content_root.get_text("\n", strip=True).splitlines() if line.strip()]
        for line in content_lines[:15]:
            subj_match = re.match(r'^(?:subject|sub|title)\s*[:\-]\s*(.+)$', line, re.I)
            if subj_match:
                cand = self.normalize_title_text(subj_match.group(1))
                if cand and not self.is_generic_or_widget(cand, default_url, brand_info):
                    results.append((cand, 80))
            elif re.match(r'^(?:notification|circular|press release|order)\s+(?:no\.?|number)\s*[:\-]?\s*[A-Z0-9/\-]{2,}', line, re.I) and len(line) <= 150:
                cand = self.normalize_title_text(line)
                if cand and not self.is_generic_or_widget(cand, default_url, brand_info):
                    results.append((cand, 76))

        # 5. Prominent top <b> / <strong> inside content_root (skipping generic labels like 'Note:')
        for b_tag in content_root.find_all(["b", "strong"], limit=8):
            if b_tag.find_parent(["nav", "header", "footer", "aside"]):
                continue
            cand = self.normalize_title_text(b_tag.get_text(" ", strip=True))
            if cand and 6 <= len(cand) <= 140 and not self.is_generic_or_widget(cand, default_url, brand_info):
                results.append((cand, 76))
                break

        return results

    def _extract_content_fallback(self, content_root, default_url="", brand_info=None):
        """Derives a clean fallback title from actual page text when no heading or metadata yields a valid title."""
        if not content_root:
            return ""
        for elem in content_root.find_all(["p", "li", "td", "div", "span"], limit=40):
            # Prefer leaf or near-leaf blocks to avoid concatenating whole page bodies
            if elem.find(["table", "form", "ul", "ol"]):
                continue
            txt = self._clean_whitespace(elem.get_text(" ", strip=True))
            if len(txt) < 12:
                continue
            if re.search(r'(?:copyright|all rights reserved|powered by|cookie|javascript)', txt, re.I):
                continue
            if len(txt) > 100:
                txt = txt[:100].rsplit(" ", 1)[0].rstrip(" ,;:-")
            txt = self.normalize_title_text(txt)
            if txt and txt.endswith(".") and not re.search(r'\b(?:ltd|co|no|etc|inc|pvt|llp|rs|u/s)\.$', txt, re.I):
                txt = txt.rstrip(". ").strip()
            if txt and not self.is_generic_or_widget(txt, default_url, brand_info):
                return txt
        return ""

    def extract_title_with_diagnostics(self, soup, default_url="", menu_title=""):
        """
        Dynamic, website-independent multi-source title resolution system with
        context-aware invalid-title rejection, content-relevance ranking, controlled
        fallbacks, and structured diagnostic metadata.
        """
        brand_info = self._extract_site_brand_info(soup, default_url)
        raw_candidates = []  # list of (base_score, order_idx, source_name, in_content_root, title_str)
        rejected = []        # list of (raw_text, source_name, reason)
        order_counter = 0

        def add_candidate(raw_text, base_score, source_name="unknown", allow_compound=True, in_content=True):
            nonlocal order_counter
            if not raw_text:
                return
            full_norm = self.normalize_title_text(raw_text)
            if allow_compound:
                split_parts, dropped_any = self._split_compound_title(raw_text, default_url, brand_info)
                if dropped_any and split_parts:
                    texts = split_parts
                elif full_norm and not self.is_generic_or_widget(full_norm, default_url, brand_info):
                    texts = [full_norm] + [p for p in split_parts if p != full_norm]
                else:
                    texts = split_parts
            else:
                texts = [full_norm] if full_norm else []

            if not texts and full_norm:
                rej_reason = self.get_title_rejection_reason(full_norm, default_url, brand_info) or "rejected_compound"
                rejected.append((full_norm[:80], source_name, rej_reason))
                return

            for idx, cand in enumerate(texts):
                if not cand:
                    continue
                rej_reason = self.get_title_rejection_reason(cand, default_url, brand_info)
                if rej_reason:
                    rejected.append((cand[:80], source_name, rej_reason))
                    continue
                score = base_score - (idx * 2)
                if cand.lower() in self.broad_category_labels:
                    score -= 35
                order_counter += 1
                raw_candidates.append((score, -order_counter, source_name, in_content, cand))

        def _is_heading_block(elem):
            if elem.find_parent(["nav", "footer", "aside"]):
                return False
            if elem.find(["table", "ul", "ol", "form", "input", "select", "textarea", "button"]):
                return False
            raw = self._clean_whitespace(elem.get_text(" ", strip=True))
            return bool(raw) and len(raw) <= 250

        content_keywords = set()
        if soup:
            soup_clean, content_root = self._clean_soup_for_content(soup)
            measure_root, _ = self._strip_interactive_controls(content_root)
            body_no_headings = BeautifulSoup(str(measure_root), "html.parser")
            for htag in body_no_headings.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
                htag.decompose()
            body_text_clean = self._clean_whitespace(body_no_headings.get_text(" ", strip=True)).lower()
            content_keywords = {
                w for w in re.findall(r'[a-z0-9]{3,}', body_text_clean)
                if w not in self._stopword_tokens
            }
            if len(content_keywords) < 5:
                full_body_text = self._clean_whitespace(measure_root.get_text(" ", strip=True)).lower()
                content_keywords = {
                    w for w in re.findall(r'[a-z0-9]{3,}', full_body_text)
                    if w not in self._stopword_tokens
                }

            # 1. Main page H1 (content_root first, then soup_clean)
            for h1 in content_root.find_all("h1"):
                if _is_heading_block(h1):
                    add_candidate(h1.get_text(" ", strip=True), 100, "h1_content", in_content=True)
            if not any(c[0] >= 90 for c in raw_candidates):
                for h1 in soup_clean.find_all("h1"):
                    if _is_heading_block(h1):
                        add_candidate(h1.get_text(" ", strip=True), 95, "h1_page", in_content=False)

            # 2. Semantic content heading classes
            for elem in content_root.find_all(class_=re.compile(r'page[-_]?title|entry[-_]?title|post[-_]?title|article[-_]?title|doc[-_]?title|content[-_]?heading|main[-_]?heading', re.I)):
                if _is_heading_block(elem):
                    add_candidate(elem.get_text(" ", strip=True), 92, "semantic_heading", in_content=True)

            # 3. Other meaningful page headings (H2, H3, H4)
            for tag_name, weight in [("h2", 84), ("h3", 76), ("h4", 68)]:
                for elem in content_root.find_all(tag_name):
                    if _is_heading_block(elem):
                        add_candidate(elem.get_text(" ", strip=True), weight, f"{tag_name}_content", in_content=True)
                for elem in soup_clean.find_all(tag_name):
                    if _is_heading_block(elem):
                        add_candidate(elem.get_text(" ", strip=True), weight - 4, f"{tag_name}_page", in_content=False)

            # 4. Document / notification / law / table-banner headings inside main content
            for doc_title, doc_score in self._extract_document_or_law_heading(content_root, default_url, brand_info):
                add_candidate(doc_title, doc_score, "doc_or_table_heading", allow_compound=False, in_content=True)

            # 5. Breadcrumbs
            breadcrumb = soup.find(class_=re.compile(r'breadcrumb', re.I)) or soup.find("nav", attrs={"aria-label": re.compile(r'breadcrumb', re.I)})
            if breadcrumb:
                bc_items = [li.get_text(" ", strip=True) for li in breadcrumb.find_all(['li', 'a', 'span'])]
                meaningful_bc = []
                for item_bc in bc_items:
                    norm_bc = self.normalize_title_text(item_bc)
                    rej_bc = self.get_title_rejection_reason(norm_bc, default_url, brand_info)
                    if not rej_bc:
                        meaningful_bc.append(norm_bc)
                    elif norm_bc:
                        rejected.append((norm_bc[:80], "breadcrumb", rej_bc))
                if meaningful_bc:
                    add_candidate(meaningful_bc[-1], 74, "breadcrumb", allow_compound=False, in_content=False)

            # 6. Navigation menu title (if supplied from Knowledge Bank menu discovery)
            if menu_title:
                add_candidate(menu_title, 80, "menu_title", allow_compound=False, in_content=False)

            # 7. HTML <title> tag (always split branding/domain segments)
            if soup.title and soup.title.get_text(strip=True):
                raw_html_title = soup.title.get_text(" ", strip=True)
                title_parts, dropped_any_t = self._split_compound_title(raw_html_title, default_url, brand_info)
                if dropped_any_t:
                    for raw_seg in re.split(r'\s*(?:\||–|—|::|»|•)\s*|\s+-\s+', self._clean_whitespace(raw_html_title)):
                        norm_seg = self.normalize_title_text(raw_seg)
                        if norm_seg:
                            rej_seg = self.get_title_rejection_reason(norm_seg, default_url, brand_info)
                            if rej_seg:
                                rejected.append((norm_seg[:80], "html_title", rej_seg))
                if not title_parts and not dropped_any_t:
                    rej_t = self.get_title_rejection_reason(raw_html_title, default_url, brand_info) or "rejected_html_title"
                    rejected.append((self._clean_whitespace(raw_html_title)[:80], "html_title", rej_t))
                for idx, part in enumerate(title_parts):
                    add_candidate(part, 72 - (idx * 2), "html_title", allow_compound=False, in_content=False)

            # 8. Open Graph, Twitter, and Meta titles
            meta_specs = [
                ("property", "og:title", 70),
                ("name", "og:title", 70),
                ("name", "twitter:title", 69),
                ("property", "twitter:title", 69),
                ("name", "title", 68),
                ("name", "dc.title", 68),
                ("name", "citation_title", 68),
                ("itemprop", "name", 66),
            ]
            for attr_key, attr_val, weight in meta_specs:
                m = soup.find("meta", attrs={attr_key: re.compile(f"^{re.escape(attr_val)}$", re.I)})
                if m and m.get("content"):
                    add_candidate(m.get("content"), weight, f"meta_{attr_val}", in_content=False)

            # 9. JSON-LD article/webpage headline
            for script in soup.find_all("script", type="application/ld+json"):
                try:
                    data = json.loads(script.string or "")
                    items = data if isinstance(data, list) else [data]
                    for obj in items:
                        if not isinstance(obj, dict):
                            continue
                        obj_type = str(obj.get("@type", "")).lower()
                        if obj_type in ("organization", "website", "person", "localbusiness"):
                            continue
                        for k in ("headline", "name"):
                            if isinstance(obj.get(k), str):
                                add_candidate(obj[k], 67, "json_ld", in_content=False)
                except Exception:
                    pass
        else:
            content_root = None

        if not soup and menu_title:
            add_candidate(menu_title, 80, "menu_title", allow_compound=False, in_content=False)

        # 10. URL slug fallback (ignore bare broad category folder names when no specific slug exists)
        if default_url:
            clean_url_title = self.extract_title_from_url(default_url)
            if clean_url_title and clean_url_title.lower() not in self.broad_category_labels:
                add_candidate(clean_url_title, 50, "url_slug", allow_compound=False, in_content=False)

        # 11. Content-based fallback when no structured title was valid
        used_fallback = False
        if not raw_candidates and content_root is not None:
            fb = self._extract_content_fallback(content_root, default_url, brand_info)
            if fb:
                add_candidate(fb, 45, "content_fallback", allow_compound=False, in_content=True)
                used_fallback = True

        # Rank candidates using content-relevance scoring
        ranked = []
        for base_score, neg_order, src_name, in_content, cand in raw_candidates:
            final_score = base_score
            cand_words = [
                w for w in re.findall(r'[a-z0-9]{3,}', cand.lower())
                if w not in self._stopword_tokens
            ]
            if content_keywords and cand_words:
                overlap = sum(1 for w in cand_words if w in content_keywords)
                overlap_ratio = overlap / len(cand_words)
                if overlap > 0:
                    final_score += int(round(overlap_ratio * 10))
                elif not in_content and len(content_keywords) >= 5:
                    # External title (<title>/meta/nav) with 0% overlap against non-empty body
                    final_score -= 12

            # Slight preference for descriptive multi-word titles over vague single words (unless known acronym)
            if len(cand.split()) == 1 and cand.lower() not in self.known_acronyms:
                final_score -= 10
            if len(cand) > 150:
                final_score -= 6

            ranked.append((final_score, neg_order, src_name, cand))

        if ranked:
            ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
            best_score, _, best_src, best_title = ranked[0]
            if best_src in ("url_slug", "content_fallback"):
                used_fallback = True
            return {
                "title": best_title,
                "source": best_src,
                "used_fallback": used_fallback,
                "candidates": [(r[0], r[2], r[3]) for r in ranked[:8]],
                "rejected": rejected[:8],
            }

        # 12. Controlled fallback (never return website domain/branding or layout tokens)
        cat_hint = self.classify_category("", "", default_url) if default_url else ""
        controlled = f"{cat_hint} Document" if cat_hint and cat_hint not in ("Acts", "") else "Knowledge Bank Entry"
        return {
            "title": controlled,
            "source": "controlled_fallback",
            "used_fallback": True,
            "candidates": [],
            "rejected": rejected[:8],
        }

    def extract_title(self, soup, default_url="", menu_title=""):
        """Returns the resolved title string using extract_title_with_diagnostics()."""
        return self.extract_title_with_diagnostics(soup, default_url=default_url, menu_title=menu_title)["title"]

    def clean_slug_to_title(self, slug):
        """Converts raw URL slugs into human-readable titles preserving acronyms."""
        if not slug:
            return ""
        slug = re.sub(r'\.(aspx|html|htm|php|jsp|cfm)$', '', slug, flags=re.I)
        slug = re.sub(r'^-?\d+[-_]', '', slug)
        if slug.lower() == 'f_e_m_a':
            return 'FEMA'

        # Split camelCase (e.g. HomeBuyerRefund -> Home Buyer Refund, TDSCalculator2026 -> TDS Calculator 2026)
        slug = re.sub(r'([a-z])([A-Z])', r'\1 \2', slug)
        slug = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', slug)
        slug = re.sub(r'([a-zA-Z])(\d{4}\b)', r'\1 \2', slug)

        words = re.split(r'[-_\s]+', slug)
        clean_words = []
        for idx, w in enumerate(words):
            if not w:
                continue
            w_lower = w.lower()
            if w_lower in self.known_acronyms:
                clean_words.append(self.known_acronyms[w_lower])
            elif w_lower in self.roman_numerals:
                clean_words.append(w.upper())
            elif idx > 0 and w_lower in {'of', 'and', 'the', 'for', 'in', 'on', 'to', 'vs'}:
                clean_words.append('Vs' if w_lower == 'vs' else w_lower)
            elif w.isupper() and len(w) <= 5 and not re.search(r'[AEIOU]', w):
                clean_words.append(w)
            else:
                clean_words.append(w.capitalize())
        res = " ".join(clean_words).strip()
        if res.lower().startswith('cal ') and 'calculator' not in res.lower():
            res = res[4:].strip() + ' Calculator'
        return res

    def extract_title_from_url(self, url):
        """Extracts a clean, human-readable title from URL hierarchy when HTML title is generic or missing."""
        if not url:
            return ""
        parsed = urllib.parse.urlparse(url)
        segments = [urllib.parse.unquote(s) for s in parsed.path.split('/') if s and s != '.aspx']
        if not segments:
            return ""

        ignored_segments = {
            'resources', 'laws', 'notificationsearch', 'advancesearch',
            'notification', 'bullnotification', 'resource', 'ca_tool',
            'notificationdetail', 'notificationdetail.aspx',
            'index', 'index.html', 'index.php', 'index.aspx',
            'default', 'default.aspx', 'page', 'pages', 'post', 'posts',
            'article', 'articles', 'doc', 'docs', 'view', 'detail', 'details',
            'item', 'items', 'content', 'class', 'class.aspx', 'container',
            'row', 'column', 'wrapper', 'section', 'header', 'footer',
            'nav', 'navigation', 'menu', 'sidebar', 'admin', 'login', 'search'
        }
        meaningful = [
            s for s in segments
            if s.lower() not in ignored_segments
            and re.sub(r'\.(aspx|html|htm|php|jsp|cfm)$', '', s.lower()) not in ignored_segments
            and not re.fullmatch(r'\d+', s)
        ]
        if not meaningful:
            meaningful = [s for s in segments if 'notificationdetail' not in s.lower() and not re.fullmatch(r'\d+', s)]
        if not meaningful:
            return ""

        candidate = meaningful[-1]
        title = self.clean_slug_to_title(candidate)
        if title.lower() in self.broad_category_labels or title.lower() in self.generic_titles:
            if len(meaningful) > 1:
                alt = self.clean_slug_to_title(meaningful[-2])
                if alt and alt.lower() not in self.generic_titles:
                    title = alt

        if not title or re.fullmatch(r'\d+', title) or title.lower() in {'index', 'page', 'doc', 'article', 'post', 'view', 'detail', 'details'}:
            return ""
        return title

    def classify_category(self, title, html_text, page_url=""):
        """
        Classifies the content into one of the 7 Primary Categories:
        Utilities, Acts, Forms, Rules, Bulletins, Calculators, Links.
        Prioritizes exact URL path patterns and title keywords.
        """
        url_lower = (page_url or "").lower()
        title_lower = (title or "").lower()

        # 1. Exact URL Path Matching (Highest Reliability)
        if "/resources/utilities/" in url_lower:
            return "Utilities"
        if "/resources/forms/" in url_lower:
            return "Forms"
        if "/resources/bulletins/" in url_lower:
            return "Bulletins"
        if "/resources/calculators/" in url_lower:
            return "Calculators"
        if "/resources/links/" in url_lower:
            return "Links"
        if "/notificationsearch/" in url_lower or "/advancesearch/" in url_lower or "/bulletins/" in url_lower or "/bulletin/" in url_lower:
            return "Bulletins"
        if "/laws/" in url_lower:
            if "rule" in url_lower or "rule" in title_lower:
                return "Rules"
            return "Acts"

        # 2. Title Keyword Matching (Strict on title to avoid matching navbar tokens in page body)
        if any(w in title_lower for w in ["calculator", "calculate", "mrp", "hra", "eml", "loan", "rera", "net profit", "net worth"]):
            return "Calculators"
        if any(w in title_lower for w in ["bulletin", "circular", "notification", "sebi", "rbi"]):
            return "Bulletins"
        if any(w in title_lower for w in ["rates of tds", "rates of income tax", "depreciation", "ifsc", "tds rate", "utility", "utilities"]):
            return "Utilities"
        if any(w in title_lower for w in ["form", "forms", "roc form", "cgst form", "declaration form"]):
            return "Forms"
        if any(w in title_lower for w in ["rule", "rules"]):
            return "Rules"
        if any(w in title_lower for w in ["act", "acts", "statute", "code", "amendment act"]):
            return "Acts"
        if any(w in title_lower for w in ["important link", "useful link", "links", "portal"]):
            return "Links"

        # 3. URL Token Path Matching
        if "calc" in url_lower:
            return "Calculators"
        if "bulletin" in url_lower or "notif" in url_lower or "circ" in url_lower:
            return "Bulletins"
        if "utilit" in url_lower:
            return "Utilities"
        if "form" in url_lower:
            return "Forms"
        if "rule" in url_lower:
            return "Rules"
        if "act" in url_lower or "law" in url_lower:
            return "Acts"
        if "link" in url_lower:
            return "Links"

        return "Acts"

    def _download_single_pdf(self, pdf_url, link_text, http):
        """Helper to download a single PDF attachment safely. Always returns attachment metadata."""
        filename = ""
        try:
            parsed_path = urllib.parse.urlparse(pdf_url).path
            base = os.path.basename(parsed_path)
            if base and base.lower().endswith(".pdf"):
                filename = base
            else:
                clean_text = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', link_text[:50]).strip('_')
                filename = f"{clean_text}.pdf" if clean_text else f"document_{int(datetime.now().timestamp())}.pdf"

            local_path = os.path.join(self.pdf_dir, filename)

            # Skip download if file already exists locally
            if os.path.exists(local_path) and os.path.getsize(local_path) > 0:
                file_size = os.path.getsize(local_path)
                logger.info(f"Skipped PDF download (already exists locally): {filename}")
                return {
                    "file_name": filename,
                    "file_url": pdf_url,
                    "local_storage_path": local_path,
                    "file_size_bytes": file_size
                }

            # Download PDF via HTTP session
            resp = http.get(pdf_url, headers=HTTP_HEADERS, timeout=REQUEST_TIMEOUT, stream=True)
            if resp.status_code == 200:
                with open(local_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=8192):
                        f.write(chunk)

                file_size = os.path.getsize(local_path)
                logger.info(f"Downloaded PDF attachment: {filename} ({file_size} bytes)")
                return {
                    "file_name": filename,
                    "file_url": pdf_url,
                    "local_storage_path": local_path,
                    "file_size_bytes": file_size
                }
        except Exception as e:
            logger.warning(f"Could not download PDF from {pdf_url}: {str(e)}")

        # Fallback: Always preserve attachment metadata with URL so user can view/download directly
        if not filename:
            clean_text = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', link_text[:50]).strip('_')
            filename = f"{clean_text}.pdf" if clean_text else f"document_{int(datetime.now().timestamp())}.pdf"

        return {
            "file_name": filename,
            "file_url": pdf_url,
            "local_storage_path": "",
            "file_size_bytes": 0
        }

    def extract_and_download_pdfs(self, soup, base_url, session=None):
        """
        Intelligently discovers and groups all PDF attachments belonging to this Knowledge Bank page.
        Handles both direct .pdf download links and structured table form rows with PDF/notificationdetail links.
        Returns list of attachment metadata dictionaries.
        """
        attachments = []
        pdf_links = set()
        http = session or requests

        # 1. Structured table row parsing (e.g., Forms, Bulletins, Utilities listings)
        for tr in soup.find_all("tr"):
            row_anchors = tr.find_all("a", href=True)
            if not row_anchors:
                continue

            # Extract human-readable description from the row's text cells
            cells = tr.find_all(["td", "th"])
            cell_texts = []
            for td in cells:
                td_copy = BeautifulSoup(str(td), "html.parser")
                for a_tag in td_copy.find_all("a"):
                    a_tag.decompose()
                t = td_copy.get_text(strip=True)
                if t and len(t) > 1 and t.lower() not in ["view", "download", "pdf", "word", "excel", "action", "actions"]:
                    cell_texts.append(t)

            row_desc = " - ".join(cell_texts).strip()

            for a in row_anchors:
                href = a['href'].strip()
                a_text = a.get_text(strip=True)
                is_pdf_link = (
                    href.lower().endswith(".pdf") or
                    ".pdf?" in href.lower() or
                    "pdf" in a_text.lower() or
                    ("notificationdetail" in href.lower() and any(k in a_text.lower() for k in ["pdf", "download", "view", "doc"]))
                )
                if is_pdf_link:
                    full_url = urllib.parse.urljoin(base_url, href)
                    doc_title = row_desc if row_desc else (a_text or "PDF Attachment")
                    pdf_links.add((full_url, doc_title))

        # 2. General content links to .pdf files
        for a in soup.find_all("a", href=True):
            href = a['href'].strip()
            a_text = a.get_text(strip=True)
            if href.lower().endswith(".pdf") or ".pdf?" in href.lower():
                full_url = urllib.parse.urljoin(base_url, href)
                pdf_links.add((full_url, a_text or "Download PDF"))

        if not pdf_links:
            return []

        # Download PDFs concurrently using ThreadPoolExecutor
        from concurrent.futures import ThreadPoolExecutor, as_completed
        workers = min(5, len(pdf_links))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(self._download_single_pdf, pdf_url, link_text, http)
                for pdf_url, link_text in pdf_links
            ]
            for future in as_completed(futures):
                res = future.result()
                if res:
                    attachments.append(res)

        return attachments

    def extract_subpages(self, soup, base_url, max_subpages=5, session=None):
        """Discovers linked sub-pages strictly within the main content of this knowledge entry."""
        sub_pages = []
        base_domain = urllib.parse.urlparse(base_url).netloc
        visited = {base_url}
        http = session or requests

        # Clone and decompose navigation, headers, footers, and menu containers
        clean_soup = BeautifulSoup(str(soup), "html.parser")
        for tag in clean_soup.find_all(["nav", "header", "footer", "aside"]):
            tag.decompose()
        for tag in clean_soup.find_all(["div", "ul"], class_=lambda c: c and any(k in c.lower() for k in ["navbar", "nav-", "footer", "menu-container", "topbar"])):
            tag.decompose()

        for a in clean_soup.find_all("a", href=True):
            if max_subpages is not None and max_subpages > 0 and len(sub_pages) >= max_subpages:
                break

            href = a['href'].strip()
            if not href or href == '#' or any(href.lower().startswith(p) for p in ['javascript:', 'mailto:', 'tel:']):
                continue

            full_url = urllib.parse.urljoin(base_url, href.split('#')[0].strip())
            parsed = urllib.parse.urlparse(full_url)
            path = parsed.path.lower()

            # Only follow links on the same domain that belong strictly to Knowledge Bank
            if parsed.netloc == base_domain and full_url not in visited:
                # Exclude company/services pages
                if "/resource/" in path and "/resources/" not in path:
                    continue
                if any(bad in path for bad in ['/services/', '/team', '/about', '/contact', '/career', '/login', '/query', 'home.aspx', 'partner', 'vision', 'ifrs']):
                    continue
                # Must be a legitimate Knowledge Bank path
                if any(p in path for p in ['/laws/', '/resources/', '/notificationsearch/', '/advancesearch/']):
                    if any(ext in path for ext in ['.aspx', '.html', '.htm', '']) and not path.endswith('.pdf'):
                        visited.add(full_url)
                        try:
                            resp = http.get(full_url, headers=HTTP_HEADERS, timeout=REQUEST_TIMEOUT)
                            if resp.status_code == 200:
                                sub_soup = BeautifulSoup(resp.text, "html.parser")
                                sub_title = self.extract_title(sub_soup, full_url)
                                sub_pages.append({
                                    "sub_page_url": full_url,
                                    "sub_page_title": sub_title,
                                    "sub_page_html": resp.text
                                })
                                logger.info(f"Extracted sub-page: {sub_title} ({full_url})")
                        except Exception as e:
                            logger.warning(f"Could not fetch sub-page {full_url}: {str(e)}")

        return sub_pages

    def extract_notification_number(self, title, html_content):
        """Extracts circular/notification number using regex pattern matching."""
        combined = f"{title} {html_content[:1000]}"
        patterns = [
            r'(?:notification|circular|bulletin|act|rule)\s*(?:no\.?|number|#)?\s*([a-zA-Z0-9/\-_]{3,30})',
            r'\b(\d{1,4}/\d{2,4})\b',
            r'\b([A-Z]{2,5}-\d{2,6})\b'
        ]
        for pattern in patterns:
            match = re.search(pattern, combined, re.IGNORECASE)
            if match:
                val = match.group(1).strip()
                if len(val) >= 3 and not val.lower().startswith(('http', 'www', 'aspx', 'html')):
                    return val
        return "N/A"

    def extract_summary(self, html_content, max_len=300):
        """Extracts clean text summary from HTML content."""
        if not html_content:
            return ""
        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(separator=" ", strip=True)
        if len(text) > max_len:
            return text[:max_len].rsplit(' ', 1)[0] + "..."
        return text

    def extract_published_date(self, soup, html_text=""):
        """Extracts publication date from text using regex or fallback to today."""
        combined = f"{soup.get_text()} {html_text[:500]}"
        date_patterns = [
            r'\b(\d{1,2}[-/\.](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[-/\.]\d{2,4})\b',
            r'\b(\d{1,2}[-/\.]\d{1,2}[-/\.]\d{4})\b',
            r'\b(\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2})\b'
        ]
        for pat in date_patterns:
            match = re.search(pat, combined, re.IGNORECASE)
            if match:
                raw_d = match.group(1)
                for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d-%b-%Y", "%d/%b/%Y"):
                    try:
                        dt = datetime.strptime(raw_d, fmt)
                        return dt.strftime("%Y-%m-%d")
                    except ValueError:
                        pass
        return datetime.now().strftime("%Y-%m-%d")

    def normalize_html_for_fingerprint(self, raw_html):
        """
        Normalizes scraped HTML into a clean, stable structural representation
        for deterministic content hashing. Strips dynamic ASP.NET state tokens,
        embedded scripts, styles, comments, and whitespace jitter.
        """
        if not raw_html:
            return ""

        # 1. Strip script, style, noscript, iframe tags
        clean = re.sub(r'<(script|style|noscript|iframe)\b[^>]*>.*?</\1>', '', raw_html, flags=re.DOTALL | re.IGNORECASE)

        # 2. Strip HTML comments (which often contain server render timestamps/build numbers)
        clean = re.sub(r'<!--.*?-->', '', clean, flags=re.DOTALL)

        # 3. Strip all ASP.NET hidden inputs (__VIEWSTATE, __EVENTVALIDATION, etc.)
        clean = re.sub(r'<input[^>]+name=["\']__(?:VIEWSTATE|EVENTVALIDATION|VIEWSTATEGENERATOR|EVENTTARGET|EVENTARGUMENT)[^"\']*["\'][^>]*>', '', clean, flags=re.IGNORECASE)
        clean = re.sub(r'<input[^>]+id=["\']__(?:VIEWSTATE|EVENTVALIDATION|VIEWSTATEGENERATOR|EVENTTARGET|EVENTARGUMENT)[^"\']*["\'][^>]*>', '', clean, flags=re.IGNORECASE)
        clean = re.sub(r'<input[^>]+type=["\']hidden["\'][^>]*>', '', clean, flags=re.IGNORECASE)

        # 4. Strip session IDs or dynamic tokens in attributes/links
        clean = re.sub(r'(\?|&)(?:sid|sessionid|sess|token|v|ver|_)=\w+', '', clean, flags=re.IGNORECASE)

        # 5. Extract core content container if present (SCA & Associates / ASP.NET pages)
        match = re.search(r'<(?:div|table)[^>]+id=["\'](?:HomepagecontentControl|content_?control|main_?content|form1|aspnetform)["\'][^>]*>(.*?)</(?:div|table)>', clean, flags=re.DOTALL | re.IGNORECASE)
        if match:
            clean = match.group(1)

        # 6. Strip headers, footers, navs
        clean = re.sub(r'<(?:header|footer|nav)\b[^>]*>.*?</(?:header|footer|nav)>', '', clean, flags=re.DOTALL | re.IGNORECASE)

        # 7. Normalize all whitespace sequences
        clean = re.sub(r'\s+', ' ', clean).strip()
        return clean

    def compute_content_fingerprint(self, html_content, title="", category="", notification_number="", attachment_urls=None):
        """
        Computes a stable SHA-256 fingerprint hash of the published article content and metadata.
        Guarantees that re-scraping an unchanged article results in the identical hash.
        """
        norm_html = self.normalize_html_for_fingerprint(html_content)
        t_clean = re.sub(r'\s+', ' ', (title or "").strip().lower())
        c_clean = re.sub(r'\s+', ' ', (category or "").strip().lower())
        n_clean = (notification_number or "").strip().lower()
        if n_clean in ['n/a', 'none', '']:
            n_clean = ''
            
        att_str = ""
        if attachment_urls:
            sorted_atts = sorted([str(u).strip().lower() for u in attachment_urls if u])
            att_str = "|".join(sorted_atts)

        fingerprint_payload = f"{norm_html}|{t_clean}|{c_clean}|{n_clean}|{att_str}"
        return hashlib.sha256(fingerprint_payload.encode('utf-8')).hexdigest()

    def _count_valid_attachments(self, attachments):
        """Counts genuinely valid downloaded/accessible document attachments, ignoring failed fallbacks."""
        if not attachments:
            return 0
        supported_exts = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".zip", ".rar")
        valid_count = 0
        for att in attachments:
            if not isinstance(att, dict):
                continue
            file_url = str(att.get("file_url") or "").strip()
            file_name = str(att.get("file_name") or "").strip()
            local_path = str(att.get("local_storage_path") or "").strip()
            try:
                file_size = int(att.get("file_size_bytes") or 0)
            except (TypeError, ValueError):
                file_size = 0

            if not file_url and not local_path:
                continue
            # Failed downloads in _download_single_pdf() return local_storage_path="" and file_size_bytes=0
            if file_size <= 0:
                continue

            name_or_url = (file_name or file_url).lower().split("?")[0]
            if not (name_or_url.endswith(supported_exts) or ".pdf" in file_url.lower()):
                continue

            if local_path:
                if os.path.exists(local_path):
                    disk_size = os.path.getsize(local_path)
                    if disk_size <= 0:
                        continue
                    # Reject HTML 404/error pages accidentally saved with a .pdf filename
                    if name_or_url.endswith(".pdf"):
                        try:
                            with open(local_path, "rb") as fh:
                                head = fh.read(64).lstrip().lower()
                            if head.startswith((b"<!doctype", b"<html", b"<head", b"<body")):
                                continue
                        except Exception:
                            pass
                elif os.path.isabs(local_path) and os.path.exists(os.path.dirname(local_path)):
                    # Path points to a real existing directory (like storage/pdfs) yet file does not exist
                    continue

            valid_count += 1
        return valid_count

    def _describe_element(self, elem):
        """Returns a compact selector-like description (e.g. 'div#HomepagecontentControl') for logging."""
        if not elem or not getattr(elem, "name", None):
            return "none"
        el_id = elem.get("id")
        el_cls = elem.get("class")
        desc = elem.name
        if el_id:
            desc += f"#{el_id}"
        elif el_cls:
            cls_first = el_cls[0] if isinstance(el_cls, list) else str(el_cls).split()[0]
            if cls_first:
                desc += f".{cls_first}"
        return desc

    def _strip_interactive_controls(self, content_root):
        """
        Clones content_root and removes interactive form controls (<input>, <select>,
        <button>, small <label>, search-only <form>) for pure content measurement
        without mutating the original soup.
        Unwraps <fieldset> and content-wrapping <form> tags so ASP.NET Bulletin
        results tables and nested articles are preserved.
        """
        measure_root = BeautifulSoup(str(content_root), "html.parser")
        has_form_controls = bool(measure_root.find(["form", "input", "select", "textarea", "button", "label"]))

        # Tag table rows that hold interactive search/calculator controls before removing those controls
        for tr in measure_root.find_all("tr"):
            if tr.find("table"):
                continue
            if tr.find(["input", "select", "textarea", "button"]):
                tr_text = self._clean_whitespace(tr.get_text(" ", strip=True))
                has_doc_link = any(
                    a.get("href")
                    and not a["href"].strip().startswith("#")
                    and "javascript:" not in a["href"].lower()
                    and len(self._clean_whitespace(a.get_text(" ", strip=True))) >= 25
                    for a in tr.find_all("a", href=True)
                )
                if not has_doc_link and len(tr_text) < 1200:
                    tr["data-form-row"] = "1"

        # Never decompose <fieldset> — in ASP.NET it routinely wraps both search controls and results grids
        for fs in list(measure_root.find_all("fieldset")):
            fs.unwrap()

        # Remove genuine interactive controls
        for tag in measure_root.find_all(["input", "select", "option", "textarea", "button", "datalist"]):
            tag.decompose()

        # Only decompose short/non-container <label> tags
        for lbl in list(measure_root.find_all("label")):
            if lbl.find(["table", "ul", "ol", "p", "article", "section", "h1", "h2", "h3", "h4"]):
                lbl.unwrap()
            elif len(self._clean_whitespace(lbl.get_text(" ", strip=True))) <= 120:
                lbl.decompose()
            else:
                lbl.unwrap()

        # Remove tagged form-only table rows (search filters & calculator input rows) unless they hold empty-state notices
        for tr in list(measure_root.find_all("tr", attrs={"data-form-row": "1"})):
            tr_txt = self._clean_whitespace(tr.get_text(" ", strip=True))
            if any(p.search(tr_txt) for p in self._empty_data_patterns + self._placeholder_patterns + self._soft_error_patterns):
                continue
            tr.decompose()

        # Remove or unwrap <form> elements safely
        for form_tag in list(measure_root.find_all("form")):
            if not getattr(form_tag, "attrs", None):
                continue
            form_id = str(form_tag.get("id", "")).lower()
            form_name = str(form_tag.get("name", "")).lower()
            is_aspnet_wrapper = bool(re.search(r'^(?:form1|aspnetform)$', form_id) or re.search(r'^(?:form1|aspnetform)$', form_name))

            non_form_text = self._clean_whitespace(form_tag.get_text(" ", strip=True))
            has_non_form_table = any(not tr.get("data-form-row") for tr in form_tag.find_all("tr") if not tr.find("table"))
            has_content_blocks = (
                len(form_tag.find_all(["p", "article", "h1", "h2", "h3"])) >= 2
                or len(form_tag.find_all("li")) >= 2
                or has_non_form_table
            )
            if is_aspnet_wrapper or has_content_blocks or len(non_form_text) >= 150:
                form_tag.unwrap()
            else:
                form_tag.decompose()

        return measure_root, has_form_controls

    def _has_meaningful_table(self, measure_root):
        """
        Checks whether measure_root contains at least one genuine data table
        with actual non-header, non-empty, non-pagination, non-search-form data rows.
        Returns (has_table, total_data_rows, has_empty_result_table).
        """
        if not measure_root:
            return False, 0, False

        total_data_rows = 0
        has_empty_result_table = False

        for table in measure_root.find_all("table"):
            t_class = " ".join(table.get("class", [])) if isinstance(table.get("class"), list) else str(table.get("class", ""))
            t_id = str(table.get("id", ""))
            if re.search(r'calendar|datepicker|radpicker|radcalendar|rctitle|rctable|rcmaintable|search|rgpager|pager|pagination|menu|nav', f"{t_class} {t_id}", re.I):
                continue

            # Skip outer layout wrapper tables that contain nested data tables
            if table.find("table"):
                continue

            table_data_rows = 0
            single_col_prose_rows = 0
            saw_empty_row = False
            all_trs = table.find_all("tr")
            has_explicit_header = bool(
                table.find("thead")
                or any(
                    r.find_all(["td", "th"]) and all(c.name == "th" for c in r.find_all(["td", "th"]))
                    for r in all_trs
                )
            )
            non_empty_trs = [
                r for r in all_trs
                if not r.get("data-form-row")
                and not r.find_parent(["thead", "tfoot"])
                and not r.find("table")
                and self._clean_whitespace(r.get_text(" ", strip=True))
            ]
            # If a table has no <thead>/<th> header and only 1 visible row without links/numbers/dates, treat it as a header-only table
            single_row_without_header = (not has_explicit_header and len(non_empty_trs) == 1)

            for tr in all_trs:
                if tr.get("data-form-row") == "1":
                    continue
                if tr.find_parent(["thead", "tfoot"]):
                    continue
                if tr.find("table"):
                    continue
                tr_cls = " ".join(tr.get("class", [])) if isinstance(tr.get("class"), list) else str(tr.get("class", ""))
                if re.search(r'\b(?:rgpager|pager|pagination|rgheader|rgfilterrow)\b', tr_cls, re.I):
                    continue

                cells = tr.find_all(["td", "th"])
                if not cells:
                    continue
                # Skip rows consisting purely of <th> header cells
                if all(c.name == "th" for c in cells):
                    continue

                cell_texts = []
                non_link_cell_texts = []
                for c in cells:
                    c_txt = self._clean_whitespace(c.get_text(" ", strip=True))
                    if not c_txt:
                        continue
                    c_low = c_txt.lower().rstrip(":.,;-")
                    if c_low in {"view", "download", "pdf", "word", "excel", "action", "actions", "-", "--", "n/a"}:
                        continue
                    if re.match(r'^[\w\s]+:\s*(?:rs\.?\s*)?0+(?:\.0+)?\s*%?$', c_low):
                        continue
                    if re.match(r'^[a-zA-Z\s/()%.-]{2,40}:\s*$', c_txt):
                        continue
                    cell_texts.append(c_txt)

                    c_clone = BeautifulSoup(str(c), "html.parser")
                    for a_tag in c_clone.find_all("a"):
                        a_tag.decompose()
                    nl_txt = self._clean_whitespace(c_clone.get_text(" ", strip=True))
                    if nl_txt:
                        non_link_cell_texts.append(nl_txt)

                if not cell_texts:
                    continue

                row_joined = " ".join(cell_texts).strip()

                # Reject pagination-only rows inside grids (e.g. "Page 1 of 8 Item 1 to 20 of 140")
                if re.match(r'^(?:page\s+\d+\s+of\s+\d+|you\s+are\s+viewing\s+page|items?\s+\d+\s+to\s+\d+|total\s+search\s+found|(?:\d+\s+|first\s+|prev(?:ious)?\s+|next\s+|last\s+)+)$', row_joined, re.I):
                    continue

                # Reject empty-state rows inside tables
                if any(pat.search(row_joined) for pat in self._empty_data_patterns + self._placeholder_patterns + self._soft_error_patterns):
                    saw_empty_row = True
                    continue

                # Reject rows made solely of column headers or search-form labels
                non_header_cells = [
                    ct for ct in cell_texts
                    if ct.lower().rstrip(":.,;") not in self._table_header_tokens
                ]
                if not non_header_cells:
                    continue

                meaningful_words = re.findall(r'[a-zA-Z0-9]{2,}', row_joined)
                non_link_joined = " ".join(non_link_cell_texts).strip()

                if len(cell_texts) >= 2 and len(row_joined) >= 8 and len(meaningful_words) >= 2:
                    if single_row_without_header:
                        has_data_signal = bool(
                            tr.find("a", href=True)
                            or re.search(r'\d', row_joined)
                            or any(len(ct) > 40 for ct in cell_texts)
                        )
                        if not has_data_signal:
                            continue
                    # Multi-column row with non-link metadata (dates/numbers) or >=3 columns (e.g. Bulletin grids)
                    if non_link_joined or len(cell_texts) >= 3:
                        table_data_rows += 1
                elif len(cell_texts) == 1 and len(non_link_joined) >= 25 and len(meaningful_words) >= 5:
                    # Single-column non-link prose rows only qualify in multi-row tables (not 1-row title boxes)
                    single_col_prose_rows += 1

            if single_col_prose_rows >= 2:
                table_data_rows += single_col_prose_rows

            if saw_empty_row and table_data_rows == 0:
                has_empty_result_table = True

            total_data_rows += table_data_rows

        return total_data_rows > 0, total_data_rows, has_empty_result_table

    def has_meaningful_data(self, soup, html_content="", attachments=None):
        """
        Validates whether a scraped page contains meaningful knowledge content,
        genuine tabular data, or valid document attachments.
        Returns a structured dict:
            {
                "is_valid": bool,
                "status": "VALID" | "SKIPPED_EMPTY",
                "reason": str,
                "metrics": {...}
            }
        """
        html_len = len(html_content or "")
        if soup is None and html_content:
            soup = BeautifulSoup(html_content, "html.parser")

        valid_att_count = self._count_valid_attachments(attachments)

        base_metrics = {
            "content_container": "none",
            "html_len": html_len,
            "char_count": 0,
            "word_count": 0,
            "unique_word_count": 0,
            "non_link_word_count": 0,
            "data_table_rows": 0,
            "valid_attachments": valid_att_count,
            "has_form_controls": False,
            "has_calendar_widget": False,
        }

        if soup is None:
            if valid_att_count > 0:
                return {
                    "is_valid": True,
                    "status": "VALID",
                    "reason": f"Valid page: {valid_att_count} valid attachment(s)",
                    "metrics": base_metrics,
                }
            return {
                "is_valid": False,
                "status": "SKIPPED_EMPTY",
                "reason": "SKIPPED_EMPTY: Insufficient meaningful text",
                "metrics": base_metrics,
            }

        has_calendar_widget = bool(
            soup.find(class_=re.compile(r'radpicker|radcalendar|calendar|datepicker|rctitle|rctable|rcmaintable', re.I))
            or soup.find(id=re.compile(r'calendar|datepicker|radpicker|datefrom|dateto', re.I))
        )

        # Isolate main content without mutating the caller's soup
        _, content_root = self._clean_soup_for_content(soup)
        container_desc = self._describe_element(content_root)

        # Detect calculator/utility cues before removing interactive controls
        raw_content_text = self._clean_whitespace(content_root.get_text(" ", strip=True))
        measure_root, has_form_controls = self._strip_interactive_controls(content_root)
        is_calculator_like = bool(
            has_form_controls and re.search(r'\b(?:calculator|calculate|instalment|emi|maturity\s+amount|interest\s+amount)\b', raw_content_text, re.I)
        )

        # Extract measurement text after removing interactive form controls
        raw_measured_text = self._clean_whitespace(measure_root.get_text(" ", strip=True))

        # Check soft-error, placeholder, and empty-data patterns
        matched_soft_error = any(p.search(raw_measured_text) for p in self._soft_error_patterns)
        matched_placeholder = any(p.search(raw_measured_text) for p in self._placeholder_patterns)
        matched_empty_data = any(p.search(raw_measured_text) for p in self._empty_data_patterns)

        # Also check <title> for soft-404 / server error indicators
        html_title_text = self._clean_whitespace(soup.title.get_text(" ", strip=True)) if soup.title else ""
        if html_title_text and any(p.search(html_title_text) for p in self._soft_error_patterns):
            matched_soft_error = True

        # Strip matched empty/placeholder/error phrases and residual UI/pagination boilerplate to measure true content
        def _strip_noise_for_text(txt):
            cleaned = txt
            for pat in (self._soft_error_patterns + self._placeholder_patterns + self._empty_data_patterns):
                cleaned = pat.sub(" ", cleaned)
            cleaned = self._validation_boilerplate_re.sub(" ", cleaned)
            # Strip calculator zero-value placeholders like "Instalment Amount: Rs. 0"
            cleaned = re.sub(r'\b[a-zA-Z\s/()%.-]{2,40}:\s*(?:rs\.?\s*)?0+(?:\.0+)?\s*%?', ' ', cleaned, flags=re.I)
            return re.sub(r'\s+', ' ', cleaned).strip(" -:|•·»›«‹*/.,;")

        residual_text = _strip_noise_for_text(raw_measured_text)
        words = re.findall(r"[a-zA-Z0-9]{2,}", residual_text)
        char_count = len(residual_text)
        word_count = len(words)
        unique_word_count = len({w.lower() for w in words})

        # Compute body-only prose (excluding headings/rdCenter titles) so long titles on "No Records Found" pages cannot pass as articles
        body_clone = BeautifulSoup(str(measure_root), "html.parser")
        for h_tag in body_clone.find_all(["h1", "h2", "h3", "h4", "legend"]):
            h_tag.decompose()
        for t_cell in body_clone.find_all(["td", "th", "div", "span"], class_=re.compile(r'\b(?:rdCenter|main-heading|doc-title|page-heading)\b', re.I)):
            if not t_cell.find("table"):
                t_cell.decompose()
        body_residual = _strip_noise_for_text(self._clean_whitespace(body_clone.get_text(" ", strip=True)))
        body_words = re.findall(r"[a-zA-Z0-9]{2,}", body_residual)
        body_char_count = len(body_residual)
        body_word_count = len(body_words)

        # Measure non-link text (helps distinguish link-only category index pages from real articles)
        link_count = len(measure_root.find_all("a", href=True))
        link_text_root = BeautifulSoup(str(measure_root), "html.parser")
        link_chars = 0
        for a_tag in link_text_root.find_all("a"):
            link_chars += len(self._clean_whitespace(a_tag.get_text(" ", strip=True)))
            a_tag.decompose()
        non_link_text = _strip_noise_for_text(self._clean_whitespace(link_text_root.get_text(" ", strip=True)))
        # Exclude raw underscore-joined slug headings (e.g. 'Karnataka_Value_Added_Tax_Rules,_2005') from non-link prose count
        non_link_no_slugs = re.sub(r'\b[A-Za-z0-9]+(?:_[A-Za-z0-9,()-]+){2,}\b', ' ', non_link_text)
        non_link_no_slugs = re.sub(r'\b(?:content|section|chapter|part|schedule)\b', ' ', non_link_no_slugs, flags=re.I)
        non_link_words = len(re.findall(r"[a-zA-Z0-9]{2,}", non_link_no_slugs))
        total_pre_link_chars = max(1, len(raw_measured_text))
        link_char_ratio = link_chars / total_pre_link_chars

        # Check meaningful tabular data
        has_table, data_table_rows, has_empty_result_table = self._has_meaningful_table(measure_root)
        if has_empty_result_table:
            matched_empty_data = True

        metrics = {
            "content_container": container_desc,
            "html_len": html_len,
            "char_count": char_count,
            "word_count": word_count,
            "unique_word_count": unique_word_count,
            "non_link_word_count": non_link_words,
            "data_table_rows": data_table_rows,
            "valid_attachments": valid_att_count,
            "has_form_controls": has_form_controls,
            "has_calendar_widget": has_calendar_widget,
        }

        # Rule C: Valid downloaded document/PDF attachments always qualify
        if valid_att_count > 0:
            return {
                "is_valid": True,
                "status": "VALID",
                "reason": f"Valid page: {valid_att_count} valid attachment(s)",
                "metrics": metrics,
            }

        # Rule B: Genuine tabular data qualifies (even if introductory text is minimal)
        if has_table:
            return {
                "is_valid": True,
                "status": "VALID",
                "reason": f"Valid page: {data_table_rows} meaningful data table row(s)",
                "metrics": metrics,
            }

        has_sufficient_text = (char_count >= 90 and word_count >= 14 and unique_word_count >= 9)
        has_sufficient_body_prose = (body_char_count >= 90 and body_word_count >= 14 and len({w.lower() for w in body_words}) >= 9)

        # Context-aware check when soft-error, placeholder, or empty-result patterns appear:
        # Reject unless genuine body prose (excluding just a long title/heading) remains
        if matched_soft_error:
            is_stack_trace = bool(re.search(r'(?:stack\s+trace|exception\s+details|source\s+error|version\s+information|microsoft\s+\.net\s+framework)', raw_measured_text, re.I))
            if is_stack_trace or not has_sufficient_body_prose:
                return {
                    "is_valid": False,
                    "status": "SKIPPED_EMPTY",
                    "reason": "SKIPPED_EMPTY: Soft-404 or server error",
                    "metrics": metrics,
                }
        if matched_placeholder and not has_sufficient_body_prose:
            return {
                "is_valid": False,
                "status": "SKIPPED_EMPTY",
                "reason": "SKIPPED_EMPTY: Placeholder content",
                "metrics": metrics,
            }
        if matched_empty_data and not has_sufficient_body_prose:
            return {
                "is_valid": False,
                "status": "SKIPPED_EMPTY",
                "reason": "SKIPPED_EMPTY: Empty ASP.NET or no-records result page",
                "metrics": metrics,
            }

        # Edge Case: Category index page with child links only and no actual article prose
        is_link_only_index = (
            link_count >= 2
            and non_link_words < 14
            and (link_char_ratio >= 0.60 or body_word_count < 14 or not has_sufficient_body_prose)
        )
        if is_link_only_index:
            return {
                "is_valid": False,
                "status": "SKIPPED_EMPTY",
                "reason": "SKIPPED_EMPTY: Category index page with links only (no article content)",
                "metrics": metrics,
            }

        # Interactive calculator/utility pages without data tables or attachments must provide real explanatory prose
        if is_calculator_like:
            prose_blocks = [
                self._clean_whitespace(el.get_text(" ", strip=True))
                for el in measure_root.find_all(["p", "div", "article", "section", "li"])
                if not el.find(["table", "p", "div", "ul", "ol"])
            ]
            calc_prose = _strip_noise_for_text(" ".join(b for b in prose_blocks if len(b) >= 40))
            calc_prose_words = re.findall(r"[a-zA-Z]{2,}", calc_prose)
            if len(calc_prose) < 90 or len(calc_prose_words) < 14:
                return {
                    "is_valid": False,
                    "status": "SKIPPED_EMPTY",
                    "reason": "SKIPPED_EMPTY: Only interactive calculator controls detected",
                    "metrics": metrics,
                }

        # Rule A: Meaningful textual content qualifies
        if has_sufficient_text:
            return {
                "is_valid": True,
                "status": "VALID",
                "reason": f"Valid page: {char_count} meaningful chars, {word_count} words",
                "metrics": metrics,
            }

        # Otherwise skip with descriptive reason
        if has_form_controls and has_calendar_widget:
            skip_reason = "SKIPPED_EMPTY: Only search form and calendar detected"
        elif is_calculator_like:
            skip_reason = "SKIPPED_EMPTY: Only interactive calculator controls detected"
        elif has_form_controls:
            skip_reason = "SKIPPED_EMPTY: Only search form or interactive controls detected"
        elif has_calendar_widget:
            skip_reason = "SKIPPED_EMPTY: Only calendar widget detected"
        elif re.search(r'(?:page\s+\d+\s+of\s+\d+|you\s+are\s+viewing\s+page)', raw_measured_text, re.I):
            skip_reason = "SKIPPED_EMPTY: Only pagination controls detected"
        elif word_count > 0:
            skip_reason = "SKIPPED_EMPTY: Insufficient meaningful text"
        else:
            skip_reason = "SKIPPED_EMPTY: No meaningful table or attachments"

        return {
            "is_valid": False,
            "status": "SKIPPED_EMPTY",
            "reason": skip_reason,
            "metrics": metrics,
        }


