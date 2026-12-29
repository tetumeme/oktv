# -*- coding: utf-8 -*-
"""MissAV (missav.ws) 自建源 v1 — 纯标准库实现，带 Cloudflare 验证流程。

站点整站挂 Cloudflare Managed Challenge（cf-mitigated: challenge，turnstile av0/rch）。
处理方式：
  1) 所有请求走 App 的 self.net：cookie=True 带上 WebView 共享 Cookie（cf_clearance），
     UA 用 self.net.getUserAgent() —— cf_clearance 绑定 UA + 出口 IP，三处必须一致：
     网页验证用的 WebView UA、HTTP 请求 UA、parse WebView 的 UA 都取同一个值。
  2) 列表被 CF 拦时返回一张「过 CF 验证」卡片（action=verify）：
     点击 → action() 回 {"web":{"url":"…/cn/new","cookie":[{"keys":["cf_clearance"]}]}}
     App 用内嵌 WebView 打开该页，验证通过、cf_clearance 出现后自动关窗，
     再刷新列表即可（cookie 直接走共享 CookieManager）。
  3) 详情页能取到：从页面打包 JS（eval(function(p,a,c,k,e,d)…)）解出 surrit m3u8，
     再解析 master playlist 出多画质；取不到（被 CF 拦）时 playerContent 回
     parse:1 + 详情页 URL，交给 App 的 ParseWebView（会弹 CF 验证并嗅探 m3u8）。

DOM 依据 2026-10-13 的 missav.ws 页面快照：
  列表   div.thumbnail.group → a.text-secondary[href/文本] 标题、img[data-src] 封面（fourhoi）、
         span.absolute.bottom-1.right-1 时长；分页 #price-currency 文本 "/ 2000"
  详情   og:title / og:image / og:video:duration(秒) / og:video:release_date /
         div.text-secondary 行（发行日期/番号/标题/女优/类型/发行商/导演/标籤）/
         div.text-secondary.break-all 简介 / 磁力表 a[href^=magnet:]
"""

import hashlib
import hmac
import html as html_lib
import json
import re
import time
import uuid
from urllib.error import HTTPError
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

HOST = "https://missav.ws"
# 主站整站挂 CF（HTTP 抓不动），用带前缀 class 的同内容镜像站绕过：
#   missav.media / missav.mrst.one（missav.fans 302 到 mrst.one），页面结构一样，类名前缀不同。
HOSTS = ["https://missav.media", "https://missav.mrst.one", "https://missav.ws"]
UA_FALLBACK = ("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")

# 站内搜索后端的 Recombee（missav.ws 前端同款公开 token，不需要 CF 验证）
RE_HOST = "client-rapi-missav.recombee.com"
RE_DB = "missav-default"
RE_TOKEN = "Ikkg568nlM51RHvldlPvc2GzZPE9R4XGzaH9Qj4zK9npbbbTly1gj9K4mgRn0QlV"

CATS = [
    ("new", "最近更新"),
    ("release", "新作上市"),
    ("chinese-subtitle", "中文字幕"),
    ("uncensored-leak", "无码流出"),
    ("today-hot", "今日热门"),
    ("weekly-hot", "本周热门"),
    ("monthly-hot", "本月热门"),
    ("madou", "麻豆传媒"),
    ("siro", "SIRO"),
    ("luxu", "LUXU"),
    ("gana", "GANA"),
    ("maan", "PRESTIGE PREMIUM"),
    ("scute", "S-CUTE"),
    ("ara", "ARA"),
    ("fc2", "FC2"),
    ("heyzo", "HEYZO"),
    ("tokyohot", "东京热"),
    ("1pondo", "一本道"),
    ("caribbeancom", "Caribbeancom"),
    ("caribbeancompr", "Caribbeancompr"),
    ("10musume", "10musume"),
    ("pacopacomama", "pacopacomama"),
    ("gachinco", "Gachinco"),
    ("xxxav", "XXX-AV"),
    ("marriedslash", "人妻斩"),
    ("naughty4610", "顽皮 4610"),
    ("naughty0930", "顽皮 0930"),
    ("twav", "TWAV"),
    ("furuke", "Furuke"),
]

FILTERS = [
    {"key": "filters", "name": "过滤", "init": "",
     "value": [{"n": "所有", "v": ""}, {"n": "单人作品", "v": "individual"},
               {"n": "多人作品", "v": "multiple"}, {"n": "中文字幕", "v": "chinese-subtitle"}]},
    {"key": "sort", "name": "排序", "init": "released_at",
     "value": [{"n": "发行日期", "v": "released_at"}, {"n": "最近更新", "v": "published_at"},
               {"n": "收藏数", "v": "saved"}, {"n": "今日浏览数", "v": "today_views"},
               {"n": "本周浏览数", "v": "weekly_views"}, {"n": "本月浏览数", "v": "monthly_views"},
               {"n": "总浏览数", "v": "views"}]},
]

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass


class Spider(BaseSpider):

    host = HOSTS[0]

    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass
        self.host = HOSTS[0]

    def getName(self):
        return "MissAV"

    def init(self, extend=""):
        self.host = HOSTS[0]
        self._probe_cache = None

    # ---------- 基础工具 ----------

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    @staticmethod
    def _attr(tag, name):
        m = re.search(r'\b%s="([^"]*)"' % re.escape(name), tag or "")
        if m:
            return html_lib.unescape(m.group(1)).strip()
        m = re.search(r"\b%s='([^']*)'" % re.escape(name), tag or "")
        return html_lib.unescape(m.group(1)).strip() if m else ""

    def _ua(self):
        """与 App WebView 的 UA 保持一致（cf_clearance 绑定 UA）。"""
        net = getattr(self, "net", None)
        if net is not None:
            try:
                ua = net.getUserAgent()
                if ua:
                    return ua
            except Exception:
                pass
        return UA_FALLBACK

    def _cookie(self, url):
        net = getattr(self, "net", None)
        if net is None:
            return ""
        try:
            return str(net.getCookie(url) or "")
        except Exception:
            return ""

    def _probe(self):
        """自查：系统 DNS 把 missav.ws 解成什么 IP，Python 侧 TLS 能否握手（结果缓存）。"""
        if getattr(self, "_probe_cache", None) is not None:
            return self._probe_cache
        ip, tls = "?", "?"
        try:
            import socket
            ip = socket.gethostbyname("missav.ws")
        except Exception as e:
            ip = "E:" + type(e).__name__[:10]
        try:
            import socket
            import ssl
            ctx = ssl.create_default_context()
            raw = socket.create_connection(("missav.ws", 443), timeout=6)
            sock = ctx.wrap_socket(raw, server_hostname="missav.ws")
            tls = str(sock.version() or "ok")[:8]
            sock.close()
        except Exception as e:
            tls = "X:" + type(e).__name__[:12]
        self._probe_cache = (ip, tls)
        return self._probe_cache

    def _diag(self, code, url):
        """CF/异常时塞进卡片副标题的短诊断（要短，UI 一行只显示 ~35 字）。"""
        ck = self._cookie(url)
        ip, tls = self._probe()
        return "c=%s %s t=%s ck=%d" % (code, getattr(self, "_last_path", "net"), tls, len(ck))

    def _hd(self, referer=None):
        return {
            "User-Agent": self._ua(),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": referer or (self.host + "/"),
        }

    def _req_once(self, net, url, hd):
        self._last_err = ""
        r = net.req(url, {"headers": hd, "cookie": True, "timeout": 20000})
        if isinstance(r, dict):
            e = str(r.get("error") or "")
            if e:
                self._last_err = e
        return r

    def _get(self, url, referer=None):
        """返回 (http_code, text)。
        先走 self.net（App 的 OkHttp，带 WebView cookie）；OkHttp 失败（如 SSL 握手被断）时
        退化到 Python 自己的 urllib（Chaquopy 的 socket/ssl，另一套 TLS 栈），照样带 WebView cookie。"""
        hd = self._hd(referer)
        self._last_err = ""
        self._last_path = "net"
        ck = self._cookie(url)
        net = getattr(self, "net", None)
        if net is not None:
            try:
                if ck:
                    hd["Cookie"] = ck
                r = self._req_once(net, url, hd)
                # Invalid request options 多半是显式 Cookie 头里有非法字符，去掉显式头再试
                if "Invalid request" in self._last_err and "Cookie" in hd:
                    hd.pop("Cookie", None)
                    r = self._req_once(net, url, hd)
                if "SSL" in self._last_err:
                    r = self._req_once(net, url, hd)
                if isinstance(r, dict):
                    try:
                        code = int(r.get("code") or 0)
                    except Exception:
                        code = 0
                    content = r.get("content")
                    if isinstance(content, (bytes, bytearray)):
                        content = bytes(content).decode("utf-8", "ignore")
                    content = str(content or "")
                    if code or content:
                        return code, content
            except Exception as e:
                self._last_err = str(e)[:60]
        self._last_path = "python"
        if ck:
            hd["Cookie"] = ck
        try:
            req = Request(url, headers=hd)
            with urlopen(req, timeout=20) as r:
                return r.status, r.read().decode("utf-8", "ignore")
        except HTTPError as e:
            try:
                return e.code, e.read().decode("utf-8", "ignore")
            except Exception:
                return e.code, ""
        except Exception as e:
            if not self._last_err:
                self._last_err = "py:" + type(e).__name__
            return 0, ""

    def _fetch(self, path):
        """按 host 顺序抓页面（path 以 / 开头）：被 CF 拦或请求失败就换下一个镜像。"""
        order = [self.host] + [h for h in HOSTS if h != self.host]
        last = (0, "")
        for h in order:
            code, text = self._get(h + path)
            if not self._blocked(code, text):
                self.host = h
                return code, text
            last = (code, text)
        return last

    @staticmethod
    def _blocked(code, text):
        """判断是不是 Cloudflare 挑战页（cf-mitigated: challenge / 挑战 HTML）。"""
        t = str(text or "")
        low = t.lower()
        if "thumbnail" in low and "text-secondary" in low:
            return False
        if code in (403, 503):
            return True
        if not low.strip():
            return True
        return any(k in low for k in ("just a moment", "cf_chl_opt", "cf-browser-verification",
                                      "正在进行安全验证", "challenge-platform", "请稍候"))

    def _verify_card(self, why=""):
        return {
            "vod_id": "cf-verify",
            "vod_name": "⚠ 点此过 CF 验证（MissAV）",
            "vod_pic": "",
            "vod_remarks": why or "完成网页验证后回来刷新",
            "action": "verify",
            "style": {"type": "list"},
        }

    # ---------- CF 验证（卡片 action） ----------

    def action(self, action):
        act = str(action or "").strip()
        if act == "verify":
            return {"web": {
                "url": self.host + "/cn/new",
                "mode": "view",
                "cookie": [{"keys": ["cf_clearance"]}],
            }}
        return {}

    # ---------- 列表解析 ----------

    _CARD = re.compile(r'<div[^>]*class="[^"]*\bthumbnail\b[^"]*"[^>]*>')

    @staticmethod
    def _slug(href):
        u = str(href or "").split("?")[0].split("#")[0].rstrip("/")
        return u.rsplit("/", 1)[-1]

    @staticmethod
    def _hq(pic):
        u = str(pic or "").strip()
        if u.startswith("//"):
            u = "https:" + u
        # 列表给的是 cover-t.jpg 缩略图，详情 og:image 是 cover-n.jpg 原图
        return u.replace("-t.jpg", "-n.jpg") if "-t.jpg" in u else u

    def _cards(self, h):
        hs = str(h or "")
        marks = [m.start() for m in self._CARD.finditer(hs)]
        cards, seen = [], set()
        for i, s in enumerate(marks):
            e = marks[i + 1] if i + 1 < len(marks) else len(hs)
            chunk = hs[s:e]
            a = re.search(r'<a\b[^>]*class="[^"]*text-secondary[^"]*"[^>]*>', chunk)
            if not a:
                a = re.search(r'<a\b[^>]*href="[^"]*/(?:cn|en|ja)/[^"]*"[^>]*>', chunk)
            if not a:
                continue
            tag = a.group(0)
            href = self._attr(tag, "href")
            slug = self._slug(href)
            if not slug or slug in seen:
                continue
            mm = re.search(r"([\s\S]*?)</a>", chunk[a.end():])
            title = self._clean(mm.group(1)) if mm else ""
            if not title:
                title = self._clean(self._attr(tag, "alt"))
            if not title:
                im = re.search(r"<img[^>]*alt=\"([^\"]+)\"", chunk)
                title = self._clean(im.group(1)) if im else slug.upper()
            img = re.search(r"<img[^>]*>", chunk)
            pic = ""
            if img:
                pic = self._attr(img.group(0), "data-src") or self._attr(img.group(0), "src")
            if pic.startswith("data:"):
                pic = ""
            dur = ""
            dm = re.search(r'<span[^>]*class="[^"]*bottom-1[^"]*right-1[^"]*"[^>]*>([^<]+)</span>',
                           chunk)
            if dm:
                dur = self._clean(dm.group(1))
            seen.add(slug)
            cards.append({"vod_id": slug, "vod_name": title, "vod_pic": self._hq(pic),
                          "vod_remarks": dur})
        return cards

    @staticmethod
    def _pagecount(h):
        m = re.search(r'id="[^"]*price-currency"[^>]*>\s*/?\s*(\d+)', str(h or ""))
        return int(m.group(1)) if m else 0

    # ---------- 入口 ----------

    def homeContent(self, filter):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CATS]
        filters = {tid: FILTERS for tid, _ in CATS}
        result = {"class": classes, "filters": filters, "list": []}
        code, h = self._fetch("/cn/new")
        if self._blocked(code, h):
            result["list"] = [self._verify_card(
                self._diag(code, self.host + "/cn/new"))]
            return result
        cards = self._cards(h)
        if not cards:
            result["list"] = [self._verify_card(
                "empty " + self._diag(code, self.host + "/cn/new"))]
            return result
        result["list"] = cards
        return result

    def _cat_url(self, tid, page, extend):
        url = "/cn/%s?page=%d" % (tid, page)
        ext = extend if isinstance(extend, dict) else {}
        f = str(ext.get("filters") or "").strip()
        s = str(ext.get("sort") or "").strip()
        if f:
            url += "&filters=" + quote(f, safe="")
        if s:
            url += "&sort=" + quote(s, safe="")
        return url

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        tid = str(tid or "new").strip()
        url = self._cat_url(tid, page, extend)
        code, h = self._fetch(url)
        if self._blocked(code, h):
            return {"list": [self._verify_card(self._diag(code, self.host + url))],
                    "page": page, "pagecount": page, "limit": 1, "total": 1}
        cards = self._cards(h)
        pc = max(self._pagecount(h), page)
        return {"list": cards, "page": page, "pagecount": pc,
                "limit": len(cards) or 12, "total": pc * (len(cards) or 12)}

    def _recombee_search(self, kw, count=60):
        """站内搜索后端 Recombee：不带 cookie 也能用，CF 没过时兜底搜索。
        签名 = HMAC-SHA1(token, "/missav-default/search/users/{uid}/items/?frontend_timestamp=ts")。"""
        try:
            ts = int(time.time())
            uid = "anon_" + uuid.uuid4().hex[:16]
            path = "/search/users/%s/items/" % quote(uid, safe="")
            unsigned = "/%s%s" % (RE_DB, path)
            unsigned += ("&" if "?" in unsigned else "?") + "frontend_timestamp=%d" % ts
            sig = hmac.new(RE_TOKEN.encode("utf-8"), unsigned.encode("utf-8"),
                           hashlib.sha1).hexdigest()
            url = "https://%s%s&frontend_sign=%s" % (RE_HOST, unsigned, sig)
            body = {"searchQuery": kw, "count": count, "cascadeCreate": True,
                    "returnProperties": True}
            code, text = self._post_json(url, body)
            if not text:
                return []
            data = json.loads(text)
            out = []
            for it in (data.get("recomms") or []):
                sid = str(it.get("id") or "").strip()
                if not sid:
                    continue
                v = it.get("values") or {}
                title = v.get("title_cn") or v.get("title") or ""
                name = ("%s %s" % (sid.upper(), title)).strip()
                dur = self._fmt_dur(v.get("duration"))
                marks = []
                if dur:
                    marks.append(dur)
                if v.get("has_chinese_subtitle"):
                    marks.append("中文字幕")
                out.append({
                    "vod_id": sid,
                    "vod_name": name,
                    "vod_pic": "https://fourhoi.com/%s/cover-n.jpg" % sid,
                    "vod_remarks": " · ".join(marks),
                })
            return out
        except Exception:
            return []

    def _post_json(self, url, body):
        text = json.dumps(body, ensure_ascii=False)
        hd = {"User-Agent": self._ua(), "Accept": "application/json",
              "Content-Type": "application/json", "Origin": HOST, "Referer": HOST + "/"}
        net = getattr(self, "net", None)
        if net is not None:
            try:
                r = net.req(url, {"method": "POST", "postType": "json", "body": text,
                                  "headers": hd, "timeout": 15000})
                if isinstance(r, dict):
                    content = r.get("content")
                    if isinstance(content, (bytes, bytearray)):
                        content = bytes(content).decode("utf-8", "ignore")
                    return int(r.get("code") or 0), str(content or "")
            except Exception:
                pass
        try:
            req = Request(url, data=text.encode("utf-8"), headers=hd)
            with urlopen(req, timeout=15) as r:
                return r.status, r.read().decode("utf-8", "ignore")
        except Exception:
            return 0, ""

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        url = "/cn/search/%s?page=%d" % (quote(kw, safe=""), page)
        code, h = self._fetch(url)
        if self._blocked(code, h):
            cards = self._recombee_search(kw) if page == 1 else []
            if cards:
                return {"list": cards, "page": 1, "pagecount": 1, "limit": len(cards)}
            return {"list": [self._verify_card(self._diag(code, self.host + url))],
                    "page": page, "pagecount": page}
        cards = self._cards(h)
        pc = self._pagecount(h) or (page + 1 if len(cards) >= 12 else page)
        return {"list": cards, "page": page, "pagecount": max(pc, page),
                "limit": len(cards) or 12}

    # ---------- 详情 ----------

    @staticmethod
    def _og(h, prop):
        for pat in (r'<meta[^>]+(?:property|name)="%s"[^>]*content="([^"]*)"',
                    r'<meta[^>]+content="([^"]*)"[^>]*(?:property|name)="%s"'):
            m = re.search(pat % re.escape(prop), h or "")
            if m:
                return html_lib.unescape(m.group(1)).strip()
        return ""

    @staticmethod
    def _fmt_dur(sec):
        try:
            n = int(str(sec).strip())
        except Exception:
            return ""
        if n <= 0:
            return ""
        hh, mm, ss = n // 3600, (n % 3600) // 60, n % 60
        return "%d:%02d:%02d" % (hh, mm, ss) if hh else "%d:%02d" % (mm, ss)

    def _rows(self, h):
        rows = {}
        for m in re.finditer(r'<div[^>]*class="[^"]*\btext-secondary\b[^"]*"[^>]*>\s*<span>([^<]+?)</span>([\s\S]*?)</div>',
                             h or ""):
            key = self._clean(m.group(1)).rstrip(":：")
            vh = m.group(2)
            links = [x for x in (self._clean(t) for t in
                                 re.findall(r"<a\b[^>]*>([\s\S]*?)</a>", vh)) if x]
            rows.setdefault(key, {"text": self._clean(vh), "links": links})
        return rows

    @staticmethod
    def _desc(h):
        m = re.search(r'class="[^"]*text-secondary[^"]*break-all[^"]*"[^>]*>([\s\S]*?)</div>', h or "")
        return Spider._clean(m.group(1)) if m else ""

    def _magnets(self, h):
        out, seen = [], set()
        for m in re.finditer(r"<tr[^>]*>([\s\S]{0,4000}?)</tr>", str(h or "")):
            row = m.group(1)
            hm = re.search(r'href="(magnet:[^"]+)"', row)
            if not hm:
                continue
            link = html_lib.unescape(hm.group(1)).strip()
            if link in seen:
                continue
            seen.add(link)
            label = ""
            am = re.search(r'<a\b[^>]*href="magnet:[^"]*"[^>]*>([\s\S]*?)</a>', row)
            if am:
                label = self._clean(am.group(1))
            sz = re.search(r'font-mono">\s*([^<]*?(?:GB|MB|KB))\s*<', row)
            if sz:
                label = (label + " " + sz.group(1).strip()).strip()
            out.append((label, link))
        return out

    # ---------- 打包 JS / m3u8 ----------

    @staticmethod
    def _idx_token(idx, radix):
        """Dean Edwards packer 里 e(c)：余数 >35 用 chr(r+29)，否则 base36。"""
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"
        out = ""
        while True:
            r = idx % radix
            out = (digits[r] if r <= 35 else chr(r + 29)) + out
            idx //= radix
            if idx == 0:
                return out

    @classmethod
    def _unpack_packer(cls, html):
        """拆 eval(function(p,a,c,k,e,d)…)：按 k 表替换回原文（radix 取 packer 里的 a）。"""
        out = []
        regex = re.compile(r"eval\s*\(\s*function\s*\(\s*p\s*,\s*a\s*,\s*c\s*,\s*k\s*,\s*e\s*,\s*d\s*\)"
                           r"[\s\S]+?\}\s*\(\s*'([\s\S]+?)'\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*'([\s\S]+?)'"
                           r"\s*\.\s*split", re.I)
        for m in regex.finditer(html or ""):
            try:
                p = m.group(1).replace("\\'", "'")
                radix = int(m.group(2))
                count = int(m.group(3))
                k = m.group(4).split("|")
                for idx in range(count - 1, -1, -1):
                    if idx < len(k) and k[idx]:
                        p = re.sub(r"\b" + re.escape(cls._idx_token(idx, radix)) + r"\b",
                                   lambda _m, w=k[idx]: w, p)
                out.append(p)
            except Exception:
                pass
        return "\n".join(out)

    _SURRIT_RE = re.compile(r"https?://[\w.-]*surrit\.[^\"'\\\s]+/[a-f0-9\-]+/[^\"'\s]*\.m3u8", re.I)

    def _m3u8(self, h):
        """从详情页（含打包 JS）找 surrit m3u8（镜像主机带前缀，如 c-surrit.mrstcdn.store）。"""
        src = str(h or "")
        chunks = [src]
        if "eval(" in src:
            chunks.append(self._unpack_packer(src).replace("\\/", "/"))
        for chunk in chunks:
            c = chunk.replace("\\/", "/")
            m = self._SURRIT_RE.search(c)
            if m:
                return m.group(0)
            m = re.search(r"https?://([\w.-]*surrit\.[^/\"'\s]+)/([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-"
                          r"[a-f0-9]{4}-[a-f0-9]{12})", c, re.I)
            if m:
                return "https://%s/%s/playlist.m3u8" % (m.group(1), m.group(2))
            m = re.search(r"([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})", c, re.I)
            if m and "surrit" in c.lower():
                host = "c-surrit.mrstcdn.store" if "mrstcdn" in c.lower() else "surrit.com"
                return "https://%s/%s/playlist.m3u8" % (host, m.group(1))
        return ""

    def _variants(self, m3u8, header):
        """解析 master m3u8 → 多画质（按分辨率降序）。"""
        _, body = self._get(m3u8, referer=self.host + "/")
        if "#EXT-X-STREAM-INF" not in body:
            return []
        out, lines = [], body.splitlines()
        for i, line in enumerate(lines):
            if "#EXT-X-STREAM-INF" not in line or i + 1 >= len(lines):
                continue
            path = lines[i + 1].strip()
            if not path or path.startswith("#"):
                continue
            url = urljoin(m3u8, path)
            m = re.search(r"RESOLUTION=\d+x(\d+)", line, re.I)
            hgt = int(m.group(1)) if m else 0
            out.append((hgt, ("%dP" % hgt) if hgt else "AUTO", url))
        out.sort(reverse=True)
        seen, vals = set(), []
        for _, name, url in out:
            if url in seen:
                continue
            seen.add(url)
            vals.append({"n": name, "v": url})
        return vals

    def detailContent(self, ids):
        slug = str(ids[0] if ids else "").strip().strip("/")
        if slug.startswith("http"):
            slug = self._slug(slug)
        if not slug:
            return {"list": []}
        url = "/cn/" + slug
        code, h = self._fetch(url)
        if self._blocked(code, h):
            # 详情页也被 CF 拦：给最小卡片，播放时走 parse:1 让 App 弹 CF 验证并嗅探
            return {"list": [{
                "vod_id": slug, "vod_name": slug.upper(), "vod_pic": "",
                "vod_remarks": "需过CF验证",
                "vod_play_from": "在线播放",
                "vod_play_url": "正片$page:" + slug,
            }]}
        rows = self._rows(h)
        name = self._og(h, "og:title") or slug.upper()
        pic = self._hq(self._og(h, "og:image"))
        dur = self._fmt_dur(self._og(h, "og:video:duration"))
        date = self._og(h, "og:video:release_date")
        year = date[:4] if len(date) >= 4 and date[:4].isdigit() else ""
        genres = rows.get("类型", {}).get("links") or []
        actors = rows.get("女优", {}).get("links") or []
        dirs = rows.get("导演", {}).get("links") or []
        makers = rows.get("发行商", {}).get("links") or []
        tags = rows.get("标籤", {}).get("links") or []
        code_no = rows.get("番号", {}).get("text") or ""
        remark = " · ".join([x for x in (dur, " / ".join(genres[:3])) if x])

        froms, groups = [], []
        m3 = self._m3u8(h)
        froms.append("在线播放")
        groups.append("正片$" + (("direct:" + m3) if m3 else ("page:" + slug)))
        mags = self._magnets(h)
        if mags:
            eps = []
            for i, (label, link) in enumerate(mags):
                nm = ("磁力%d %s" % (i + 1, label)).replace("$", " ").replace("#", " ").strip()
                eps.append(nm + "$" + link.replace("$", "%24").replace("#", "%23"))
            froms.append("磁力播放")
            groups.append("#".join(eps))

        content = self._desc(h)
        extra = []
        if code_no:
            extra.append("番号: " + code_no)
        if date:
            extra.append("发行日期: " + date)
        if makers:
            extra.append("发行商: " + " / ".join(makers))
        if tags:
            extra.append("标签: " + " / ".join(tags))
        if extra:
            content = (content + "\n\n" if content else "") + "\n".join(extra)

        return {"list": [{
            "vod_id": slug,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": genres[0] if genres else "",
            "vod_year": year,
            "vod_actor": " / ".join(actors),
            "vod_director": " / ".join(dirs + makers),
            "vod_content": content,
            "vod_play_from": "$$$".join(froms),
            "vod_play_url": "$$$".join(groups),
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "").strip()
        header = {"User-Agent": self._ua(), "Referer": self.host + "/"}
        if u.startswith("page:"):
            return {"parse": 1, "jx": 0, "playUrl": "",
                    "url": self.host + "/cn/" + u[5:], "header": header}
        if u.startswith("direct:"):
            m3 = u[7:]
            vals = self._variants(m3, header)
            if vals:
                return {"parse": 0, "jx": 0, "playUrl": "",
                        "url": {"values": vals, "position": 0}, "header": header}
            return {"parse": 0, "jx": 0, "playUrl": "", "url": m3, "header": header}
        if u.startswith("magnet:") or u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u, "header": header}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u, "header": header}

    def isVideoFormat(self, url):
        v = str(url or "").lower()
        return ".m3u8" in v or ".mp4" in v

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
