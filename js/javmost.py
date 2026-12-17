# -*- coding: utf-8 -*-
"""JavMost (www.javmost.ws) 自建源 v1 — 纯标准库实现。

解析要点（2026-12-17 实测；参考 GitHub lailai0001/mira-cat 的 nodejs javmost.js）：
  列表：/（最新，与 /category/all/ 同页）、/category/{all|censor|uncensor}/、
        题材 /category/{Genre}/、系列 /code/{CODE}/、热门 /topview|topdaily|topweek|topmonth/，
        翻页 /page/N/（热门是 /{slug}/all/page/N/）；搜索 /search/{kw}/page/N/；
        标签 /tag/{TAG}/ 只有第 1 页（第 2 页起 410）。
  卡片：<a href="https://www.javmost.ws/{CODE}/" alt="CODE"> 里 <img data-src="…/{CODE}.jpg">。
  详情：<script type="application/ld+json"> 的 VideoObject（name/description/thumbnailUrl/
        uploadDate），页面没有时长、演员、题材元数据。
  播放三步：
    1) 详情页里的 YWRzMQo/YWRzNA/YWRzMg/YWRzNQ/YWRzNg 是 select_part 用的参数，
       POST /ri3123o235r/（必须带 X-Requested-With: XMLHttpRequest）→ data[0] 是 embed 地址；
    2) embed 页（dooplayer.com/mostplayer.com 系）必须带 Sec-Fetch-Dest: iframe，否则 204；
       页内 meta 有 x-embed-token/x-embed-api/x-embed-et/x-embed-sig，
       POST {api}/{token}（X-Embed-Auth: 1 + ET + SIG，body {"ref": origin}）→ {ok,url} 直链；
    3) 解不出直链时降级返回 parse:1 交给 App 嗅探 embed 页，再降级嗅探详情页。
  直链若为 master m3u8，会解析 #EXT-X-STREAM-INF 成多画质（最高档排第一 + position 0）。
"""

import html as html_lib
import json
import re
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

HOST = "https://www.javmost.ws"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
REFERER = HOST + "/"

_CAT_RAW = (
    "latest|最新,all|全部,censor|有码,uncensor|无码,search:REDUCING|无码流出,"
    "topview|小时热门,topdaily|日热门,topweek|周热门,topmonth|月热门,"
    "genre:Big Tits|巨乳,genre:Creampie|中出,genre:Married Woman|人妻,"
    "genre:School Girls|学生,genre:Slender|苗条,genre:Solowork|独角戏,"
    "genre:Squirting|潮吹,genre:Amateur|素人,genre:Drama|剧情,genre:Cowgirl|女上位,"
    "code:SNIS|SNIS系列,code:IPZ|IPZ系列,code:JUX|JUX系列,code:ABP|ABP系列,"
    "code:SSNI|SSNI系列,code:MIDE|MIDE系列,code:WANZ|WANZ系列,code:STAR|STAR系列,"
    "code:HEYZO|HEYZO系列,code:JUC|JUC系列,code:JUFD|JUFD系列,code:LUXU|LUXU系列,"
    "code:EBOD|EBOD系列,code:RBD|RBD系列"
)
CATEGORIES = []
for _p in _CAT_RAW.split(","):
    _kv = _p.split("|")
    CATEGORIES.append({"type_id": _kv[0], "type_name": _kv[1]})

_SKIP = frozenset([
    "allcategory", "allcode", "alldirector", "allmaker",
    "topview", "topdaily", "topweek", "topweeknew", "topmonth",
    "pornstar", "toppornstar", "votepornstar", "newpornstar",
    "category", "tag", "code", "search", "page", "404",
])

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
        self.host = HOST

    def getName(self):
        return "JavMost"

    def init(self, extend=""):
        self.host = HOST

    # ---------- 基础工具 ----------

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    @staticmethod
    def _fixpic(u):
        u = str(u or "").strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return HOST + u
        return u

    def _req(self, url, data=None, headers=None, timeout=25):
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "Referer": REFERER,
        }
        if headers:
            hd.update(headers)
        body = None
        if data is not None:
            body = data.encode("utf-8") if isinstance(data, str) else data
        try:
            with urlopen(Request(url, data=body, headers=hd), timeout=timeout) as r:
                raw = r.read()
            return raw.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _get(self, url, headers=None):
        return self._req(url, headers=headers)

    def _post(self, url, body, headers=None):
        return self._req(url, data=body, headers=headers, timeout=30)

    # ---------- 列表 ----------

    def _cards(self, h):
        out = []
        seen = set()
        for m in re.finditer(r'<a\s[^>]*href="(https?://www\.javmost\.ws/([A-Za-z0-9\-_]+)/)"[^>]*>', h or ""):
            url = m.group(1)
            slug = m.group(2)
            if slug.lower() in _SKIP or url in seen:
                continue
            seen.add(url)
            tag = m.group(0)
            win = (h or "")[m.end():m.end() + 2500]
            tm = re.search(r'alt="([^"]+)"', tag) or re.search(r'<h1[^>]*class="card-title[^"]*"[^>]*>([^<]+)<', win)
            name = self._clean(tm.group(1)) if tm else slug
            im = (re.search(r'data-src="(https?://[^"]+)"', win)
                  or re.search(r'data-src="(//[^"]+)"', win))
            pic = self._pic(self._fixpic(im.group(1))) if im else ""
            up = slug.upper()
            if "REDUCING" in up:
                rem = "无码流出"
            elif "UNCENSORED" in up:
                rem = "无码"
            else:
                rem = "有码"
            out.append({
                "vod_id": url,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": rem,
            })
        return out

    @staticmethod
    def _pagecount(h):
        nums = []
        for x in re.findall(r'/page/(\d+)/', h or ""):
            try:
                n = int(x)
            except Exception:
                n = 0
            if 0 < n < 100000:
                nums.append(n)
        return max(nums) if nums else 1

    def homeContent(self, filter=None):
        h = self._get(self.host + "/")
        return {"class": [dict(c) for c in CATEGORIES], "filters": {}, "list": self._cards(h)}

    def homeVideoContent(self):
        return {"list": self._cards(self._get(self.host + "/"))}

    def _cat_url(self, tid, page):
        t = str(tid or "latest").strip()
        if t.startswith("search:"):
            kw = quote(t[7:], safe="")
            if page <= 1:
                return self.host + "/search/" + kw + "/"
            return self.host + "/search/" + kw + "/page/%d/" % page
        if t.startswith("genre:"):
            slug = quote(t[6:], safe="")
            if page <= 1:
                return self.host + "/category/" + slug + "/"
            return self.host + "/category/" + slug + "/page/%d/" % page
        if t.startswith("code:"):
            code = quote(t[5:], safe="")
            if page <= 1:
                return self.host + "/code/" + code + "/"
            return self.host + "/code/" + code + "/page/%d/" % page
        if t.startswith("tag:"):
            return self.host + "/tag/" + quote(t[4:], safe="") + "/"
        if page <= 1:
            if t == "all":
                return self.host + "/category/all/"
            if t in ("censor", "uncensor"):
                return self.host + "/category/" + t + "/"
            if t in ("topview", "topdaily", "topweek", "topmonth"):
                return self.host + "/" + t + "/"
            return self.host + "/"
        if t == "latest":
            return self.host + "/category/all/page/%d/" % page
        if t in ("all", "censor", "uncensor"):
            return self.host + "/category/" + t + "/page/%d/" % page
        if t in ("topview", "topdaily", "topweek", "topmonth"):
            return self.host + "/" + t + "/all/page/%d/" % page
        return self.host + "/category/all/page/%d/" % page

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        t = str(tid or "latest").strip()
        h = self._get(self._cat_url(t, page))
        cards = self._cards(h)
        if not cards:
            return {"list": [], "page": page, "pagecount": page, "limit": 0, "total": 0}
        pc = 1 if t.startswith("tag:") else self._pagecount(h)
        return {"list": cards, "page": page, "pagecount": max(pc, page),
                "limit": len(cards), "total": 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        url = self.host + "/search/" + quote(kw, safe="") + "/"
        if page > 1:
            url += "page/%d/" % page
        h = self._get(url)
        cards = self._cards(h)
        pc = self._pagecount(h)
        return {"list": cards, "page": page, "pagecount": max(pc, page),
                "limit": len(cards), "total": 999999}

    # ---------- 详情 ----------

    @staticmethod
    def _ld(h):
        for m in re.finditer(r'<script[^>]*type="application/ld\+json"[^>]*>([\s\S]*?)</script>', h or ""):
            try:
                j = json.loads(m.group(1).strip())
            except Exception:
                continue
            nodes = j if isinstance(j, list) else [j]
            for nd in nodes:
                if isinstance(nd, dict) and nd.get("@type") == "VideoObject":
                    return nd
        return {}

    @staticmethod
    def _kind(slug):
        up = str(slug or "").upper()
        if "REDUCING" in up:
            return "无码流出"
        if "UNCENSORED" in up:
            return "无码"
        return "有码"

    def detailContent(self, ids):
        vid = str(ids[0]).strip() if ids else ""
        if not vid:
            return {"list": []}
        url = vid if vid.startswith("http") else self.host + "/" + quote(vid.strip("/")) + "/"
        h = self._get(url)
        if not h:
            return {"list": [], "msg": "详情页请求失败 " + url}
        ld = self._ld(h)
        name = self._clean(ld.get("name"))
        if not name:
            m = re.search(r"<title>([^<]*)</title>", h)
            if m:
                name = self._clean(m.group(1))
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        if not name:
            name = slug
        pic = self._pic(self._fixpic(ld.get("thumbnailUrl")))
        if not pic:
            m = re.search(r'property="og:image"\s+content="([^"]+)"', h)
            if m:
                pic = self._pic(self._fixpic(m.group(1)))
        upd = str(ld.get("uploadDate") or "")
        year = upd[:4] if len(upd) >= 4 and upd[:4].isdigit() else ""
        desc = self._clean(ld.get("description"))
        low = desc.lower()
        if "watch " in low and ("jav movie online streaming" in low or "javmost" in low):
            desc = ""
        kind = self._kind(slug)
        return {"list": [{
            "vod_id": url,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": kind,
            "type_name": kind,
            "vod_year": year,
            "vod_area": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": desc,
            "vod_play_from": "JavMost",
            "vod_play_url": "正片$" + url,
        }]}

    # ---------- 播放 ----------

    def _embed_url(self, durl, h):
        defs = {}
        for m in re.finditer(r"(YWRz\w+)\s*=\s*'([^']*)'", h or ""):
            defs[m.group(1)] = m.group(2)
        if not defs.get("YWRzNA") or not defs.get("YWRzMQo"):
            return ""
        params = [
            ("group", defs.get("YWRzMg") or "62"),
            ("part", "1"),
            ("code", defs.get("YWRzNA") or ""),
            ("code2", defs.get("YWRzNQ") or ""),
            ("code3", defs.get("YWRzNg") or ""),
            ("value", defs.get("YWRzMQo") or ""),
            ("sound", "av"),
        ]
        body = "&".join(k + "=" + quote(v, safe="") for k, v in params)
        hd = {
            "Referer": durl,
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        }
        txt = self._post(self.host + "/ri3123o235r/", body, hd)
        try:
            j = json.loads(txt)
            if j.get("status") == "success" and j.get("data"):
                return str(j["data"][0]).replace("\\/", "/").strip()
        except Exception:
            pass
        return ""

    def _resolve_embed(self, embed, referer):
        if "dooplayer.com" not in embed and "mostplayer.com" not in embed:
            return ""
        hd = {
            "Referer": referer or REFERER,
            "Sec-Fetch-Dest": "iframe",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "cross-site",
            "Accept-Language": "en-US,en;q=0.9",
        }
        h = self._get(embed, hd)
        if not h or len(h) < 200:
            return ""

        def meta(name):
            n = re.escape(name)
            m = re.search(r'<meta[^>]+name=["\']?' + n + r'["\']?[^>]*content=["\']?([^"\'>\s]+)', h, re.I)
            if not m:
                m = re.search(r'<meta[^>]+content=["\']?([^"\'>\s]+)["\']?[^>]*name=["\']?' + n + r'["\']?', h, re.I)
            return m.group(1) if m else ""

        token = meta("x-embed-token")
        api = meta("x-embed-api")
        et = meta("x-embed-et")
        sig = meta("x-embed-sig")
        if not token or not api or not et or not sig:
            return ""
        try:
            p = urlsplit(embed)
            origin = p.scheme + "://" + p.netloc
        except Exception:
            origin = ""
        body = json.dumps({"ref": origin})
        hd2 = {
            "Referer": embed,
            "Content-Type": "application/json",
            "X-Embed-Auth": "1",
            "X-Embed-ET": et,
            "X-Embed-SIG": sig,
        }
        txt = self._post(api.rstrip("/") + "/" + token, body, hd2)
        try:
            j = json.loads(txt)
            u = str(j.get("url") or "").strip()
            if j.get("ok") and u.startswith("http"):
                return u
        except Exception:
            pass
        return ""

    def _variants(self, url, hdr):
        if ".m3u8" not in url.lower():
            return []
        h = self._get(url, hdr)
        if not h or "#EXT-X-STREAM-INF" not in h:
            return []
        base = url.rsplit("/", 1)[0] + "/"
        lines = [x.strip() for x in h.replace(chr(13), chr(10)).split(chr(10))]
        found = []
        for i in range(len(lines)):
            l = lines[i]
            if not l.startswith("#EXT-X-STREAM-INF"):
                continue
            j = i + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if j >= len(lines):
                continue
            uri = lines[j]
            if not uri or uri.startswith("#"):
                continue
            res = 0
            k = l.find("RESOLUTION=")
            if k >= 0:
                rv = l[k + 11:].split(",")[0].strip()
                if "x" in rv:
                    try:
                        res = int(rv.split("x")[-1])
                    except Exception:
                        res = 0
            name = (str(res) + "p") if res else "自动"
            if uri.startswith("//"):
                u2 = "https:" + uri
            elif uri.startswith("http"):
                u2 = uri
            else:
                u2 = base + uri
            found.append((res, name, u2))
        found.sort(key=lambda x: x[0], reverse=True)
        return [{"n": f[1], "v": f[2]} for f in found]

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "").strip()
        if "$" in u:
            u = u.split("$")[-1].strip()
        if not u.startswith("http"):
            u = self.host + "/" + quote(u.strip("/")) + "/"
        durl = u
        h = self._get(durl)
        embed = self._embed_url(durl, h) if h else ""
        if embed:
            direct = self._resolve_embed(embed, durl)
            if direct:
                p = urlsplit(embed)
                hdr = {"User-Agent": UA, "Referer": embed,
                       "Origin": p.scheme + "://" + p.netloc}
                vals = self._variants(direct, hdr)
                if vals:
                    return {"parse": 0, "jx": 0, "playUrl": "",
                            "url": {"values": vals, "position": 0}, "header": hdr}
                return {"parse": 0, "jx": 0, "playUrl": "", "url": direct, "header": hdr}
            return {"parse": 1, "jx": 0, "playUrl": "", "url": embed,
                    "header": {"User-Agent": UA, "Referer": durl}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": durl,
                "header": {"User-Agent": UA, "Referer": REFERER}}

    # ---------- 封面代理 ----------

    def _pic(self, u):
        u = str(u or "").strip()
        if not u.startswith("http"):
            return u
        try:
            return self.proxyUrl({"u": u})
        except Exception:
            return u

    def proxy(self, params=None):
        u = ""
        try:
            u = str(params.get("u") or "")
        except Exception:
            u = ""
        if not u:
            return [404, "text/plain", "", {}]
        if "&amp;" in u:
            u = u.replace("&amp;", "&")
        try:
            req = Request(u, headers={"User-Agent": UA, "Referer": REFERER,
                                      "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"})
            with urlopen(req, timeout=20) as r:
                body = r.read()
                ct = r.headers.get("Content-Type") or "image/jpeg"
            return [200, ct, body, {}]
        except Exception:
            return [404, "text/plain", "", {}]

    def localProxy(self, param):
        return self.proxy(param)

    def isVideoFormat(self, url):
        v = str(url or "").lower()
        return ".mp4" in v or ".m3u8" in v

    def manualVideoCheck(self):
        return False

    def getDependence(self):
        return []

    def destroy(self):
        pass
