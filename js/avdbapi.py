# -*- coding: utf-8 -*-
# AVDBAPI（avdbapi.com）自建源 v1
# API: https://avdbapi.com/api.php/provide/vod?ac=detail&pg=N&t=TID&wd=KW
# 分类 8 类（Censored/Uncensored/Uncensored Leaked/Amateur/Chinese AV/Hentai/English subtitle/Avdbapi SUB Team）
# 字段：name/movie_code/poster_url/year/quality/time/actor/director/country/description/type_name
# 播放：episodes.server_data 里的 link_embed（playrandom.click/play/index/{slug}）

import html as html_lib
import json
import re
import ssl
from urllib.parse import quote
from urllib.request import Request, urlopen

API = "https://avdbapi.com/api.php/provide/vod"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
UA_ANDROID = ("Mozilla/5.0 (Linux; Android 16; PKM110 Build/BP2A.250605.015) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.7204.179 Mobile Safari/537.36")

DEF_CATS = [
    {"type_id": "1", "type_name": "Censored"},
    {"type_id": "2", "type_name": "Uncensored"},
    {"type_id": "3", "type_name": "Uncensored Leaked"},
    {"type_id": "4", "type_name": "Amateur"},
    {"type_id": "5", "type_name": "Chinese AV"},
    {"type_id": "6", "type_name": "Hentai"},
    {"type_id": "7", "type_name": "English subtitle"},
    {"type_id": "8", "type_name": "Avdbapi SUB Team"},
]

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass


class Spider(BaseSpider):
    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass
        self._ctx = None
        self._cats = None

    def getName(self):
        return "AVDBAPI"

    def init(self, extend=""):
        self._ctx = None

    def _ssl_ctx(self):
        if self._ctx is None:
            try:
                c = ssl.create_default_context()
                c.check_hostname = False
                c.verify_mode = ssl.CERT_NONE
                self._ctx = c
            except Exception:
                self._ctx = None
        return self._ctx

    def _get(self, url, timeout=25):
        hd = {"User-Agent": UA, "Accept": "application/json,text/plain,*/*",
              "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
              "Referer": "https://avdbapi.com/"}
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl_ctx()
            resp = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
            body = resp.read()
            try:
                resp.close()
            except Exception:
                pass
            return body.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _api(self, query):
        t = self._get(API + "?" + query)
        if not t:
            return {}
        try:
            j = json.loads(t)
        except Exception:
            return {}
        return j if isinstance(j, dict) else {}

    def _classes(self):
        if self._cats:
            return self._cats
        j = self._api("ac=list&pg=1")
        cats = []
        for c in (j.get("class") or []):
            if not isinstance(c, dict):
                continue
            tid = str(c.get("type_id") or "").strip()
            nm = str(c.get("type_name") or tid).strip()
            if tid:
                cats.append({"type_id": tid, "type_name": nm})
        self._cats = cats or DEF_CATS
        return self._cats

    def _cards(self, j):
        out = []
        for it in (j.get("list") or []):
            if not isinstance(it, dict):
                continue
            vid = str(it.get("id") or "").strip()
            if not vid:
                continue
            name = str(it.get("name") or "").strip()
            code = str(it.get("movie_code") or "").strip()
            if code and code not in name:
                name = (code + " " + name).strip()
            pic = str(it.get("poster_url") or it.get("thumb_url") or "").strip()
            marks = []
            for x in (str(it.get("time") or "").strip(),
                      str(it.get("quality") or "").strip(),
                      str(it.get("type_name") or "").strip()):
                if x and x not in marks:
                    marks.append(x)
            out.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic,
                "vod_remarks": " · ".join(marks),
                "type_name": str(it.get("type_name") or "").strip(),
                "vod_year": str(it.get("year") or "").strip(),
            })
        return out

    @staticmethod
    def _page(j, p):
        try:
            pg = int(j.get("page") or p)
        except Exception:
            pg = p
        try:
            pc = int(j.get("pagecount") or 0)
        except Exception:
            pc = 0
        if pc < 1:
            pc = 1
        try:
            total = int(j.get("total") or 0)
        except Exception:
            total = 0
        return pg, pc, total

    def homeContent(self, filter=None):
        cats = self._classes()
        j = self._api("ac=detail&pg=1")
        return {"class": cats, "filters": {}, "list": self._cards(j)}

    def homeVideoContent(self):
        return {"list": self._cards(self._api("ac=detail&pg=1"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        t = str(tid or "").strip()
        try:
            p = int(pg)
        except Exception:
            p = 1
        q = "ac=detail&pg=%d" % p
        if t:
            q += "&t=" + quote(t)
        j = self._api(q)
        lst = self._cards(j)
        pg2, pc, total = self._page(j, p)
        return {"list": lst, "page": pg2, "pagecount": pc,
                "limit": len(lst), "total": total}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        try:
            p = int(pg)
        except Exception:
            p = 1
        q = "ac=detail&wd=" + quote(kw)
        if p > 1:
            q += "&pg=%d" % p
        j = self._api(q)
        lst = self._cards(j)
        pg2, pc, total = self._page(j, p)
        return {"list": lst, "page": pg2, "pagecount": pc,
                "limit": len(lst), "total": total}

    @staticmethod
    def _join(v):
        if isinstance(v, list):
            return " / ".join([str(x).strip() for x in v if str(x).strip()])
        return str(v or "").strip()

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        if not vid:
            return {"list": []}
        j = self._api("ac=detail&ids=" + quote(vid))
        arr = j.get("list") or []
        if not arr or not isinstance(arr[0], dict):
            return {"list": [], "msg": "无数据：" + vid}
        it = arr[0]

        name = str(it.get("name") or "").strip()
        code = str(it.get("movie_code") or "").strip()
        if code and code not in name:
            name = (code + " " + name).strip()
        pic = str(it.get("poster_url") or it.get("thumb_url") or "").strip()
        year = str(it.get("year") or "").strip()
        quality = str(it.get("quality") or "").strip()
        dur = str(it.get("time") or "").strip()
        tname = str(it.get("type_name") or "").strip()
        actor = self._join(it.get("actor"))
        director = self._join(it.get("director"))
        area = self._join(it.get("country"))
        content = str(it.get("description") or "").strip()

        marks = []
        for x in (dur, quality, tname):
            if x and x not in marks:
                marks.append(x)
        remark = " · ".join(marks)

        eps_obj = it.get("episodes") if isinstance(it.get("episodes"), dict) else {}
        from_name = str(eps_obj.get("server_name") or "在线播放").strip() or "在线播放"
        from_name = re.sub(r"\s+", " ", from_name.replace("$", " ").replace("#", " ")).strip() or "在线播放"
        sd = eps_obj.get("server_data")
        eps = []
        if isinstance(sd, dict):
            items = list(sd.items())
        elif isinstance(sd, list):
            items = []
            for x2 in sd:
                if isinstance(x2, dict):
                    items.append((str(x2.get("name") or x2.get("episode") or ""), x2))
        else:
            items = []
        for k, v in items:
            if not isinstance(v, dict):
                continue
            u = str(v.get("link_embed") or "").strip()
            if not u.startswith("http"):
                continue
            nm = str(k or "").strip().replace("$", " ").replace("#", " ") or "正片"
            eps.append(nm + "$" + u.replace("$", "%24").replace("#", "%23"))
        play_url = "#".join(eps)

        return {"list": [{
            "vod_id": vid,
            "vod_name": name or vid,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": tname,
            "vod_year": year,
            "vod_area": area,
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": content,
            "vod_play_from": from_name,
            "vod_play_url": play_url,
        }]}

    def _fetch(self, url, headers, opener=None, timeout=20):
        import urllib.error as _ue
        import urllib.request as _ur
        from urllib.parse import urljoin, urlsplit
        cur = url
        hd = dict(headers or {})
        ref = hd.pop("Referer", "") or ""
        for _ in range(6):
            if ref:
                hd["Referer"] = ref
            req = _ur.Request(cur, headers=hd)
            try:
                if opener is not None:
                    resp = opener.open(req, timeout=timeout)
                else:
                    ctx = self._ssl_ctx()
                    resp = _ur.urlopen(req, timeout=timeout, context=ctx) if ctx else _ur.urlopen(req, timeout=timeout)
            except _ue.HTTPError as e:
                code = e.code
                loc = e.headers.get("Location") if e.headers else ""
                try:
                    e.read()
                except Exception:
                    pass
                if code in (301, 302, 303, 307, 308) and loc:
                    old = cur
                    cur = urljoin(cur, loc)
                    sp0 = urlsplit(old)
                    ref = sp0.scheme + "://" + sp0.netloc + "/"
                    continue
                return cur, ""
            except Exception:
                return cur, ""
            raw = resp.read()
            final = cur
            try:
                resp.close()
            except Exception:
                pass
            return final, raw.decode("utf-8", "ignore")
        return cur, ""

    def _ua(self):
        try:
            v = str(self.net.getUserAgent() or "").strip()
            if v:
                return v
        except Exception:
            pass
        return UA_ANDROID

    def _hd(self, r, name):
        hd = r.get("headers") if isinstance(r, dict) else None
        if isinstance(hd, dict):
            for k in hd:
                if str(k).lower() == name:
                    return str(hd.get(k) or "")
        return ""

    def _net_get(self, url, headers):
        try:
            opt = {"method": "GET", "headers": dict(headers), "redirect": 0,
                   "timeout": 20000, "callTimeout": 25000, "cookie": True}
            r = self.net.req(url, opt)
            return r if isinstance(r, dict) else None
        except Exception as e:
            self._err = type(e).__name__ + ":" + str(e)[:50]
            return None

    def _net_follow(self, url, headers):
        from urllib.parse import urljoin as _uj, urlsplit as _us
        cur = url
        hd = dict(headers)
        ref = str(hd.pop("Referer", "") or "")
        for _ in range(6):
            if ref:
                hd["Referer"] = ref
            r = self._net_get(cur, hd)
            if r is None:
                return cur, ""
            if r.get("error"):
                self._err = str(r.get("error"))[:70]
                return cur, ""
            try:
                code = int(r.get("code") or 0)
            except Exception:
                code = 0
            content = r.get("content")
            if isinstance(content, bytes):
                content = content.decode("utf-8", "ignore")
            content = str(content or "")
            if code in (301, 302, 303, 307, 308):
                loc = self._hd(r, "location")
                if loc:
                    old = cur
                    cur = _uj(cur, loc)
                    sp0 = _us(old)
                    ref = sp0.scheme + "://" + sp0.netloc + "/"
                    continue
            return cur, content
        return cur, ""

    def playerContent(self, flag, id, vipFlags=None):
        import urllib.request as _ur
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        u = u.strip()
        ua = self._ua()
        hd0 = {"User-Agent": ua, "Referer": "https://avdbapi.com/"}
        if not u.startswith("http"):
            return {"parse": 1, "jx": 0, "playUrl": "", "url": u, "header": hd0}
        op = None
        try:
            import http.cookiejar
            import urllib.request as _ur2
            cj = http.cookiejar.CookieJar()
            hs = [_ur2.HTTPCookieProcessor(cj)]
            class _NR(_ur2.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None
            hs.append(_NR())
            ctx = self._ssl_ctx()
            if ctx:
                hs.append(_ur2.HTTPSHandler(context=ctx))
            op = _ur2.build_opener(*hs)
        except Exception:
            op = None
        acc = "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"
        ch = {"sec-ch-ua": chr(39) + chr(34) + "Not)A;Brand" + chr(34) + ";v=" + chr(34) + "8" + chr(34) + ", " + chr(34) + "Chromium" + chr(34) + ";v=" + chr(34) + "138" + chr(34) + ", " + chr(34) + "Android WebView" + chr(34) + ";v=" + chr(34) + "138" + chr(34) + chr(39),
              "sec-ch-ua-mobile": "?1",
              "sec-ch-ua-platform": chr(39) + chr(34) + "Android" + chr(34) + chr(39),
              "Upgrade-Insecure-Requests": "1"}
        base = {"User-Agent": ua, "Accept": acc,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Referer": "https://avdbapi.com/"}
        attempts = [
            dict(base, **ch, **{"Sec-Fetch-Dest": "iframe", "Sec-Fetch-Mode": "navigate",
                                "Sec-Fetch-Site": "cross-site"}),
            dict(base, **ch),
            dict(base),
        ]
        has_net = hasattr(self, "net")
        page = ""
        final = u
        diag = ""
        saw_cf = False
        for hd in attempts:
            f2 = u
            p2 = ""
            if has_net:
                f2, p2 = self._net_follow(u, hd)
            if not p2:
                f2b, p2b = self._fetch(u, hd, op)
                if p2b:
                    f2, p2 = f2b, p2b
            if p2 and ("Just a moment" in p2 or "cf-chl" in p2 or "challenge-platform" in p2 or "__cf_chl" in p2):
                saw_cf = True
            if p2 and "helvid.com" in p2 and "/login" not in f2:
                final, page = f2, p2
                break
            d2 = "%s len=%d %s" % (str(f2)[-36:], len(p2 or ""),
                                   re.sub(r"\s+", " ", (p2 or ""))[:50])
            if getattr(self, "_err", ""):
                d2 += " err=" + str(self._err)[:44]
                self._err = ""
            jm = re.search(r"https?://[A-Za-z0-9._-]+playfree\.(?:cyou|sbs)\S+", p2 or "")
            if jm:
                j2 = html_lib.unescape(jm.group(0))
                j2 = j2.replace(chr(92) + "/", "/")
                j2 = j2.strip(chr(34) + chr(39) + chr(92) + ",;")
                hd3 = {"User-Agent": ua, "Accept": acc,
                       "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                       "Referer": "https://playrandom.click/"}
                f3, p3 = self._net_follow(j2, hd3) if has_net else (j2, "")
                if not p3:
                    f3, p3 = self._fetch(j2, hd3, op)
                if p3 and "helvid.com" in p3:
                    final, page = f3, p3
                    break
                d2 += " next=%s len=%d" % (str(f3)[-30:], len(p3 or ""))
            diag = d2
        if not page:
            if saw_cf:
                slug = u.rstrip("/").split("/")[-1].split("?")[0]
                det = "https://avdbapi.com/detail/%s/" % slug
                return {"parse": 1, "jx": 0, "playUrl": "", "url": det,
                        "header": {"User-Agent": ua},
                        "msg": "站点人机验证：已用内置浏览器打开详情页，点播放按钮通过验证"}
            return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                    "header": hd0, "msg": "embed 页未返回播放数据 【" + diag + "】"}
        urls = []
        for mm in re.finditer(r"https?://helvid\.com/\S+", page):
            x1 = html_lib.unescape(mm.group(0)).split()[0].strip(chr(34) + chr(39) + ")<>;,")
            if x1 and x1 not in urls:
                urls.append(x1)
        pick = [x2 for x2 in urls if "/m/" in x2] or urls
        if not pick:
            return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                    "header": hd0, "msg": "未解析到 helvid 流地址 len=%d" % len(page)}
        from urllib.parse import urlsplit as _usp
        sp = _usp(final)
        ref_origin = sp.scheme + "://" + sp.netloc + "/"
        return {"parse": 0, "jx": 0, "playUrl": "", "url": pick[0],
                "header": {"User-Agent": ua, "Referer": ref_origin}}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u
