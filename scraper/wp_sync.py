import os
import sys
import re
import base64
import logging
import requests
from bs4 import BeautifulSoup
import urllib.parse
from datetime import datetime

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scraper.config import WP_CONFIG
from scraper.db_manager import DatabaseManager
from scraper.extractor import DataExtractor

import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger("WPSyncEngine")

class WordPressSyncEngine:
    def __init__(self, config=None, db_manager=None):
        self.config = config or WP_CONFIG
        self.db = db_manager or DatabaseManager()
        self.extractor = DataExtractor()
        
        url_clean = self.config["base_url"].rstrip("/")
        if url_clean.endswith("/wp-json"):
            url_clean = url_clean[:-8].rstrip("/")
        self.base_url = url_clean

        self.username = self.config["username"]
        self.password = self.config["application_password"]
        self.post_type = self.config["post_type"]
        self.timeout = self.config.get("timeout", 15)
        self.session = requests.Session()
        self.session.verify = False  # Ignore self-signed or staging SSL issues
        
        # Set Basic Auth Header if credentials provided
        if self.username and self.password:
            user_pass = f"{self.username}:{self.password}"
            encoded = base64.b64encode(user_pass.encode("utf-8")).decode("utf-8")
            self.session.headers.update({
                "Authorization": f"Basic {encoded}"
            })

    def is_configured(self):
        """Checks if WordPress API authentication credentials are provided."""
        return bool(self.base_url and self.username and self.password)

    def test_connection(self):
        """Validates connection to remote WordPress REST API endpoint."""
        url = f"{self.base_url}/wp-json/wp/v2/users/me"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code == 200:
                user_data = resp.json()
                logger.info(f"Connected successfully to WP REST API as '{user_data.get('slug', self.username)}'")
                return {"success": True, "user": user_data.get("name", self.username)}
            else:
                err_msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
                logger.error(f"WP REST API auth failed: {err_msg}")
                return {"success": False, "error": err_msg}
        except Exception as e:
            logger.error(f"Connection to WP REST API failed: {e}")
            return {"success": False, "error": str(e)}

    def upload_pdf_attachment(self, local_path, file_name):
        """Uploads a local PDF to the Remote WordPress Media Library via REST API."""
        if not os.path.exists(local_path):
            logger.warning(f"Local PDF file not found for upload: {local_path}")
            return None

        url = f"{self.base_url}/wp-json/wp/v2/media"
        headers = {
            "Content-Type": "application/pdf",
            "Content-Disposition": f'attachment; filename="{file_name}"'
        }

        try:
            with open(local_path, "rb") as f:
                file_data = f.read()

            resp = self.session.post(url, headers=headers, data=file_data, timeout=self.timeout)
            if resp.status_code in [200, 201]:
                media_info = resp.json()
                remote_url = media_info.get("source_url")
                logger.info(f"Uploaded PDF to WP Media Library: {remote_url}")
                return remote_url
            else:
                logger.warning(f"Failed PDF upload to WP ({resp.status_code}): {resp.text[:150]}")
                return None
        except Exception as e:
                logger.error(f"Error uploading PDF to WP REST API: {e}")
                return None

    def resolve_clean_title(self, stored_title, raw_html, source_url=""):
        """Uses the existing intelligent title-generation system when stored_title needs resolution."""
        stored = self.extractor._clean_whitespace(stored_title or "")
        soup = BeautifulSoup(raw_html, "html.parser") if raw_html and raw_html.strip() else None
        brand_info = self.extractor._extract_site_brand_info(soup, source_url)

        needs_resolution = (
            not stored
            or self.extractor.is_generic_or_widget(stored, source_url, brand_info)
            or "_" in stored
            or (stored == stored.lower() and " " not in stored)
        )

        if needs_resolution and soup is not None:
            resolved = self.extractor.extract_title(soup, default_url=source_url)
            if resolved and not self.extractor.is_generic_or_widget(resolved, source_url, brand_info):
                return resolved

        norm = self.extractor.normalize_title_text(stored)
        return norm or stored or "Knowledge Bank Record"

    def _resolve_safe_abs_url(self, raw_url, base_url="", allow_data_image=False):
        url = (raw_url or "").strip()
        if not url:
            return ""
        scheme_check = re.sub(r'[\x00-\x20]+', '', url)
        if re.match(r'^(?:javascript|vbscript):', scheme_check, re.I):
            return ""
        if re.match(r'^data:', scheme_check, re.I):
            if allow_data_image and re.match(r'^data:image/(?:png|jpeg|jpg|gif|webp);base64,[a-z0-9+/=]+$', scheme_check, re.I):
                return url
            return ""
        if url.startswith("#") or re.match(r'^https?://', url, re.I):
            return url
        if url.startswith("//"):
            scheme = urllib.parse.urlparse(base_url).scheme or "https" if base_url else "https"
            return f"{scheme}:{url}"
        if not base_url:
            return ""
        return urllib.parse.urljoin(base_url, url)

    def _select_main_content_node(self, soup):
        """Dynamically locates the primary content container across primary and backup websites."""
        selectors = [
            lambda s: s.find_all(id=re.compile(r'^HomepagecontentControl$', re.I)),
            lambda s: s.find_all(id=re.compile(r'contentplaceholder|content_?control|main_?content', re.I)),
            lambda s: s.find_all("main"),
            lambda s: s.find_all(attrs={"role": "main"}),
            lambda s: s.find_all("article"),
            lambda s: s.find_all(class_=re.compile(
                r'\b(?:main[-_]?content|entry[-_]?content|post[-_]?content|post[-_]?body|'
                r'article[-_]?body|article[-_]?content|document[-_]?content|page[-_]?content|'
                r'bulletin[-_]?content|news[-_]?content|blog[-_]?content|single[-_]?content|'
                r'td-post-content|elementor-widget-theme-post-content|content-area)\b', re.I
            )),
            lambda s: s.find_all(id=re.compile(r'^(?:content|main|primary)$', re.I)),
        ]

        def score_node(el):
            txt = self.extractor._clean_whitespace(el.get_text(" ", strip=True))
            if len(txt) < 5:
                return 0
            return len(txt) + (len(el.find_all("table")) * 200) + (len(el.find_all("p")) * 50) + (len(el.find_all("li")) * 40)

        fallback = None
        fallback_score = 0
        for finder in selectors:
            matches = finder(soup)
            if not matches:
                continue
            best = max(matches, key=score_node)
            b_score = score_node(best)
            txt_len = len(self.extractor._clean_whitespace(best.get_text(" ", strip=True)))
            has_struct = bool(best.find(["table", "p", "ul", "ol"]))
            if txt_len >= 60 or (txt_len >= 15 and has_struct):
                return best
            if b_score > fallback_score:
                fallback_score = b_score
                fallback = best

        if fallback is not None:
            return fallback

        body = soup.body or soup
        best_block = None
        best_block_score = 0
        for block in body.find_all(["div", "section", "td"]):
            txt = self.extractor._clean_whitespace(block.get_text(" ", strip=True))
            txt_len = len(txt)
            if txt_len < 80:
                continue
            link_chars = sum(len(self.extractor._clean_whitespace(a.get_text(" ", strip=True))) for a in block.find_all("a"))
            non_link_len = max(0, txt_len - link_chars)
            score = non_link_len + (len(block.find_all("table")) * 150) + (len(block.find_all("p")) * 40)
            if score > best_block_score:
                best_block_score = score
                best_block = block

        return best_block or body

    def clean_and_extract_html_content(self, raw_html, base_url="", title=""):
        """
        Extracts clean main document content (headings, paragraphs, lists, tables, links)
        without outer wrapper containers, inline <style> blocks, layout tables,
        search forms, site chrome, or duplicate page titles.
        """
        if not raw_html or not raw_html.strip():
            return ""

        pre_clean = str(raw_html).replace("\r\n", "\n").replace("\r", "\n")
        pre_clean = re.sub(r'<!--.*?-->', '', pre_clean, flags=re.DOTALL)
        pre_clean = re.sub(
            r'<(script|style|noscript|iframe|object|embed|applet|frame|frameset|svg|head|title)\b[^>]*>.*?</\1>',
            '', pre_clean, flags=re.DOTALL | re.IGNORECASE
        )
        pre_clean = re.sub(r'<(meta|link|base)\b[^>]*\/?>', '', pre_clean, flags=re.IGNORECASE)

        soup = BeautifulSoup(pre_clean, "html.parser")

        # 1. Remove semantic non-content tags (<nav>, <footer>, <aside>) and site-chrome <header>
        for tag in soup.find_all(["nav", "footer", "aside"]):
            tag.decompose()
        for hdr in soup.find_all("header"):
            if not hdr.find_parent(["main", "article"]):
                if not hdr.find(class_=re.compile(r'entry-title|post-title|page-title|article-title', re.I)):
                    hdr.decompose()

        # 2. Remove chrome, sidebars, hidden elements, breadcrumbs, and calendar/pager widgets
        chrome_keywords = (
            "navbar", "nav-", "main-menu", "menu-container", "topbar", "top-bar",
            "site-header", "headercontrol", "menucontrol", "footer", "footerrcontrol",
            "sidebar", "side-bar", "widget-area", "quick-links", "quicklinks",
            "social", "follow-us", "share-bar", "cookie", "modal", "popup",
            "back-to-top", "scroll-top", "scroll-to-top", "scrollup", "totop", "topbtn",
            "floating", "breadcrumb", "comments", "comment-respond", "related-posts",
            "radpicker", "radcalendar", "calendar", "rctable", "rcmaintable",
            "rctitle", "rctitlebar", "datepicker", "rgpager", "pagination", "pager"
        )
        widget_id_keywords = (
            "calendar", "datepicker", "radpicker", "datefrom", "dateto",
            "headercontrol", "menucontrol", "footerrcontrol", "backtotop", "scrolltop"
        )
        widget_cls_keywords = (
            "radpicker", "radcalendar", "calendar", "rctable", "rcmaintable",
            "rctitle", "rctitlebar", "datepicker", "rgpager"
        )

        for el in list(soup.find_all(True)):
            if not getattr(el, "attrs", None) or el.parent is None:
                continue
            if el.name in ("html", "body"):
                continue

            cls_val = el.get("class", [])
            cls = (" ".join(cls_val) if isinstance(cls_val, list) else str(cls_val)).lower()
            el_id = str(el.get("id", "")).lower()
            role = str(el.get("role", "")).lower()
            style = str(el.get("style", "")).lower().replace(" ", "")
            aria_hidden = str(el.get("aria-hidden", "")).lower()

            is_primary = bool(re.match(r'^(?:homepagecontentcontrol|content_?control\w*|main_?content\w*|contentplaceholder\w*)$', el_id, re.I))
            is_widget_id = bool(el_id and any(wk in el_id for wk in widget_id_keywords))
            is_widget_cls = bool(cls and any(wc in cls for wc in widget_cls_keywords))

            if is_primary and not is_widget_id and not is_widget_cls:
                continue

            has_protected = bool(el.find(["main", "article"]) or el.find(id=re.compile(r'^HomepagecontentControl$', re.I)))
            if has_protected and not is_widget_id and not is_widget_cls:
                continue

            if role in ("navigation", "banner", "contentinfo", "complementary", "search"):
                el.decompose()
                continue
            if aria_hidden == "true" or "display:none" in style or "visibility:hidden" in style:
                el.decompose()
                continue
            if is_widget_id:
                el.decompose()
                continue
            if cls:
                cls_cleaned = re.sub(r'\b(?:no|with|without|has|left|right)[-_](?:sidebar|header|footer)\b', '', cls, flags=re.I)
                cls_cleaned = re.sub(r'\bsubheader\w*\b', '', cls_cleaned, flags=re.I)
                matched = False
                for ck in chrome_keywords:
                    if ck in cls_cleaned:
                        if ck in ("footer", "header", "sidebar", "navbar", "menu-container") or len(self.extractor._clean_whitespace(el.get_text(" ", strip=True))) < 1500:
                            matched = True
                            break
                if matched:
                    el.decompose()
                    continue

        # 3. Dynamically select main content container
        content_root = self._select_main_content_node(soup)
        if not content_root:
            return ""

        # 4. Strip search-form rows/divs, interactive controls, and boilerplate artifacts
        for tr in list(content_root.find_all("tr")):
            if tr.parent is None or tr.find("table"):
                continue
            if tr.find(["input", "select", "textarea", "button"]):
                tr_txt = self.extractor._clean_whitespace(tr.get_text(" ", strip=True))
                has_doc_link = any(
                    (a.get("href") or "").strip()
                    and not (a.get("href") or "").strip().startswith("#")
                    and not (a.get("href") or "").strip().lower().startswith("javascript:")
                    and len(self.extractor._clean_whitespace(a.get_text(" ", strip=True))) >= 25
                    for a in tr.find_all("a", href=True)
                )
                if not has_doc_link and len(tr_txt) < 1200:
                    tr.decompose()

        for div in list(content_root.find_all("div")):
            if div.parent is None or div.find(["table", "p", "ul", "ol", "h1", "h2", "h3"]):
                continue
            if div.find(["input", "select", "textarea", "button"]):
                div_txt = self.extractor._clean_whitespace(div.get_text(" ", strip=True))
                has_doc_link = any(
                    (a.get("href") or "").strip()
                    and not (a.get("href") or "").strip().startswith("#")
                    and not (a.get("href") or "").strip().lower().startswith("javascript:")
                    and len(self.extractor._clean_whitespace(a.get_text(" ", strip=True))) >= 25
                    for a in div.find_all("a", href=True)
                )
                if not has_doc_link and len(div_txt) < 500:
                    div.decompose()

        for fs in list(content_root.find_all("fieldset")):
            fs.unwrap()

        for ctrl in list(content_root.find_all(["input", "select", "option", "textarea", "button", "datalist"])):
            ctrl.decompose()

        for lbl in list(content_root.find_all("label")):
            if lbl.find(["table", "ul", "ol", "p", "div", "h1", "h2", "h3", "h4"]):
                lbl.unwrap()
            elif len(self.extractor._clean_whitespace(lbl.get_text(" ", strip=True))) <= 120:
                lbl.decompose()
            else:
                lbl.unwrap()

        for form in list(content_root.find_all("form")):
            if not getattr(form, "attrs", None):
                continue
            f_id = str(form.get("id", "")).lower()
            f_name = str(form.get("name", "")).lower()
            is_aspnet = bool(re.match(r'^(?:form1|aspnetform)$', f_id) or re.match(r'^(?:form1|aspnetform)$', f_name))
            f_len = len(self.extractor._clean_whitespace(form.get_text(" ", strip=True)))
            has_content = bool(form.find("table") or len(form.find_all("p")) >= 2 or len(form.find_all("li")) >= 2 or f_len >= 150)
            if is_aspnet or has_content:
                form.unwrap()
            else:
                form.decompose()

        artifact_re = re.compile(
            r'^(?:notification\s*/\s*circular\s*search|notification\s+search|circular\s+search|'
            r'advance[d]?\s+search|open\s+the\s+calendar\s+popup\.?|'
            r'total\s+search\s+found\s*:\s*\d+(?:\s+you\s+are\s+viewing\s+page.*)?|'
            r'you\s+are\s+viewing\s+page\s+\d+\s+of\s+\d+|home\s*(?:\|\s*)?back|'
            r'date\s+from|date\s+to|from\s+date|to\s+date|select|please\s+select|'
            r'search\s+for\s*:.*|section\s*/\s*rule\s*number(?:\s+content)?)$',
            re.I
        )
        for node in list(content_root.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "tr", "div", "p", "span"])):
            if node.parent is None:
                continue
            if node.name == "tr" and node.find("table"):
                continue
            if node.name == "div" and (node.find("table") or node.find("p")):
                continue
            txt = self.extractor._clean_whitespace(node.get_text(" ", strip=True))
            if txt and artifact_re.match(txt):
                node.decompose()

        for a in list(content_root.find_all("a")):
            href = str(a.get("href", "")).strip().lower()
            a_cls = " ".join(a.get("class", [])).lower() if isinstance(a.get("class"), list) else str(a.get("class", "")).lower()
            a_id = str(a.get("id", "")).lower()
            if href == "#top" or "back-to-top" in a_cls or "scroll" in a_cls or "topbtn" in a_id:
                a.decompose()

        # 5. Unwrap outer ASP.NET layout tables (nested tables or single-cell block-content shells)
        for _ in range(10):
            changed = False
            for tbl in list(content_root.find_all("table")):
                if tbl.parent is None:
                    continue
                has_nested = bool(tbl.find("table"))
                is_single_cell_shell = False
                if not has_nested:
                    has_header = bool(tbl.find(["thead", "th", "caption"]))
                    if not has_header:
                        non_empty_trs = [
                            tr for tr in tbl.find_all("tr", recursive=False) or tbl.find_all("tr")
                            if self.extractor._clean_whitespace(tr.get_text(" ", strip=True)) or tr.find("img")
                        ]
                        if len(non_empty_trs) <= 1:
                            cells_cnt = len(non_empty_trs[0].find_all(["td", "th"], recursive=False)) if non_empty_trs else 0
                            has_block = bool(tbl.find(["h1", "h2", "h3", "h4", "p", "ul", "ol", "section", "article", "div"]))
                            if cells_cnt <= 1 and (has_block or len(non_empty_trs) == 0):
                                is_single_cell_shell = True
                if has_nested or is_single_cell_shell:
                    for sec in list(tbl.find_all(["tbody", "thead", "tfoot"], recursive=False)):
                        sec.unwrap()
                    for tr in list(tbl.find_all("tr", recursive=False)):
                        for cell in list(tr.find_all(["td", "th"], recursive=False)):
                            cell.name = "div"
                            cell.attrs = {}
                        tr.unwrap()
                    tbl.unwrap()
                    changed = True
                    break
            if not changed:
                break

        # 6. Remove empty rows, empty thead/tbody/tfoot, and empty tables
        for tr in list(content_root.find_all("tr")):
            if tr.parent is not None and not self.extractor._clean_whitespace(tr.get_text(" ", strip=True)) and not tr.find(["img", "a"]):
                tr.decompose()
        for sec in list(content_root.find_all(["thead", "tbody", "tfoot"])):
            if sec.parent is not None and not self.extractor._clean_whitespace(sec.get_text(" ", strip=True)) and not sec.find(["img", "a"]):
                sec.decompose()
        for tbl in list(content_root.find_all("table")):
            if tbl.parent is not None and not self.extractor._clean_whitespace(tbl.get_text(" ", strip=True)) and not tbl.find(["img", "a"]):
                tbl.decompose()

        # 7. Remove duplicate leading title/heading(s) matching the resolved post title
        norm_title = re.sub(r'[^a-z0-9]+', ' ', (title or "").lower()).strip()
        if norm_title:
            for heading in list(content_root.find_all(["h1", "h2", "h3", "strong", "b"])):
                if heading.parent is None or heading.find("table"):
                    continue
                parent_tbl = heading.find_parent("table")
                if parent_tbl and len(parent_tbl.find_all("tr")) >= 3:
                    break
                h_text = self.extractor._clean_whitespace(heading.get_text(" ", strip=True))
                h_norm = re.sub(r'[^a-z0-9]+', ' ', h_text.lower()).strip()
                if not h_norm:
                    continue
                if heading.name in ("strong", "b"):
                    h_id = str(heading.get("id", "")).lower()
                    p_norm = re.sub(r'[^a-z0-9]+', ' ', self.extractor._clean_whitespace(heading.parent.get_text(" ", strip=True)).lower()).strip() if heading.parent else ""
                    if "headtext" not in h_id and p_norm != h_norm:
                        continue
                if h_norm == norm_title:
                    heading.decompose()
                    continue
                break

        leading_headings = content_root.find_all(["h1", "h2"])
        if len(leading_headings) >= 2:
            t1 = re.sub(r'\s+', ' ', self.extractor._clean_whitespace(leading_headings[0].get_text(" ", strip=True)).lower()).strip()
            t2 = re.sub(r'\s+', ' ', self.extractor._clean_whitespace(leading_headings[1].get_text(" ", strip=True)).lower()).strip()
            if t1 and t1 == t2 and not leading_headings[0].find("table"):
                leading_headings[0].decompose()

        # 8. Sanitize tags and attributes into clean semantic HTML (no outer container/style wrappers)
        allowed_tags = {
            "h1", "h2", "h3", "h4", "h5", "h6",
            "p", "div", "span", "section", "article",
            "ul", "ol", "li", "dl", "dt", "dd",
            "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col",
            "a", "strong", "b", "em", "i", "u", "s", "sub", "sup", "br", "hr",
            "blockquote", "pre", "code", "img", "figure", "figcaption"
        }

        for tag in list(content_root.find_all(True)):
            if tag.parent is None:
                continue
            if tag.name not in allowed_tags:
                tag.unwrap()
                continue
            if tag.name == "a":
                href = self._resolve_safe_abs_url(tag.get("href", ""), base_url, allow_data_image=False)
                if not href:
                    tag.name = "span"
                    tag.attrs = {}
                    continue
                new_attrs = {"href": href}
                if not href.startswith("#"):
                    new_attrs["target"] = "_blank"
                    new_attrs["rel"] = "noopener noreferrer"
                if tag.get("title"):
                    new_attrs["title"] = str(tag.get("title")).strip()
                tag.attrs = new_attrs
            elif tag.name == "img":
                src = self._resolve_safe_abs_url(tag.get("src") or tag.get("data-src") or "", base_url, allow_data_image=True)
                w = str(tag.get("width", "")).strip()
                h = str(tag.get("height", "")).strip()
                is_tiny = (w.isdigit() and 0 < int(w) <= 3) or (h.isdigit() and 0 < int(h) <= 3)
                if not src or is_tiny or re.search(r'(?:spacer|blank\.gif|pixel\.gif|1x1)', src, re.I):
                    tag.decompose()
                    continue
                new_attrs = {"src": src, "loading": "lazy"}
                if tag.get("alt"):
                    new_attrs["alt"] = str(tag.get("alt")).strip()
                tag.attrs = new_attrs
            elif tag.name in ("td", "th"):
                new_attrs = {}
                for span_attr in ("colspan", "rowspan"):
                    val = str(tag.get(span_attr, "")).strip()
                    if val.isdigit() and 1 < int(val) <= 50:
                        new_attrs[span_attr] = val
                align = str(tag.get("align", "")).strip().lower()
                if align in ("left", "center", "right", "justify"):
                    new_attrs["align"] = align
                scope = str(tag.get("scope", "")).strip().lower()
                if tag.name == "th" and scope in ("col", "row", "colgroup", "rowgroup"):
                    new_attrs["scope"] = scope
                tag.attrs = new_attrs
            else:
                tag.attrs = {}

        # Unwrap the root container tag if it's a div/body/section wrapper
        if content_root.name in ("div", "body", "section", "article"):
            # Work inside a clean wrapper so we can unwrap redundant plain divs cleanly
            wrapper_soup = BeautifulSoup("<div></div>", "html.parser")
            root_div = wrapper_soup.div
            for ch in list(content_root.contents):
                root_div.append(ch)
        else:
            wrapper_soup = BeautifulSoup("<div></div>", "html.parser")
            root_div = wrapper_soup.div
            root_div.append(content_root)

        block_tags = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "blockquote", "pre", "div", "section", "article", "hr", "figure", "figcaption", "dl"}
        for _ in range(6):
            for el in list(root_div.find_all(["p", "div", "span", "section", "article", "strong", "b", "table"])):
                if el.parent is None:
                    continue
                if not self.extractor._clean_whitespace(el.get_text(" ", strip=True)) and not el.find("img"):
                    el.decompose()
            for div_el in list(root_div.find_all("div")):
                if div_el.parent is None or div_el.attrs:
                    continue
                has_text_child = False
                elem_children = []
                all_block = True
                for ch in div_el.contents:
                    if isinstance(ch, str):
                        if ch.strip():
                            has_text_child = True
                            all_block = False
                    elif getattr(ch, "name", None):
                        elem_children.append(ch)
                        if ch.name not in block_tags:
                            all_block = False
                if (not has_text_child and len(elem_children) <= 1) or all_block:
                    div_el.unwrap()

        inner_html = "".join(str(ch) for ch in root_div.contents).strip()
        final_text = self.extractor._clean_whitespace(re.sub(r'<[^>]+>', ' ', inner_html))
        has_images = "<img" in inner_html.lower()

        text_without_empty = re.sub(
            r'\b(?:no\s+records?\s+(?:found|available|to\s+display)|no\s+data\s+(?:found|available)|'
            r'no\s+results?\s+found|0\s+results?|coming\s+soon|under\s+construction|page\s+not\s+found|'
            r'page\s+name|circular/notification\s+(?:number|date)|sr\.?\s*no\.?|particulars|actions?)\b',
            ' ', final_text, flags=re.I
        )
        text_without_empty = re.sub(r'[\s\.\-:;|]+', ' ', text_without_empty).strip()
        has_empty_phrase = bool(re.search(
            r'\b(?:no\s+records?\s+(?:found|available|to\s+display)|no\s+data\s+(?:found|available)|'
            r'no\s+results?\s+found|0\s+results?|coming\s+soon|under\s+construction|page\s+not\s+found)\b',
            final_text, flags=re.I
        ))
        is_pure_empty_notice = (not has_images and has_empty_phrase and len(text_without_empty) < 30)

        if is_pure_empty_notice or (not final_text and not has_images):
            return ""

        return inner_html

    def _extract_summary(self, html_content, max_len=300):
        """Extracts clean text summary from HTML content."""
        if not html_content:
            return ""
        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text(separator=" ", strip=True)
        if len(text) > max_len:
            return text[:max_len].rsplit(' ', 1)[0] + "..."
        return text

    def _extract_notification_number(self, title, html_content):
        """Attempts to extract circular/notification number using regex pattern matching."""
        combined = f"{title} {html_content[:500]}"
        patterns = [
            r'(?:notification|circular|bulletin|act|rule)\s*(?:no\.?|number|#)?\s*([a-zA-Z0-9/\-_]{3,25})',
            r'\b(\d{1,4}/\d{2,4})\b',
            r'\b([A-Z]{2,5}-\d{2,6})\b'
        ]
        for pattern in patterns:
            match = re.search(pattern, combined, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        return "N/A"

    def find_existing_wp_post(self, item):
        """
        Queries remote WordPress REST API to check if this knowledge entry has already been posted.
        Checks by matching:
        1. acf.source_url or source_url field
        2. acf.notification_number field
        3. Post title / slug
        Returns remote WordPress post ID (int) if found, otherwise None.
        """
        if not self.is_configured():
            return None

        source_url = (item.get("source_url") or "").strip()
        title = (item.get("title") or "").strip()
        notif_num = (item.get("notification_number") or "").strip()

        search_terms = []

        # 1. Search term: Notification Number (if present & valid)
        if notif_num and notif_num.upper() not in ["N/A", "NONE", ""]:
            search_terms.append(notif_num)

        # 2. Search term: Title snippet
        if title:
            search_terms.append(title[:60])

        # 3. Search term: Source URL
        if source_url:
            search_terms.append(source_url)

        tested_ids = set()

        for term in search_terms:
            if not term:
                continue
            try:
                url = f"{self.base_url}/wp-json/wp/v2/{self.post_type}"
                params = {"search": term, "per_page": 20}
                resp = self.session.get(url, params=params, timeout=self.timeout)
                if resp.status_code == 200:
                    posts = resp.json()
                    if isinstance(posts, list):
                        for post in posts:
                            p_id = post.get("id")
                            if not p_id or p_id in tested_ids:
                                continue
                            tested_ids.add(p_id)

                            p_acf = post.get("acf") or {}
                            p_title_obj = post.get("title") or {}
                            p_title = p_title_obj.get("rendered", "") if isinstance(p_title_obj, dict) else str(p_title_obj)

                            clean_p_title = BeautifulSoup(p_title, "html.parser").get_text().strip()

                            # Match 1: source_url in ACF fields
                            wp_src = (p_acf.get("source_url") or "").strip()
                            if source_url and wp_src and (wp_src == source_url or wp_src.rstrip('/') == source_url.rstrip('/')):
                                logger.info(f"Duplicate Check: Found existing remote WP Post ID {p_id} matching source_url '{source_url}'")
                                return p_id

                            # Match 2: notification_number in ACF fields
                            wp_notif = (p_acf.get("notification_number") or "").strip()
                            if notif_num and wp_notif and notif_num.upper() not in ["N/A", "NONE", ""] and wp_notif.upper() not in ["N/A", "NONE", ""]:
                                if notif_num.lower() == wp_notif.lower():
                                    logger.info(f"Duplicate Check: Found existing remote WP Post ID {p_id} matching notification_number '{notif_num}'")
                                    return p_id

                            # Match 3: Title comparison
                            if title and clean_p_title:
                                norm_local = re.sub(r'\s+', ' ', title.lower().strip())
                                norm_remote = re.sub(r'\s+', ' ', clean_p_title.lower().strip())
                                if norm_local == norm_remote or (len(norm_local) > 15 and norm_local in norm_remote):
                                    logger.info(f"Duplicate Check: Found existing remote WP Post ID {p_id} matching title '{title[:40]}'")
                                    return p_id
            except Exception as e:
                logger.warning(f"Error querying WP REST API for duplicate check term '{term}': {e}")

        return None

    def delete_wp_post(self, wp_post_id, force_delete=False):
        """Moves an existing WordPress knowledge_bank post to Trash (or deletes permanently if force_delete=True)."""
        if not self.is_configured() or not wp_post_id:
            return {"success": False, "error": "WordPress not configured or missing wp_post_id"}

        url = f"{self.base_url}/wp-json/wp/v2/{self.post_type}/{int(wp_post_id)}"
        params = {"force": "true"} if force_delete else {}
        try:
            resp = self.session.delete(url, params=params, timeout=self.timeout)
            if resp.status_code in [200, 202, 410]:
                logger.info(f"{'Permanently deleted' if force_delete else 'Trashed'} WP Post ID {wp_post_id}")
                return {"success": True, "wp_post_id": int(wp_post_id)}
            if resp.status_code == 404:
                logger.info(f"WP Post ID {wp_post_id} already absent (404) on WordPress.")
                return {"success": True, "wp_post_id": int(wp_post_id), "already_missing": True}
            err_msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
            logger.warning(f"Failed deleting WP Post ID {wp_post_id}: {err_msg}")
            return {"success": False, "error": err_msg}
        except Exception as e:
            logger.error(f"Exception deleting WP Post ID {wp_post_id}: {e}")
            return {"success": False, "error": str(e)}

    def sync_item(self, item):
        """Syncs or updates a single knowledge entry to the remote WordPress ACF Post Type."""
        if item.get("has_data") == 0 or item.get("sync_status") == "SKIPPED_EMPTY":
            return {"success": False, "kb_id": item.get("id"), "skipped": True, "error": "Skipped empty item"}

        wp_post_id = item.get("wp_post_id")

        # Step 0: Pre-check duplicate check against WordPress REST API if wp_post_id is not set locally
        if not wp_post_id:
            existing_wp_id = self.find_existing_wp_post(item)
            if existing_wp_id:
                wp_post_id = existing_wp_id
                # Link existing WP Post ID to local DB record
                self.db.update_wp_sync_status(item["id"], existing_wp_id)
                logger.info(f"Matched existing WP Post ID {existing_wp_id} for KB Item #{item['id']}. Preventing duplicate creation, updating existing post.")

        if wp_post_id:
            post_url = f"{self.base_url}/wp-json/wp/v2/{self.post_type}/{wp_post_id}"
        else:
            post_url = f"{self.base_url}/wp-json/wp/v2/{self.post_type}"

        # Determine remote PDF attachment URL
        attachment_url = ""
        attachments = item.get("attachments", [])
        if attachments:
            att = attachments[0]
            local_path = att.get("local_storage_path", "")
            file_name = att.get("file_name", "attachment.pdf")
            
            # 1. Try uploading local PDF to WP Media Library
            remote_media_url = self.upload_pdf_attachment(local_path, file_name)
            if remote_media_url:
                attachment_url = remote_media_url
            else:
                # 2. Fallback to original scraped file URL
                attachment_url = att.get("file_url", "")

        raw_html = item.get("full_html_content", "")
        source_url = item.get("source_url", "")
        title = self.resolve_clean_title(item.get("title", ""), raw_html, source_url)
        collected_date = str(item.get("collected_date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        category = item.get("authority_category", "Acts")
        
        # Extract clean main document HTML (no outer wrapper, styles, layout tables, chrome, or duplicate title)
        cleaned_html = self.clean_and_extract_html_content(raw_html, source_url, title=title)
        plain_cleaned = self.extractor._clean_whitespace(re.sub(r'<[^>]+>', ' ', cleaned_html))
        if not plain_cleaned and "<img" not in cleaned_html.lower() and not attachment_url:
            return {"success": False, "kb_id": item.get("id"), "skipped": True, "error": "Skipped empty item"}

        summary = self._extract_summary(cleaned_html or raw_html)
        notif_num = self._extract_notification_number(title, raw_html)

        # Build ACF Fields Payload according to 8 created ACF fields
        acf_payload = {
            "authority": item.get("source_name", "SCA & Associates"),
            "category": category,
            "notification_number": notif_num,
            "published_date": collected_date.split(" ")[0] if " " in collected_date else collected_date,
            "attachment_url": attachment_url,
            "source_url": source_url,
            "summary": summary,
            "collected_date": collected_date
        }

        wp_payload = {
            "title": title,
            "content": cleaned_html,
            "status": "publish",  # Publish post directly
            "acf": acf_payload
        }

        try:
            resp = self.session.post(post_url, json=wp_payload, timeout=self.timeout)
            if resp.status_code in [200, 201]:
                res_data = resp.json()
                res_wp_post_id = res_data.get("id", wp_post_id)
                
                # Update local DB record with WP Post ID, timestamp, and content fingerprint
                self.db.update_wp_sync_status(item["id"], res_wp_post_id, content_hash=item.get("content_hash"))
                logger.info(f"Successfully {'updated' if wp_post_id else 'published'} WP Post ID {res_wp_post_id} for KB Item #{item['id']} ('{title[:40]}')")
                return {"success": True, "kb_id": item["id"], "wp_post_id": res_wp_post_id}
            else:
                err_msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
                self.db.set_wp_sync_error(item["id"], err_msg)
                logger.error(f"Failed WP REST sync for KB Item #{item['id']}: {err_msg}")
                return {"success": False, "kb_id": item["id"], "error": err_msg}
        except Exception as e:
            err_msg = str(e)
            self.db.set_wp_sync_error(item["id"], err_msg)
            logger.error(f"Exception during WP sync for KB Item #{item['id']}: {e}")
            return {"success": False, "kb_id": item["id"], "error": err_msg}

    def sync_batch(self, limit=25, force=False, item_id=None):
        """Fetches and syncs a batch of items from local database to WordPress."""
        items = self.db.get_knowledge_items_for_sync(limit=limit, force=force, item_id=item_id)
        if not items:
            logger.info("No items found to sync in local database.")
            return {"synced_count": 0, "failed_count": 0, "total_pending": 0, "details": []}

        synced_count = 0
        failed_count = 0
        results = []

        logger.info(f"Starting WP REST sync batch for {len(items)} items...")
        for item in items:
            res = self.sync_item(item)
            results.append(res)
            if res.get("success"):
                synced_count += 1
            else:
                failed_count += 1

        # Count remaining unsynced items
        remaining = len(self.db.get_knowledge_items_for_sync(limit=1, force=False))
        return {
            "synced_count": synced_count,
            "failed_count": failed_count,
            "total_pending": remaining,
            "details": results
        }

if __name__ == "__main__":
    import sys
    import json
    logging.basicConfig(level=logging.INFO)
    engine = WordPressSyncEngine()
    if "--test" in sys.argv:
        print(json.dumps(engine.test_connection()))
    else:
        limit = 25
        force = False
        item_id = None
        for arg in sys.argv:
            if arg.startswith("--limit="):
                try:
                    limit = int(arg.split("=")[1])
                except ValueError:
                    pass
            elif arg in ["--force", "--all"]:
                force = True
            elif arg.startswith("--id="):
                try:
                    item_id = int(arg.split("=")[1])
                except ValueError:
                    pass

        res = engine.sync_batch(limit=limit, force=force, item_id=item_id)
        print(json.dumps(res))
