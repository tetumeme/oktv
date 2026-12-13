# -*- coding: utf-8 -*-
"""xHamster（zh.xhamster.com）自建源 — 纯标准库实现。
站点结构（2026-12 用移动 UA 实测）：
  列表页把整页数据放在服务端 HTML 的 <script id="initials-script">window.initials={...}</script>，
  其中体积最大的 videoThumbProps 数组即当前页影片：
    /newest、/best/weekly 在 layoutPage.videoListProps
    /hd、/4k、/vr、/categories/{slug} 在 layoutPage.trendingVideoListProps
    /search/{kw} 在顶层 searchResult.videoThumbProps
  分页：Hub 页与分类页是路径式 /xxx/{page}；搜索是 ?page=N（/search/{kw}/2 会回落第 1 页）。
  详情 /videos/{slug}：标题 videoHeading.title、观看 videoHeading.views、评分 videoHeading.rating、
  时长 videoModel.duration、作者 videoModel.author.name、标签 videoTagsComponent.tags、
  封面 og:image、简介 og:description；播放地址在 link rel=preload 里，形如
  https://video-nss.xhcdn.com/xxx==,1797159600/media=hls4/multi=...:/031/205/483/TPL.av1.mp4.m3u8
  实测 master 直连 200（application/vnd.apple.mpegurl）、子列表与分片明文无 KEY、不需要 Referer。
  该地址带时间戳签名，所以播放值只传 slug，playerContent 每次重抓详情页取新鲜地址。
  注意站点现给出的都是 AV1 编码，播放端要支持 AV1 才能解。
"""

import html as html_lib
import http.cookiejar
import json
import ssl
import urllib.request
from urllib.parse import quote

HOST = "https://zh.xhamster.com"
UA = ("Mozilla/5.0 (Linux; Android 16; PKM110 Build/BP2A.250605.015) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.7204.179 Mobile Safari/537.36")

_CAT_RAW = ("hub:newest|最新,hub:best/weekly|本周最佳,hub:best/monthly|本月最佳,hub:hd|HD,"
            "hub:4k|4K,hub:full-length|完整长片,hub:vr|VR,cat:amateur|素人,cat:homemade|自制,"
            "cat:asian|亚洲,cat:japanese|日本,cat:chinese|中国,cat:mature|熟女,cat:milf|MILF,"
            "cat:teen|18岁,cat:big-tits|大奶,cat:big-ass|大屁股,cat:anal|肛交,cat:blowjob|口交,"
            "cat:lesbian|女同,cat:threesome|3P,cat:creampie|内射,cat:cumshot|颜射,cat:gangbang|群交,"
            "cat:interracial|跨种族,cat:black|黑人,cat:latina|拉丁,cat:indian|印度,cat:massage|按摩,"
            "cat:bdsm|BDSM,cat:hentai|里番,cat:cartoon|卡通,cat:top|评分榜,cat:compilation|合集,"
            "cat:vintage|复古,cat:granny|老奶奶,cat:couple|情侣,cat:hairy|多毛,cat:big-cock|大屌,"
            "cat:femdom|女S,cat:hardcore|硬核")
CATEGORIES = []
for _p in _CAT_RAW.split(","):
    _kv = _p.split("|")
    CATEGORIES.append({"type_id": _kv[0], "type_name": _kv[1]})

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
        self._cj = http.cookiejar.CookieJar()
        self._opener = None
        self._warmed = False

    def getName(self):
        return "xHamster"

    def init(self, extend=""):
        self.host = HOST
        if isinstance(extend, str) and extend.strip().startswith("http"):
            self.host = extend.strip().rstrip("/")
        elif isinstance(extend, dict):
            h = str(extend.get("host") or "")
            if h.startswith("http"):
                self.host = h.rstrip("/")
        self._cj = http.cookiejar.CookieJar()
        self._opener = None
        self._warmed = False

    def _ssl_ctx(self):
        try:
            c = ssl.create_default_context()
            c.check_hostname = False
            c.verify_mode = ssl.CERT_NONE
            return c
        except Exception:
            return None

    def _op(self):
        if self._opener is not None:
            return self._opener
        handlers = [urllib.request.HTTPCookieProcessor(self._cj)]
        ctx = self._ssl_ctx()
        if ctx is not None:
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        try:
            self._opener = urllib.request.build_opener(*handlers)
        except Exception:
            self._opener = None
        return self._opener

    def _get(self, path, referer=None):
        url = path if path.startswith("http") else self.host + path
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": referer or (self.host + "/"),
        }
        try:
            req = urllib.request.Request(url, headers=hd)
            opener = self._op()
            if opener is not None:
                resp = opener.open(req, timeout=25)
            else:
                ctx = self._ssl_ctx()
                if ctx is not None:
                    resp = urllib.request.urlopen(req, timeout=25, context=ctx)
                else:
                    resp = urllib.request.urlopen(req, timeout=25)
            data = resp.read()
            try:
                resp.close()
            except Exception:
                pass
            return data.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _warm(self):
        if self._warmed:
            return
        self._warmed = True
        try:
            self._get("/")
        except Exception:
            pass

    def _initials(self, h):
        h = str(h or "")
        i = h.find("window.initials=")
        if i < 0:
            return {}
        j = h.find("</script>", i)
        if j < 0:
            j = len(h)
        s = h[i + len("window.initials="):j].strip()
        while s.endswith(";"):
            s = s[:-1].rstrip()
        try:
            d = json.loads(s)
        except Exception:
            return {}
        return d if isinstance(d, dict) else {}

    def _thumbs(self, h):
        d = self._initials(h)
        if not d:
            return []
        best = []
        stack = [(d, 0)]
        while stack:
            node, dep = stack.pop()
            if dep > 6:
                continue
            if isinstance(node, dict):
                for k in list(node.keys()):
                    v = node.get(k)
                    if k == "videoThumbProps" and isinstance(v, list):
                        if len(v) > len(best):
                            best = v
                    elif isinstance(v, (dict, list)):
                        stack.append((v, dep + 1))
            elif isinstance(node, list):
                for it in node[:300]:
                    if isinstance(it, (dict, list)):
                        stack.append((it, dep + 1))
        return best

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        return " ".join(t.split())

    @staticmethod
    def _slug(page_url):
        u = str(page_url or "").split("?")[0].rstrip("/")
        if not u:
            return ""
        return u.rsplit("/", 1)[-1]

    @staticmethod
    def _dur(sec):
        try:
            s = int(sec)
        except Exception:
            return ""
        if s <= 0:
            return ""
        hh, r = divmod(s, 3600)
        mm, ss = divmod(r, 60)
        if hh:
            return "%d:%02d:%02d" % (hh, mm, ss)
        return "%d:%02d" % (mm, ss)

    @staticmethod
    def _tag(h, key):
        h = str(h or "")
        i = h.find(key)
        if i < 0:
            return ""
        i = h.find("content=", i)
        if i < 0:
            return ""
        q = chr(34)
        i = h.find(q, i)
        if i < 0:
            return ""
        j = h.find(q, i + 1)
        if j < 0:
            return ""
        return html_lib.unescape(h[i + 1:j]).strip()

    @staticmethod
    def _stream(h):
        h = str(h or "")
        i = h.find("https://video")
        while i >= 0:
            j = h.find(".m3u8", i)
            if j < 0:
                return ""
            seg = h[i:j + 5]
            if chr(34) in seg or chr(39) in seg or " " in seg or "<" in seg:
                i = h.find("https://video", i + 1)
                continue
            return seg
        return ""

    def _variants(self, master):
        h = self._get(master)
        if not h:
            return []
        base = master.rsplit("/", 1)[0] + "/"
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
            name = (str(res) + "p") if res else "auto"
            if uri.startswith("//"):
                u = "https:" + uri
            elif uri.startswith("http"):
                u = uri
            else:
                u = base + uri
            found.append((res, name, u))
        found.sort(key=lambda x: x[0], reverse=True)
        out = []
        for r in found:
            out.append({"n": r[1], "v": r[2]})
        return out

    def _cards(self, thumbs):
        out = []
        seen = set()
        for v in thumbs:
            if not isinstance(v, dict):
                continue
            slug = self._slug(v.get("pageURL"))
            if not slug or slug in seen:
                continue
            seen.add(slug)
            pic = v.get("imageURL") or v.get("thumbURL") or v.get("previewThumbURL") or ""
            marks = []
            d = self._dur(v.get("duration"))
            if d:
                marks.append(d)
            if v.get("isUHD"):
                marks.append("4K")
            out.append({
                "vod_id": slug,
                "vod_name": self._clean(v.get("title")) or slug,
                "vod_pic": str(pic or ""),
                "vod_remarks": " · ".join(marks),
            })
        return out

    def homeContent(self, filter=None):
        self._warm()
        cards = self._cards(self._thumbs(self._get("/newest")))
        return {"class": [dict(c) for c in CATEGORIES], "filters": {}, "list": cards}

    def homeVideoContent(self):
        self._warm()
        return {"list": self._cards(self._thumbs(self._get("/newest")))}

    def _list_path(self, tid, page):
        t = str(tid or "").strip()
        if t.startswith("hub:"):
            path = "/" + t[4:].strip("/")
        elif t.startswith("cat:"):
            path = "/categories/" + t[4:].strip("/")
        else:
            path = "/" + t.strip("/")
        if page > 1:
            path = path + "/" + str(page)
        return path

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        self._warm()
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        path = self._list_path(tid, page)
        cards = self._cards(self._thumbs(self._get(path)))
        if not cards and page == 1:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": 999999}

    def searchContent(self, key, quick=False, pg="1"):
        self._warm()
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        path = "/search/" + quote(kw, safe="") + "?page=" + str(page)
        cards = self._cards(self._thumbs(self._get(path)))
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": 999999}

    def detailContent(self, ids):
        self._warm()
        slug = ""
        try:
            slug = str(ids[0]).strip() if ids else ""
        except Exception:
            slug = ""
        if slug.startswith("http"):
            slug = self._slug(slug)
        if not slug:
            return {"list": [], "msg": "没有有效的影片 ID"}
        h = self._get("/videos/" + slug)
        if not h:
            return {"list": [], "msg": "详情页请求失败 " + slug}
        d = self._initials(h)
        vh = d.get("videoHeading") or {}
        vm = d.get("videoModel") or {}
        name = self._clean(vh.get("title")) or slug
        marks = []
        dur = self._dur(vm.get("duration"))
        if dur:
            marks.append(dur)
        try:
            views = int(vh.get("views") or 0)
        except Exception:
            views = 0
        if views:
            marks.append(str(views) + " 次观看")
        try:
            rating = int(vh.get("rating") or 0)
        except Exception:
            rating = 0
        if rating:
            marks.append("评分 " + str(rating) + "%")
        author = self._clean((vm.get("author") or {}).get("name"))
        pic = self._tag(h, "og:image")
        desc = self._tag(h, "og:description")
        tags = []
        tc = d.get("videoTagsComponent") or {}
        for t in (tc.get("tags") or [])[:40]:
            if isinstance(t, dict):
                n = self._clean(t.get("name"))
            else:
                n = self._clean(t)
            if n and n not in tags:
                tags.append(n)
        content = desc
        if tags:
            content = (content + " ｜ 标签：" + "、".join(tags)).strip()
        if not content:
            content = name
        return {"list": [{
            "vod_id": slug,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": " · ".join(marks),
            "vod_year": "",
            "vod_area": "",
            "vod_actor": author,
            "vod_director": "",
            "vod_content": content,
            "vod_play_from": "xHamster",
            "vod_play_url": "播放$xh:" + slug,
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        if u.startswith("xh:"):
            slug = u[3:].strip()
            if slug:
                h = self._get("/videos/" + slug, referer=self.host + "/")
                s = self._stream(h)
                if s:
                    vals = self._variants(s)
                    hdr = {"User-Agent": UA, "Referer": self.host + "/"}
                    if vals:
                        return {"parse": 0, "jx": 0, "playUrl": "",
                                "url": {"values": vals, "position": 0}, "header": hdr}
                    return {"parse": 0, "jx": 0, "playUrl": "", "url": s, "header": hdr}
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "",
                    "msg": "没有取到播放地址 " + u, "header": {}}
        if u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                    "header": {"User-Agent": UA, "Referer": self.host + "/"}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                "header": {"Referer": self.host + "/"}}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def getDependence(self):
        return []

    def destroy(self):
        self._opener = None
        self._warmed = False
