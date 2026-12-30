"""Check outbound navigation independently of the report and guide generators."""
from html.parser import HTMLParser


ABOUT_URLS = (
    "https://v.douyin.com/qH25jNK0HKI/",
    "https://xhslink.cn/o/6Ish4od7oTT",
    "https://b23.tv/fo5fN1e",
    "https://m.tb.cn/h.jBC700f?tk=hkoY6IOUwZl",
)


class LinkAudit(HTMLParser):
    """Only the four fixed links after the footer may leave the document."""

    def __init__(self):
        super().__init__()
        self._page = self._after_footer = self._in_about = False
        self._sections = 0
        self._links = []
        self._errors = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "html":
            self._page = True
        if tag == "section" and props.get("class") == "nikki-about":
            self._sections += 1
            self._in_about = self._after_footer
        if self._in_about and tag == "a":
            self._links.append(props)
            if len(attrs) != len(props):
                self._errors.append("Duplicate link attribute")
        elif "href" in props and (tag != "a" or not (props["href"] or "").startswith("#")):
            self._errors.append(f"Unexpected href outside About: {props['href']}")
        elif "target" in props or "rel" in props:
            self._errors.append("Unexpected target or rel outside About")

    def handle_endtag(self, tag):
        if tag == "footer":
            self._after_footer = True
        if tag == "section":
            self._in_about = False

    def link_errors(self):
        errors = self._errors.copy()
        if self._page or self._sections:
            expected = [dict(href=url, target="_blank", rel="noopener noreferrer") for url in ABOUT_URLS]
            if self._sections != 1 or self._links != expected:
                errors.append(f"Expected one About section and four safe links, got {self._sections}, {self._links}")
        return errors


def link_errors(page):
    audit = LinkAudit()
    audit.feed(page)
    audit.close()
    return audit.link_errors()
