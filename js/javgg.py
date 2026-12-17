# -*- coding: utf-8 -*-
"""JavGG (javgg.net) 自建源 v2 — 纯标准库实现。

站点结构（2026-12-17 实测；参考 GitHub fqomg/hipy-drpy2 的 jaychouqq/yingshi/py9/javGG.py
与 bbnotcode/ph_js 的 javgg-mini-library README）：
  列表：首页 / 与 /jav/page/N/（首页混多板块，按文章去重）；分类 /tag/{slug}/、
        /genre/{slug}/，翻页 /{path}/page/N/；热门 /trending/?sort=today|weekly|monthly，
        翻页 /trending/page/N/?sort=today（纯 HTTP 访问 .net 热门有时被 403 浏览器检查页挡住，
        自动换镜像 javgg.co 再试）；搜索 /?s=kw，翻页 /page/N/?s=kw。
  卡片：<article class="item movies"> 里 <img data-src|src="…-380x538.webp">
        + <div class="titlecontent">标题 + <h3><a>番号</a></h3> + <span>日期</span>；
        搜索页是 .result-item，图片本身就是横版 -303x188.jpg。
  封面：卡片是竖图 -380x538，去掉尺寸后缀就是原图（实测 800×541 横版，清晰），
        所以封面走本地代理：先试原图，失败回退卡片给的地址。
  详情 /jav/{slug}/：h1 标题、span.date + span.runtime、.jav-info-rows 的
        Cast / Category / Genres / Maker / Label / Director、.content 里剧情文本、#coverimage 竖封面。
  播放：详情页 playeroptions 有 N 个服务器（f4scom/vidhide/vidara/dood），正文里按同样顺序
        放着 N 个 iframe。f4scom(f4jav.xyz) 走 embed 页 data-api 的 /api/play/{id}?ab=0
        → src 直链；vidara(abjav.xyz→vjobaio.com) 走 POST /api/stream {filecode}
        → streaming_url 直链（480p/720p/1080p 三档 master，默认最高档）；另两条拿不到直链时
        降级 parse:1 交 App 嗅探 embed 页。
"""

import html as html_lib
import json
import re
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
HOSTS = ["https://javgg.net", "https://javgg.co", "https://javgg.club"]
HOST = HOSTS[0]

_CAT_RAW = (
    "home|最新,"
    "trending:today|今日热门,trending:weekly|本周热门,trending:monthly|本月热门,"
    "tag/censored|有码,tag/hd-uncensored|无码,tag/uncensored-leak|无码流出,"
    "tag/decensored|去马赛克,tag/reduce-mosaic|减马赛克,"
    "tag/ltx|LTX,tag/ltx-demosaic|LTX去马赛克,tag/ltx-reduce-mosaic|LTX减马赛克,"
    "tag/chinese-subtitle|中文字幕,tag/english-subtitle|英文字幕,"
    "tag/chinese-porn|中文成人,tag/amateur-jav|素人,"
    "genre/creampie|中出,genre/big-tits|巨乳,genre/married-woman|人妻,"
    "genre/beautiful-girl|美少女,genre/mature-woman|熟女,genre/4k|4K,"
    "genre/slender|苗条,genre/drama|剧情,genre/blowjob|口交,genre/squirting|潮吹,"
    "genre/cowgirl|女上位,genre/solowork|独角戏,genre/hi-def|高清"
)
CATEGORIES = []
for _p in _CAT_RAW.split(","):
    _kv = _p.split("|")
    CATEGORIES.append({"type_id": _kv[0], "type_name": _kv[1]})

_CAT_CN = {
    "Censored": "有码", "Uncensored": "无码", "Uncensored Leak": "无码流出",
    "Decensored": "去马赛克", "Reduce Mosaic": "减马赛克", "HD Uncensored": "高清无码",
    "Chinese Subtitle": "中文字幕", "English Subtitle": "英文字幕", "Amateur": "素人",
    "Chinese Porn": "中文成人", "4K": "4K",
}

_LABEL_CN = {
    "LTX Demosaic": "LTX去马赛克", "LTX Reduce Mosaic": "LTX减马赛克",
    "Big Tits": "巨乳", "Big breasts": "大胸", "Creampie": "中出",
    "Married Woman": "人妻", "Beautiful Girl": "美少女", "Mature Woman": "熟女",
    "Slender": "苗条", "Solowork": "独角戏", "Squirting": "潮吹", "Cowgirl": "女上位",
    "Drama": "剧情", "Blowjob": "口交", "Facial": "颜射", "Cosplay": "角色扮演",
    "Featured Actress": "精选女优", "Exclusive Distribution": "独家发行",
    "Sample Video": "样片", "Hi-Def": "高清", "High Definition": "高画质",
    "Titty Fuck": "乳交", "Slut": "淫荡",
}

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
        return "JavGG"

    def init(self, extend=""):
        self.host = HOST

    # ---------- 基础 ----------

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    @staticmethod
    def _cn(s):
        s = str(s or "").strip()
        return _LABEL_CN.get(s) or _CAT_CN.get(s) or s

    @staticmethod
    def _origin(u):
        try:
            p = urlsplit(u)
            return p.scheme + "://" + p.netloc
        except Exception:
            return ""

    @staticmethod
    def _year(s):
        m = re.search(r"((?:19|20)\d{2})", str(s or ""))
        return m.group(1) if m else ""

    def _http(self, url, data=None, headers=None, timeout=25):
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "Referer": self.host + "/",
        }
        if headers:
            hd.update(headers)
        body = None
        if data is not None:
            body = data.encode("utf-8") if isinstance(data, str) else data
        try:
            with urlopen(Request(url, data=body, headers=hd), timeout=timeout) as r:
                raw = r.read()
                final = r.geturl()
                return raw.decode("utf-8", "ignore"), (final or url)
        except HTTPError as e:
            try:
                raw = e.read()
            except Exception:
                raw = b""
            return raw.decode("utf-8", "ignore"), url
        except Exception:
            return "", url

    def _get(self, path, timeout=25):
        if path.startswith("http"):
            urls = [path]
        else:
            order = list(HOSTS)
            if "trending" in path:
                order = ["https://javgg.co", "https://javgg.net", "https://javgg.club"]
            urls = [h + path for h in order]
        for u in urls:
            t, _ = self._http(u, timeout=timeout)
            if not t or len(t) < 1500:
                continue
            low = t.lower()
            if ("just a moment" in low or "attention required" in low
                    or "请稍候" in t or "浏览器检查" in t):
                continue
            return t
        return ""

    # ---------- 封面代理 ----------

    def _pic(self, u):
        u = str(u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            u = "https:" + u
        elif u.startswith("/"):
            u = self.host + u
        big = ""
        m = re.search(r"-\d+x\d+(\.[A-Za-z0-9]+)$", u)
        if m:
            big = u[:m.start()] + m.group(1)
        try:
            return self.proxyUrl({"u": u, "l": big})
        except Exception:
            return u

    def proxy(self, params=None):
        p = params or {}
        try:
            u = str(p.get("u") or "")
            l = str(p.get("l") or "")
        except Exception:
            u = ""
            l = ""
        for cand in (l, u):
            if not cand or not cand.startswith("http"):
                continue
            try:
                req = Request(cand, headers={
                    "User-Agent": UA,
                    "Referer": self.host + "/",
                    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                })
                with urlopen(req, timeout=20) as r:
                    body = r.read()
                    ct = r.headers.get("Content-Type") or "image/jpeg"
                if body and len(body) > 200:
                    return [200, ct, body, {}]
            except Exception:
                continue
        return [404, "text/plain", "", {}]

    def localProxy(self, param):
        return self.proxy(param)

    # ---------- 列表 ----------

    def _cards(self, h):
        out = []
        seen = set()
        for m in re.finditer(r"<article\b[^>]*>([\s\S]*?)</article>", h or ""):
            blk = m.group(1)
            hm = re.search(r'href="(https?://[^/]+/jav/([A-Za-z0-9\-_]+)/)"', blk)
            if not hm:
                continue
            slug = hm.group(2)
            if slug in seen:
                continue
            seen.add(slug)
            cm = re.search(r"<h3[^>]*>\s*<a[^>]*>([^<]{1,80})</a>", blk)
            code = self._clean(cm.group(1)) if cm else ""
            tm = re.search(r'class="titlecontent"[^>]*>([\s\S]{0,300}?)</div>', blk)
            ttl = self._clean(tm.group(1)) if tm else ""
            name = (code + " " + ttl).strip() if ttl else code
            im = re.search(r'<img[^>]+data-src="([^"]+)"', blk)
            if not im:
                im = re.search(r'<img[^>]+src="([^"]+)"', blk)
            pic = im.group(1) if im else ""
            if pic.startswith("data:"):
                pic = ""
            dm = re.search(r'<div class="data[^"]*">[\s\S]{0,300}?<span[^>]*>([^<]+)</span>', blk)
            datestr = self._clean(dm.group(1)) if dm else ""
            fm = re.search(r'<div class="featu"[^>]*>([^<]+)</div>', blk)
            remark = self._clean(fm.group(1)) if fm else ""
            if remark:
                remark = self._cn(remark)
            out.append({
                "vod_id": slug,
                "vod_name": name or slug,
                "vod_pic": self._pic(pic),
                "vod_remarks": remark,
                "vod_year": self._year(datestr),
            })
        return out

    def _search_cards(self, h):
        out = []
        seen = set()
        parts = re.split(r'(?=<div class="result-item")', h or "")
        for p in parts[1:]:
            hm = re.search(r'href="(https?://[^/]+/jav/([A-Za-z0-9\-_]+)/)"', p)
            if not hm:
                continue
            slug = hm.group(2)
            if slug in seen:
                continue
            seen.add(slug)
            tm = re.search(r'<div class="title">\s*<a[^>]*>([\s\S]{0,300}?)</a>', p)
            name = self._clean(tm.group(1)) if tm else slug
            im = re.search(r'<img[^>]+src="([^"]+)"', p)
            pic = im.group(1) if im else ""
            out.append({"vod_id": slug, "vod_name": name,
                        "vod_pic": self._pic(pic), "vod_remarks": ""})
        return out

    @staticmethod
    def _pagecount(h):
        nums = []
        for x in re.findall(r"/page/(\d+)/", h or ""):
            try:
                n = int(x)
            except Exception:
                n = 0
            if 0 < n < 1000000:
                nums.append(n)
        return max(nums) if nums else 0

    def homeContent(self, filter=None):
        h = self._get("/")
        return {"class": [dict(c) for c in CATEGORIES], "filters": {}, "list": self._cards(h)}

    def homeVideoContent(self):
        return {"list": self._cards(self._get("/"))}

    def _cat_url(self, tid, page):
        t = str(tid or "home").strip()
        if t == "home":
            return "/" if page <= 1 else "/jav/page/%d/" % page
        if t.startswith("trending:"):
            sort = t[9:]
            if page <= 1:
                return "/trending/?sort=%s" % sort
            return "/trending/page/%d/?sort=%s" % (page, sort)
        if page <= 1:
            return "/" + t.strip("/") + "/"
        return "/" + t.strip("/") + "/page/%d/" % page

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        h = self._get(self._cat_url(tid, page))
        cards = self._cards(h)
        if not cards:
            return {"list": [], "page": page, "pagecount": page, "limit": 0, "total": 0}
        pc = self._pagecount(h)
        if pc < page:
            pc = page + 1
        return {"list": cards, "page": page, "pagecount": pc,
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
        q = quote(kw, safe="")
        path = "/?s=" + q if page <= 1 else "/page/%d/?s=%s" % (page, q)
        h = self._get(path)
        cards = self._search_cards(h)
        pc = self._pagecount(h)
        if pc < page:
            pc = page + 1
        return {"list": cards, "page": page, "pagecount": pc,
                "limit": len(cards), "total": 999999}

    # ---------- 详情 ----------

    @staticmethod
    def _rows(h):
        out = {}
        for m in re.finditer(r'<div class="jav-meta-row[^"]*">\s*<div class="owye2">([^<]+)</div>\s*<div class="taglist">([\s\S]*?)</div>\s*</div>', h or ""):
            k = m.group(1).replace(":", "").replace("：", "").strip()
            names = [html_lib.unescape(re.sub(r"<[^>]+>", " ", x)).strip()
                     for x in re.findall(r"<a[^>]*>([\s\S]{1,300}?)</a>", m.group(2))]
            out[k] = [n for n in names if n]
        return out

    def _desc(self, h, code):
        i = h.find('class="content"')
        if i >= 0:
            a = h.find(">", i)
            b = h.find("</p>", a)
            seg = h[a + 1:(b if b > a else a + 4000)]
            seg = re.sub(r"<a\b[^>]*>[\s\S]*?</a>", " ", seg)
            t = self._clean(seg)
            if code and t.lower().startswith(code.lower()):
                t = t[len(code):].lstrip(" -:：")
            t = re.sub(r"\s*JavGG\.net\s*$", "", t, flags=re.I).strip()
            if t:
                return t
        m = re.search(r'<meta[^>]+name="description"[^>]*content="([^"]+)"', h or "")
        if not m:
            m = re.search(r'<meta[^>]+content="([^"]+)"[^>]*name="description"', h or "")
        if m:
            t = html_lib.unescape(m.group(1)).strip()
            if code and t.lower().startswith(code.lower()):
                t = t[len(code):].lstrip(" -:：")
            return t
        return ""

    def detailContent(self, ids):
        vid = str(ids[0]).strip() if ids else ""
        if not vid:
            return {"list": []}
        if vid.startswith("http"):
            vid = vid.rstrip("/").rsplit("/", 1)[-1]
        h = self._get("/jav/%s/" % quote(vid))
        if not h:
            return {"list": [], "msg": "详情页请求失败 " + vid}
        name = ""
        m = re.search(r'<h1[^>]*class="h1titlesingle"[^>]*>([\s\S]{0,300}?)</h1>', h)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>([^<]*)</title>", h)
            if m:
                name = self._clean(m.group(1))
        if not name:
            name = vid
        parts = name.split(" ")
        code = parts[0] if parts else vid
        date = ""
        m = re.search(r"<span[^>]*class='date'[^>]*>([^<]+)</span>", h)
        if m:
            date = self._clean(m.group(1))
        year = self._year(date)
        rt = ""
        m = re.search(r"<span[^>]*class='runtime'[^>]*>([^<]+)</span>", h)
        if m:
            rt = self._clean(m.group(1))
            rt = re.sub(r"(?i)\s*min[a-z]*\.?", "", rt).strip()
            if rt:
                rt = rt + " 分钟"
        rows = self._rows(h)
        cast = rows.get("Cast") or []
        cats = rows.get("Category") or []
        genres = rows.get("Genres") or []
        maker = rows.get("Maker") or []
        directors = rows.get("Director") or []
        kind = ""
        for c in cats:
            if c in _CAT_CN:
                kind = _CAT_CN[c]
                break
        if not kind and cats:
            kind = cats[0]
        remarks = " · ".join([x for x in (rt, kind) if x])
        type_name = genres[0] if genres else kind
        type_name = self._cn(type_name)
        desc = self._desc(h, code)
        pic = ""
        m = re.search(r"<img[^>]+itemprop='image'[^>]*>", h)
        if m:
            sm = re.search(r"src='([^']+)'", m.group(0))
            if sm:
                pic = sm.group(1)
        if not pic:
            m = re.search(r"<img[^>]+class='cover'[^>]*>", h)
            if m:
                sm = re.search(r"src='([^']+)'", m.group(0))
                if sm:
                    pic = sm.group(1)
        if not pic:
            m = re.search(r'property="og:image"[^>]*content="([^"]+)"', h)
            if m:
                pic = m.group(1)
        servers = []
        for m in re.finditer(r"data-nume='\d+'[\s\S]{0,400}?data-text='([^']+)'", h):
            servers.append(self._clean(m.group(1)))
        iframes = []
        for m in re.finditer(r"<iframe[^>]+src='([^']+)'", h):
            fu = m.group(1)
            if "google" in fu or "doubleclick" in fu or fu.startswith("about:"):
                continue
            iframes.append(fu)
        lines_from = []
        lines_url = []
        for i in range(len(iframes)):
            nm = servers[i] if i < len(servers) and servers[i] else ("线路%d" % (i + 1))
            lines_from.append(nm)
            lines_url.append("正片$" + iframes[i])
        if not lines_from:
            lines_from = ["JavGG"]
            lines_url = ["正片$" + self.host + "/jav/%s/" % quote(vid)]
        return {"list": [{
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": self._pic(pic),
            "vod_remarks": remarks,
            "type_name": type_name,
            "vod_year": year,
            "vod_area": "",
            "vod_actor": " / ".join(cast),
            "vod_director": " / ".join(maker or directors),
            "vod_content": desc,
            "vod_play_from": "$$$".join(lines_from),
            "vod_play_url": "$$$".join(lines_url),
        }]}

    # ---------- 播放 ----------

    def _resolve(self, embed):
        h, final = self._http(embed, headers={"Referer": self.host + "/"})
        if not h:
            return ""
        base = self._origin(final or embed)
        m = re.search(r'data-api="([^"]+)"', h)
        if m:
            api = m.group(1)
            if api.startswith("http"):
                url = api
            elif api.startswith("/"):
                url = base + api
            else:
                url = base + "/" + api
            sep = "&" if "?" in url else "?"
            t, _ = self._http(url + sep + "ab=0", headers={
                "Referer": final or embed,
                "Accept": "application/json",
            })
            try:
                j = json.loads(t)
            except Exception:
                j = {}
            if isinstance(j, dict):
                u = str(j.get("src") or "").strip()
                if not u and j.get("url"):
                    v = str(j.get("url"))
                    u = v if v.startswith("http") else base + (v if v.startswith("/") else "/" + v)
                if u:
                    return u
        if "api/stream" in h and "filecode" in h:
            code = urlsplit(final or embed).path.rstrip("/").rsplit("/", 1)[-1]
            body = json.dumps({"filecode": code})
            t, _ = self._http(base + "/api/stream", data=body, headers={
                "Content-Type": "application/json",
                "Referer": final or embed,
                "Accept": "application/json, text/plain, */*",
            })
            try:
                j = json.loads(t)
            except Exception:
                j = {}
            if isinstance(j, dict):
                u = str(j.get("streaming_url") or "").strip()
                if u:
                    return u
        m = re.search(r"https?://[^'\s<>]+\.m3u8[^'\s<>]*", h)
        if m:
            return m.group(0)
        return ""

    def _variants(self, url, hdr):
        h, _ = self._http(url, headers=hdr)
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
        if not u:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "",
                    "msg": "没有播放地址", "header": {}}
        if not u.startswith("http"):
            u = self.host + "/jav/%s/" % quote(u.strip("/"))
        embed = u
        direct = ""
        try:
            direct = self._resolve(embed)
        except Exception:
            direct = ""
        if direct:
            hdr = {"User-Agent": UA, "Referer": embed}
            vals = []
            try:
                vals = self._variants(direct, hdr)
            except Exception:
                vals = []
            if len(vals) > 1:
                return {"parse": 0, "jx": 0, "playUrl": "",
                        "url": {"values": vals, "position": 0}, "header": hdr}
            return {"parse": 0, "jx": 0, "playUrl": "", "url": direct, "header": hdr}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": embed,
                "header": {"User-Agent": UA, "Referer": self.host + "/"}}

    def isVideoFormat(self, url):
        v = str(url or "").lower()
        return ".mp4" in v or ".m3u8" in v

    def manualVideoCheck(self):
        return False

    def getDependence(self):
        return []

    def destroy(self):
        pass
