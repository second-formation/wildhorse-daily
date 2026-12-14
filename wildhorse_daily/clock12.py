"""Times on the pages in 12 hour form (9:30am, 4:00pm), at the user's word 2026-12-13 20:18. The page's own data and code keep 24 hour times;
only what is read is changed."""
import re

TIME = re.compile(r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?!\s?[ap]m)(?![\d:])")
SKIP = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>|<[^>]+>)", re.S | re.I)


def h12(m):
    h, mm = int(m.group(1)), m.group(2)
    return f"{h % 12 or 12}:{mm}{'am' if h < 12 else 'pm'}"


def text(s):
    """Every time in plain text or markdown."""
    return TIME.sub(h12, s)


def html(page):
    """Every time in a page's visible text; tags, attributes, scripts and styles are left as they are."""
    parts = SKIP.split(page)
    return "".join(p if SKIP.fullmatch(p) else TIME.sub(h12, p) for p in parts)


# the same rule for text the page's script writes after it loads
JS = r"""function tw(s) { return String(s).replace(/(^|[^\d:.])([01]?\d|2[0-3]):([0-5]\d)(?!\s?[ap]m)(?![\d:])/g, function (m, pre, h, mm) { h = Number(h); return pre + ((h % 12) || 12) + ':' + mm + (h < 12 ? 'am' : 'pm'); }); }
  (function () {
    var busy = false;
    function fix(n) {
      if (n.nodeType === 3) { var p = n.parentNode; if (p && /^(SCRIPT|STYLE|TEXTAREA)$/.test(p.nodeName)) return; var v = tw(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
      else if (n.nodeType === 1 && !/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.nodeName)) { for (var c = n.firstChild; c; c = c.nextSibling) fix(c); }
    }
    new MutationObserver(function (ms) { if (busy) return; busy = true; ms.forEach(function (m) { if (m.type === 'characterData') fix(m.target); else Array.prototype.forEach.call(m.addedNodes, fix); }); busy = false; })
      .observe(document.documentElement, {subtree: true, childList: true, characterData: true});
    if (document.body) fix(document.body);
  })();"""
