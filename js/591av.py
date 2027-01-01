# -*- coding: utf-8 -*-
"""亚洲素人精选（591av.ws / PPP.Porn）自建源 — 纯标准库。

列表  /new/{页}/、/pp1/hot/{页}/、/categories/{slug}/{页}/（第1页不带页码）
搜索  /search/{关键词}/（站内只给第 1 页，不分页）
详情  /v/{slug}/   标题/分类/上传者/时长/标签/发布日期/m3u8
播放  详情页混淆脚本里的 m3u8（302 到 CDN），每次播放重新解析取最新签名

域名池：x99dh 发布页（条目「亚洲素人精选」）+ 种子，失败自动换域。
"""

import base64
import html as html_lib
import json
import re
import ssl
import time
from urllib.error import HTTPError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
COOKIE = "x-index-auth=authed"
PUBLISH = ["https://x99dh.github.io/", "https://99dh.ws/", "https://99dh.site/"]
PUB_TTL = 12 * 3600
PUB_NAME = "亚洲素人精选"
SEED = ["https://591av.ws", "https://591av.net", "https://591av.sbs",
        "https://91-av.men", "https://91-av.one"]
CATS = [
    ("new", "最新上架", "/new/"),
    ("hot", "热门排行", "/pp1/hot/"),
]
SLUG_CATS = [
    ("china-av", "中国AV"), ("japan-producer", "日本片商"), ("amateur", "素人自拍"),
    ("china", "中国"), ("taiwan", "台湾"), ("japan", "日本"), ("se-asia", "东南亚"),
    ("korea", "韩国"), ("hongkong", "香港"), ("cosplay", "Cosplay"),
    ("streamer", "主播"), ("first-person-pov", "主观视角"), ("bdsm", "凌辱"),
    ("drama", "剧情"), ("threesome", "多P"), ("91-tanhua", "探花"),
    ("released", "流出"), ("uncensored", "无码"), ("lesbian", "百合"),
    ("exhibitionists", "野外露出"), ("office-lady", "OL"), ("acg", "动漫"),
    ("costume", "古装"), ("maid", "女仆"), ("student", "学生"),
    ("cheongsam", "旗袍"), ("kemonomimi", "兽耳"), ("yoga-pants", "瑜伽裤"),
    ("dolfin-shorts", "真理裤"), ("flight-attendant", "空姐"),
    ("pantyhose", "丝袜"), ("nurse", "护士"), ("knee-socks", "过膝袜"),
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
        self._host = ""

    def getName(self):
        return "亚洲素人精选"

    def init(self, extend=""):
        self._host = ""
        self._ctx = None

    # ---------- 基础 ----------

    def _ssl(self):
        if self._ctx is None:
            try:
                c = ssl.create_default_context()
                c.check_hostname = False
                c.verify_mode = ssl.CERT_NONE
                self._ctx = c
            except Exception:
                self._ctx = False
        return self._ctx

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    def _local_get(self, k, d=""):
        try:
            v = self.local.get(k)
            return d if v is None else str(v)
        except Exception:
            return d

    def _local_set(self, k, v):
        try:
            self.local.set(k, v)
        except Exception:
            pass

    @staticmethod
    def _bad(h):
        s = str(h or "")
        if len(s) < 1500:
            return True
        for k in ("站点维护中", "x-index-auth", "页面未找到", "頁面未找到"):
            if k in s:
                return True
        return False

    def _raw(self, url, timeout=20):
        hd = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "zh-CN,zh;q=0.9"}
        if url.startswith(self._host):
            hd["Cookie"] = COOKIE
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl()
            if ctx:
                r = urlopen(req, timeout=timeout, context=ctx)
            else:
                r = urlopen(req, timeout=timeout)
            b = r.read()
            try:
                r.close()
            except Exception:
                pass
            return b.decode("utf-8", "ignore")
        except HTTPError as e:
            try:
                return e.read().decode("utf-8", "ignore")
            except Exception:
                return ""
        except Exception:
            return ""

    # ---------- 域名池 ----------

    def _pub_parse(self, h):
        s = str(h or "")
        if "encodedData" not in s:
            return []
        m = re.search(r"encodedData\s*=\s*['\"]([^'\"]+)['\"]", s)
        if not m:
            return []
        try:
            raw = base64.b64decode(m.group(1) + "==").decode("utf-8", "ignore")
            data = json.loads(unquote(raw))
        except Exception:
            return []
        out = []
        for it in (data if isinstance(data, list) else []):
            if not isinstance(it, dict):
                continue
            if str(it.get("name") or "").strip() != PUB_NAME:
                continue
            for u in (it.get("urls") or []):
                if not isinstance(u, dict):
                    continue
                x = str(u.get("url") or "")
                t = str(u.get("testUrl") or "")
                mm = re.match(r"https?://([^/]+)", x or t)
                if not mm:
                    continue
                base = "https://" + mm.group(1)
                if base not in out:
                    out.append(base)
        return out

    def _pub_hosts(self):
        now = int(time.time())
        try:
            age = now - int(self._local_get("pub_t") or 0)
        except Exception:
            age = 999999
        if 0 <= age < PUB_TTL:
            try:
                c = json.loads(self._local_get("pub") or "[]")
                if c:
                    return c
            except Exception:
                pass
        for p in PUBLISH:
            arr = self._pub_parse(self._raw(p, timeout=12))
            if arr:
                self._local_set("pub_t", str(now))
                self._local_set("pub", json.dumps(arr, ensure_ascii=False))
                return arr
        return []

    def _candidates(self):
        arr = []

        def add(x):
            x = str(x or "").strip().rstrip("/")
            if x and x.startswith("http") and x not in arr:
                arr.append(x)

        add(self._local_get("last"))
        for x in self._pub_hosts():
            add(x)
        for x in SEED:
            add(x)
        return arr

    def _discover(self):
        last = self._local_get("last")
        if last:
            if not self._bad(self._raw(last + "/new/")):
                self._host = last.rstrip("/")
                return self._host
        for b in self._candidates():
            if not self._bad(self._raw(b + "/new/")):
                self._host = b
                self._local_set("last", b)
                return b
        self._host = ""
        return ""

    def _fetch(self, path):
        if not self._host:
            self._discover()
        order = [self._host] if self._host else []
        for b in self._candidates():
            if b not in order:
                order.append(b)
        for b in order:
            h = self._raw(b + path)
            if not self._bad(h):
                if b != self._host:
                    self._host = b
                self._local_set("last", b)
                return h
        return ""

    # ---------- 列表 ----------

    def _cards(self, h):
        out, seen = [], set()
        s = str(h or "")
        marks = [m.start() for m in re.finditer(r'<div class="item card-video', s)]
        for i, st in enumerate(marks):
            en = marks[i + 1] if i + 1 < len(marks) else st + 4000
            seg = s[st:min(en, st + 4000)]
            am = re.search(r'href="[^"]*/v/([^"/]+)/"', seg)
            if not am:
                continue
            vid = am.group(1)
            if vid in seen:
                continue
            tm = re.search(r'card-video__title[^>]*>[\s\S]{0,200}?<a[^>]*>([\s\S]*?)</a>', seg)
            name = self._clean(tm.group(1)) if tm else ""
            if not name:
                continue
            pic = ""
            pm = re.search(r'data-src="([^"]+)"', seg)
            if pm:
                pic = html_lib.unescape(pm.group(1))
            else:
                pm = re.search(r'<img[^>]+src="([^"]+)"', seg)
                if pm:
                    pic = html_lib.unescape(pm.group(1))
            if pic:
                if re.search(r"/336x189/[^/]+\.jpg$", pic):
                    pic = re.sub(r"/336x189/[^/]+\.jpg$", "/preview.jpg", pic)
                if pic.startswith("//"):
                    pic = "https:" + pic
            dm = re.search(r'card-video__duration[^>]*>([^<]+)<', seg)
            dur = dm.group(1).strip() if dm else ""
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": dur,
            })
        return out

    def homeContent(self, filter=None):
        cls = [{"type_id": c[0], "type_name": c[1]} for c in CATS]
        cls += [{"type_id": "c:" + s, "type_name": n} for s, n in SLUG_CATS]
        return {"class": cls, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": []}

    @staticmethod
    def _max_page(h, base):
        nums = [int(x) for x in re.findall(re.escape(base) + r"(\d+)/", str(h or ""))]
        return max(nums) if nums else 999

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "new")
        page = int(pg) if str(pg).isdigit() else 1
        if tid.startswith("c:"):
            slug = tid[2:]
            base = "/categories/%s/" % slug
        elif tid == "hot":
            base = "/pp1/hot/"
        else:
            base = "/new/"
        path = base if page <= 1 else (base + "%d/" % page)
        h = self._fetch(path)
        cards = self._cards(h) if h else []
        if not h:
            cards = [{"vod_id": "diag", "vod_name": "亚洲素人精选 域名失效",
                      "vod_pic": "", "vod_remarks": "域名全失效"}]
        pc = self._max_page(h, base) if h else 999
        return {"list": cards, "page": page, "pagecount": pc,
                "limit": len(cards), "total": len(cards) or 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        if page > 1:
            return {"list": [], "page": page, "pagecount": 1,
                    "limit": 0, "total": 0}
        h = self._fetch("/search/%s/" % quote(kw))
        cards = self._cards(h) if h else []
        return {"list": cards, "page": 1, "pagecount": 1,
                "limit": len(cards), "total": len(cards)}

    # ---------- 详情 ----------

    def _m3u8(self, h):
        for m in re.finditer(r"https?://[^'\"\\\s<>]+\.m3u8", str(h or "")):
            u = m.group(0)
            if "/stream/" in u or "/jmpres/" in u:
                return html_lib.unescape(u)
        return ""

    @staticmethod
    def _fmt_dur(sec):
        try:
            n = int(sec)
        except Exception:
            return ""
        if n <= 0:
            return ""
        return "%d:%02d:%02d" % (n // 3600, (n % 3600) // 60, n % 60)

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip().strip("/")
        if not vid:
            return {"list": []}
        h = self._fetch("/v/%s/" % quote(vid))
        if not h:
            return {"list": [{
                "vod_id": vid, "vod_name": "亚洲素人精选", "vod_pic": "",
                "vod_content": "详情获取失败",
                "vod_play_from": "", "vod_play_url": "",
            }]}
        tm = re.search(r'<h2 class="content-details__title">([\s\S]*?)</h2>', h)
        title = self._clean(tm.group(1)) if tm else vid
        cats = []
        actor = ""
        mm = re.search(r'<div class="carousel carousel--text content-details__meta">([\s\S]*?)</div>', h)
        if mm:
            meta = mm.group(1)
            for a in re.finditer(r'<a[^>]+href="[^"]*/categories/([^"/]+)/"[^>]*>([\s\S]*?)</a>', meta):
                n = self._clean(a.group(2))
                if n and n not in cats:
                    cats.append(n)
            for a in re.finditer(r'<a[^>]+href="[^"]*/s/([^"/]+)/"[^>]*>([\s\S]*?)</a>', meta):
                n = self._clean(a.group(2))
                if n and not actor:
                    actor = n
        rd = re.search(r'<meta property="video:release_date" content="([^"]+)"', h)
        date = rd.group(1)[:10] if rd else ""
        dm = re.search(r'<meta property="video:duration" content="(\d+)"', h)
        dur = self._fmt_dur(dm.group(1)) if dm else ""
        tags = re.findall(r'<meta property="video:tag" content="([^"]*)"', h)
        tags = [html_lib.unescape(x).strip() for x in tags if x.strip()]

        pic = ""
        pm = re.search(r'<video[^>]+poster="([^"]+)"', h)
        if pm:
            pic = html_lib.unescape(pm.group(1)).replace("preview.m3u8.jpg", "preview.jpg")
        if not pic:
            om = re.search(r'<meta property="og:image" content="([^"]+)"', h)
            if om:
                pic = html_lib.unescape(om.group(1)).replace("preview.m3u8.jpg", "preview.jpg")

        m3u8 = self._m3u8(h)

        info = []
        if cats:
            info.append("分类：" + "、".join(cats))
        if actor:
            info.append("演员/上传：" + actor)
        if dur:
            info.append("时长：" + dur)
        if date:
            info.append("发布：" + date)
        if tags:
            info.append("标签：" + "、".join(tags))
        return {"list": [{
            "vod_id": vid,
            "vod_name": title or vid,
            "vod_pic": pic,
            "vod_remarks": dur,
            "type_name": cats[0] if cats else "",
            "vod_year": date[:4] if date else "",
            "vod_area": "",
            "vod_actor": actor,
            "vod_director": "",
            "vod_content": "\n".join(info),
            "vod_play_from": "在线播放" if m3u8 else "",
            "vod_play_url": ("正片$" + vid) if m3u8 else "",
        }]}

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags=None):
        slug = str(id or "").strip().strip("/")
        if "$" in slug:
            slug = slug.split("$")[-1].strip("/")
        if not slug:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        h = self._fetch("/v/%s/" % quote(slug))
        u = self._m3u8(h) if h else ""
        return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                "header": {"User-Agent": UA,
                           "Referer": (self._host or SEED[0]) + "/"}}

    def isVideoFormat(self, url):
        return ".m3u8" in str(url or "").lower()

    def manualVideoCheck(self):
        return False

    def proxy(self, param):
        return None

    def localProxy(self, param):
        return None

    def getDependence(self):
        return []

    def destroy(self):
        pass
