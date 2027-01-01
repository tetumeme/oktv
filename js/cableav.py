# -*- coding: utf-8 -*-
"""CableAV（cableav 站群）自建源 — 纯标准库。

列表  /t/{分类}?page=N（36 条/页）
搜索  /api/search/suggest?q=关键词（JSON）
详情  /v/{id}   JSON-LD + dl.wi-facts（作者/日期/时长/分类/清晰度）+ 标签
播放  详情页 iframe -> /player?video=/play/xxx.m3u8；
      player 页里 `var __J="https://cdn..."` 是流媒体前缀，拼出 m3u8

域名池：x99dh 发布页（条目「CableAV」）+ 种子，失败自动换域。
"""

import base64
import html as html_lib
import json
import re
import ssl
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urlparse
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
COOKIE = "x-index-auth=authed"
PUBLISH = ["https://x99dh.github.io/", "https://99dh.ws/", "https://99dh.site/"]
PUB_TTL = 12 * 3600
PUB_NAME = "CableAV"
SEED = ["https://cableav.one", "https://cableav.men"]
CATS = [
    ("latest", "最近更新", ["latest"]),
    ("hot", "热门排行", ["hot"]),
    ("zplc", "自拍精选", ["自拍流出", "自拍流出精选"]),
    ("zplc2", "自拍流出", ["自拍流出"]),
    ("gc", "国产AV", ["国产AV"]),
    ("wh", "网红直播", ["网红直播"]),
    ("th", "探花", ["探花"]),
    ("of", "OnlyFans", ["OnlyFans"]),
    ("jp", "日本AV", ["日本AV"]),
    ("jpym", "日本有码", ["日本AV", "日本有码"]),
    ("jpwm", "日本无码", ["日本AV", "日本无码"]),
]
CAT_MAP = dict((c[0], c[2]) for c in CATS)
DEFAULT_CDN = "https://jre1hpwb9pirlilg9q.vcdenet10.cc"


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
        return "CableAV"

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
            if str(it.get("name") or "").strip().lower() != PUB_NAME.lower():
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
            if not self._bad(self._raw(last + "/t/latest")):
                self._host = last.rstrip("/")
                return self._host
        for b in self._candidates():
            if not self._bad(self._raw(b + "/t/latest")):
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

    def _fixpic(self, u):
        """图床修正：lirober.com 已不提供图片（返回 tip.ts 占位），
        统一改走站内 /uploads/ 相对路径。"""
        u = str(u or "").strip()
        if not u:
            return u
        m = re.match(r"https?://[^/]+(/uploads/.+)$", u)
        if m:
            return (self._host or SEED[0]) + m.group(1)
        return u

    def _cards(self, h):
        out, seen = [], set()
        s = str(h or "")
        marks = [m.start() for m in re.finditer(r'<article[^>]*class="post-item', s)]
        for i, st in enumerate(marks):
            en = marks[i + 1] if i + 1 < len(marks) else st + 9000
            seg = s[st:min(en, st + 9000)]
            am = re.search(r'href="/v/(\d+)"', seg)
            if not am:
                continue
            vid = am.group(1)
            if vid in seen:
                continue
            tm = re.search(r'title="([^"]*)"', seg)
            name = html_lib.unescape(tm.group(1)).strip() if tm else ""
            if not name:
                tm = re.search(r"<h3[^>]*>[\s\S]*?<a[^>]*>([\s\S]*?)</a>", seg)
                name = self._clean(tm.group(1)) if tm else ""
            pic = ""
            pm = re.search(r'data-src="([^"]+)"', seg)
            if pm and "placeholder" not in pm.group(1):
                pic = html_lib.unescape(pm.group(1))
            if not pic:
                pm = re.search(r'<img[^>]+src="([^"]+)"', seg)
                if pm and "placeholder" not in pm.group(1):
                    pic = html_lib.unescape(pm.group(1))
            pic = self._fixpic(pic)
            dur = ""
            dm = re.search(r'duration-text[^>]*>([^<]+)<', seg)
            if dm:
                dur = dm.group(1).strip()
            qm = re.search(r'category-item[^>]*>(\d+p)<', seg)
            q = qm.group(1) if qm else ""
            yr = ""
            ym = re.search(r'datetime="(\d{4})', seg)
            if ym:
                yr = ym.group(1)
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic,
                "vod_remarks": " · ".join(x for x in (dur, q) if x),
                "vod_year": yr,
            })
        return out

    def homeContent(self, filter=None):
        cls = [{"type_id": c[0], "type_name": c[1]} for c in CATS]
        return {"class": cls, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "latest")
        page = int(pg) if str(pg).isdigit() else 1
        parts = CAT_MAP.get(tid) or CAT_MAP["latest"]
        path = "/t/" + "/".join(quote(x) for x in parts)
        if page > 1:
            path += "?page=%d" % page
        h = self._fetch(path)
        cards = self._cards(h) if h else []
        if not h:
            cards = [{"vod_id": "diag", "vod_name": "CableAV 域名失效",
                      "vod_pic": "", "vod_remarks": "域名全失效"}]
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": len(cards) or 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        if not self._host:
            self._discover()
        base = self._host or SEED[0]
        t = self._raw(base + "/api/search/suggest?q=" + quote(kw))
        out = []
        try:
            j = json.loads(t)
            for v in (j.get("videos") or []):
                vid = str(v.get("id") or "")
                if not vid:
                    continue
                thumb = str(v.get("thumb") or "")
                if thumb.startswith("/"):
                    thumb = base + thumb
                thumb = self._fixpic(thumb)
                out.append({
                    "vod_id": vid,
                    "vod_name": str(v.get("title") or vid),
                    "vod_pic": thumb,
                    "vod_remarks": " · ".join(
                        x for x in (str(v.get("duration") or ""), str(v.get("quality") or "")) if x),
                })
        except Exception:
            out = []
        return {"list": out, "page": 1, "pagecount": 1,
                "limit": len(out), "total": len(out)}

    # ---------- 详情 ----------

    def _jsonld(self, h):
        objs = []
        for m in re.finditer(r'<script[^>]+type="application/ld\+json"[^>]*>([\s\S]*?)</script>', h):
            try:
                j = json.loads(m.group(1).strip())
            except Exception:
                continue
            if isinstance(j, dict) and isinstance(j.get("@graph"), list):
                objs += j["@graph"]
            elif isinstance(j, list):
                objs += j
            else:
                objs.append(j)
        for o in objs:
            if isinstance(o, dict) and str(o.get("@type") or "") in ("VideoObject",):
                return o
        return {}

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip()
        if not vid:
            return {"list": []}
        h = self._fetch("/v/" + quote(vid))
        if not h:
            return {"list": [{
                "vod_id": vid, "vod_name": "CableAV", "vod_pic": "",
                "vod_content": "详情获取失败",
                "vod_play_from": "", "vod_play_url": "",
            }]}
        ld = self._jsonld(h)
        tm = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", h)
        title = self._clean(tm.group(1)) if tm else str(ld.get("name") or vid)
        if not title:
            title = str(ld.get("name") or vid)
        desc = self._clean(str(ld.get("description") or ""))
        date = str(ld.get("uploadDate") or "")[:10]
        thumb = ""
        tu = ld.get("thumbnailUrl")
        if isinstance(tu, list) and tu:
            thumb = str(tu[0])
        elif isinstance(tu, str):
            thumb = tu
        embed = str(ld.get("embedUrl") or "")
        if not embed:
            em = re.search(r'<iframe[^>]+src="(/player\?[^"]+)"', h)
            if em:
                embed = em.group(1)
        if embed.startswith("/"):
            embed = (self._host or SEED[0]) + embed
        thumb = self._fixpic(thumb)

        facts = {}
        for m in re.finditer(r"<dt[^>]*>([\s\S]*?)</dt>\s*<dd[^>]*>([\s\S]*?)</dd>", h):
            k = self._clean(m.group(1))
            v = self._clean(m.group(2))
            if k:
                facts[k] = v
        tags = []
        km = re.search(r'<div class="wi-kw">([\s\S]*?)</div>', h)
        if km:
            tags = [self._clean(x) for x in re.findall(r"<a[^>]*>([\s\S]*?)</a>", km.group(1))]
            tags = [x for x in tags if x]
        actor = facts.get("作者 / 主演") or facts.get("作者/主演") or ""
        cat = facts.get("分类") or ""
        dur = facts.get("时长") or ""
        quality = facts.get("清晰度") or ""

        info = []
        if desc:
            info.append(desc)
        for k in ("作者 / 主演", "上架日期", "时长", "分类", "清晰度"):
            if facts.get(k):
                info.append(k + "：" + facts[k])
        if tags:
            info.append("标签：" + "、".join(tags))
        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": thumb,
            "vod_remarks": " · ".join(x for x in (dur, quality) if x),
            "type_name": cat,
            "vod_year": date[:4] if date else "",
            "vod_area": "国产",
            "vod_actor": actor,
            "vod_director": "",
            "vod_content": "\n".join(info),
            "vod_play_from": "在线播放" if embed else "",
            "vod_play_url": ("正片$" + embed) if embed else "",
        }]}

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        u = html_lib.unescape(u).strip()
        if not u:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        if not u.startswith("http"):
            u = (self._host or SEED[0]) + "/" + u.lstrip("/")
        video = ""
        try:
            q = parse_qs(urlparse(u).query)
            video = (q.get("video") or [""])[0]
        except Exception:
            video = ""
        if not video:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                    "header": {"User-Agent": UA, "Referer": (self._host or SEED[0]) + "/"}}
        if video.startswith("http"):
            m3u8 = video
        else:
            ph = self._raw(u)
            jm = re.search(r'var\s+__J\s*=\s*"([^"]+)"', ph)
            cdn = jm.group(1) if jm else DEFAULT_CDN
            m3u8 = cdn.rstrip("/") + (video if video.startswith("/") else "/" + video)
        return {"parse": 0, "jx": 0, "playUrl": "", "url": m3u8,
                "header": {"User-Agent": UA, "Referer": (self._host or SEED[0]) + "/"}}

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
