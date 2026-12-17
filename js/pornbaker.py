# -*- coding: utf-8 -*-
"""PornBaker (pornbaker.com) 自建源 v1 — 纯标准库实现。

解析要点（2026-12 实测，与 GitHub xeanalyth/xscrape 的 pornbaker_scraper.py 一致）：
  列表 <div class="video-block" data-post-id="337154">，<a class="thumb" href="/337154-slug/">，
  <img class="video-img" src|data-src="...-320x180.jpg">，<span class="title">标题</span>，
  views-number / rating / duration 三个 span。
  分页：首页 /page/N/、分类 /{slug}/page/N/、搜索 /page/N/?s=kw（第 1 页 /?s=kw），
        下一页看 <link rel="next">。
  详情 /{id}-{slug}/：H1 标题 + <script type="application/ld+json"> 里的 VideoObject
        （name/description/duration/uploadDate/thumbnailUrl/about/keywords）
        + <source title="high"/"low"> 两档 mp4 直链（页面里也有 var videoHigh / videoLow）。
  播放地址带 verify= 时效签名（过期后要重抓页面），所以播放值只传 slug，
  playerContent 每次现抓详情页取新鲜链接。站点有 Cloudflare 防护，命中拦截页会重试。
"""

import html as html_lib
import json
import re
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

HOST = "https://pornbaker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

_CAT_RAW = (
    "latest|最新,"
    "6380-korean|韩国,6352-casting|试镜,6355-compilation|合集,7-arab|阿拉伯,"
    "4-60fps|60FPS,5-amateur|素人,6-anal|肛交,8-asian|亚洲,115924-asmr|ASMR,"
    "9-babe|美女,10-babysitter|保姆,118304-bbc|BBC,11-bbw|丰满,12-big-ass|大屁股,"
    "13-big-dick|大屌,14-big-tits|大奶,81410-bisexual|双性恋,16-blonde|金发,"
    "17-blowjob|口交,18-bondage|捆绑,19-brazilian|巴西,20-british|英国,21-brunette|棕发,"
    "22-bukkake|颜射,6351-cartoon|卡通,6353-celebrity|名人,114624-uniforms|制服,"
    "6354-college|学生,6356-cosplay|角色扮演,6357-creampie|内射,6358-cuckold|绿帽,"
    "6359-cumshot|射精,3-czech|捷克,118306-deepthroat|深喉,115687-doctor|医生,"
    "6360-double-penetration|双插,6361-ebony|黑人,6362-euro|欧洲,6363-exclusive|独家,"
    "81408-facial|颜射,6364-feet|恋足,6366-fetish|恋物,81406-fingering|指交,"
    "6368-fisting|拳交,6369-french|法国,6370-funny|搞笑,6371-gangbang|群交,"
    "6372-german|德国,6373-handjob|手交,6374-hardcore|硬核,6375-hentai|里番,"
    "6382-lesbian|女同,6386-milf|熟女,6411-teen|少女,81411-transgender|变性,"
    "118303-outdoor|户外,6389-orgy|群交,6412-threesome|3P,6381-latina|拉丁,"
    "6394-pov|POV,6395-public|公共场合,6383-massage|按摩,6407-squirt|潮吹,"
    "118305-joi|JOI,6376-indian|印度,6385-mature|熟妇,6388-old-young|老少配,"
    "81409-vintage|复古"
)
CATEGORIES = []
_CAT_CN = {}
for _p in _CAT_RAW.split(","):
    _kv = _p.split("|")
    CATEGORIES.append({"type_id": _kv[0], "type_name": _kv[1]})
    _CAT_CN[_kv[0]] = _kv[1]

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
        self._cache = {}

    def getName(self):
        return "PornBaker"

    def init(self, extend=""):
        self.host = HOST
        self._cache = {}

    def _get(self, path, ttl=0):
        if not path.startswith("http"):
            path = self.host + path
        if ttl:
            hit = self._cache.get(path)
            if hit and hit[0] > time.time():
                return hit[1]
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        t = ""
        for _ in range(2):
            try:
                with urlopen(Request(path, headers=hd), timeout=25) as r:
                    t = r.read().decode("utf-8", "ignore")
            except Exception:
                t = ""
            if t and "Attention Required" not in t and "you have been blocked" not in t.lower():
                break
            t = ""
            time.sleep(1)
        if ttl and t:
            self._cache[path] = (time.time() + ttl, t)
        return t

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    def _cards(self, h):
        out = []
        seen = set()
        for chunk in re.split(r'(?=<div\s+class="video-block)', h or ""):
            if 'class="video-block' not in chunk:
                continue
            pm = re.search(r'data-post-id="(\d+)"', chunk)
            if not pm:
                continue
            pid = pm.group(1)
            if pid in seen:
                continue
            am = re.search(r'<a\s[^>]*class="[^"]*\bthumb\b[^"]*"[^>]*href="([^"]+)"', chunk)
            if not am:
                am = re.search(r'href="(https?://(?:www\.)?pornbaker\.com/' + pid + r'-[^"]+)"', chunk)
            if not am:
                continue
            link = html_lib.unescape(am.group(1)).strip()
            slug = link.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
            if not slug:
                continue
            tm = re.search(r'<span\s+class="title[^"]*">([\s\S]{0,300}?)</span>', chunk)
            if not tm:
                continue
            name = self._clean(tm.group(1))
            if not name:
                continue
            pic = ""
            im = re.search(r'<img[^>]*class="[^"]*video-img[^"]*"[^>]*>', chunk)
            if im:
                tag = im.group(0)
                dm = re.search(r'data-src="([^"]+)"', tag)
                sm = re.search(r'(?<![-a-zA-Z0-9_])src="([^"]+)"', tag)
                pic = (dm.group(1) if dm else "") or (sm.group(1) if sm else "")
            pic = html_lib.unescape(pic).strip()
            marks = []
            dm2 = re.search(r'class="duration[^"]*">\s*([^<]+?)\s*</span>', chunk)
            if dm2:
                marks.append(self._clean(dm2.group(1)))
            vm = re.search(r'class="views-number[^"]*">([\s\S]{0,160}?)</span>', chunk)
            if vm:
                v = self._clean(vm.group(1)).replace(" ", "")
                if v:
                    marks.append(v + " 次观看")
            rm = re.search(r'class="rating[^"]*">([\s\S]{0,80}?)</span>', chunk)
            if rm:
                r = self._clean(rm.group(1)).replace(" ", "")
                if r:
                    marks.append("评分 " + r)
            seen.add(pid)
            out.append({
                "vod_id": "pb:" + slug,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": " · ".join(marks),
            })
        return out

    def homeContent(self, filter=None):
        h = self._get("/", 60)
        return {"class": [dict(c) for c in CATEGORIES], "filters": {}, "list": self._cards(h)}

    def homeVideoContent(self):
        h = self._get("/", 60)
        return {"list": self._cards(h)}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        t = str(tid or "latest").strip().strip("/")
        if t in ("", "latest"):
            path = "/" if page == 1 else "/page/%d/" % page
        else:
            path = "/%s/" % t if page == 1 else "/%s/page/%d/" % (t, page)
        h = self._get(path, 60)
        cards = self._cards(h)
        if not cards:
            return {"list": [], "page": page, "pagecount": page, "limit": 0, "total": 0}
        has_next = bool(re.search(r'<link[^>]*rel="next"', h))
        return {"list": cards, "page": page,
                "pagecount": page + 1 if has_next else page,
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
        path = "/?s=" + q if page == 1 else "/page/%d/?s=%s" % (page, q)
        h = self._get(path)
        cards = self._cards(h)
        has_next = bool(re.search(r'<link[^>]*rel="next"', h))
        return {"list": cards, "page": page,
                "pagecount": page + 1 if has_next else page,
                "limit": len(cards), "total": 999999}

    @staticmethod
    def _ld_video(h):
        for m in re.finditer(r'<script[^>]*type="application/ld\+json"[^>]*>([\s\S]*?)</script>', h or ""):
            raw = m.group(1).strip()
            try:
                j = json.loads(raw)
            except Exception:
                continue
            stack = [j]
            while stack:
                node = stack.pop()
                if isinstance(node, dict):
                    ty = node.get("@type")
                    if ty == "VideoObject" or (isinstance(ty, list) and "VideoObject" in ty):
                        return node
                    for k in ("@graph", "mainEntity", "mainEntityOfPage"):
                        if k in node:
                            stack.append(node[k])
                elif isinstance(node, list):
                    stack.extend(node)
        return {}

    @staticmethod
    def _iso_dur(s):
        m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(s or ""))
        if not m:
            return ""
        try:
            d, hh, mm, ss = [int(x or 0) for x in m.groups()]
        except Exception:
            return ""
        total = d * 86400 + hh * 3600 + mm * 60 + ss
        if total <= 0:
            return ""
        h2, r = divmod(total, 3600)
        m2, s2 = divmod(r, 60)
        if h2:
            return "%d:%02d:%02d" % (h2, m2, s2)
        return "%d:%02d" % (m2, s2)

    @staticmethod
    def _labels(h, cls):
        out = []
        for m in re.finditer(r'<a\s[^>]*>', h or ""):
            tag = m.group(0)
            if cls not in tag:
                continue
            tm = re.search(r'title="([^"]*)"', tag)
            hm = re.search(r'href="https?://(?:www\.)?pornbaker\.com/((?:\d+-)?[a-z0-9-]+)/"', tag)
            name = html_lib.unescape(tm.group(1)).strip() if tm else ""
            slug = hm.group(1) if hm else ""
            if name:
                out.append((slug, name))
        return out

    def detailContent(self, ids):
        vid = str(ids[0]).strip() if ids else ""
        if vid.startswith("pb:"):
            vid = vid[3:]
        if vid.startswith("http"):
            vid = vid.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        if not vid:
            return {"list": [], "msg": "没有有效的影片 ID"}
        h = self._get("/" + quote(vid) + "/")
        if not h:
            return {"list": [], "msg": "详情页请求失败 " + vid}
        ld = self._ld_video(h)
        name = ""
        m = re.search(r"<h1[^>]*>([\s\S]{0,300}?)</h1>", h)
        if m:
            name = self._clean(m.group(1))
        if not name:
            name = self._clean(ld.get("name"))
        if not name:
            name = vid
        pic = ""
        tu = ld.get("thumbnailUrl")
        if isinstance(tu, list) and tu:
            pic = str(tu[0])
        elif isinstance(tu, str):
            pic = tu
        if not pic:
            om = re.search(r'property="og:image"\s+content="([^"]+)"', h)
            if om:
                pic = om.group(1)
        cats = self._labels(h, "label-cat-video")
        tags = self._labels(h, "label-tag-video")
        type_name = ""
        if cats:
            type_name = _CAT_CN.get(cats[0][0]) or cats[0][1]
        dur = self._iso_dur(ld.get("duration"))
        upd = str(ld.get("uploadDate") or "")
        year = upd[:4] if len(upd) >= 4 and upd[:4].isdigit() else ""
        views = ""
        try:
            for st in (ld.get("interactionStatistic") or []):
                it = st.get("interactionType") or {}
                ty = it.get("@type") if isinstance(it, dict) else it
                if ty == "WatchAction":
                    views = str(st.get("userInteractionCount") or "")
        except Exception:
            views = ""
        marks = []
        if dur:
            marks.append(dur)
        if views:
            marks.append(views + " 次观看")
        desc = self._clean(ld.get("description") or "")
        low = desc.lower()
        if "pornbaker.com" in low or "one of the hottest" in low or low.startswith("watch "):
            desc = ""
        tnames = [t[1] for t in tags]
        body = desc
        if tnames:
            body = (body + " ｜ 标签：" + "、".join(tnames)) if body else ("标签：" + "、".join(tnames))
        return {"list": [{
            "vod_id": "pb:" + vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": " · ".join(marks),
            "type_name": type_name,
            "vod_year": year,
            "vod_area": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": body,
            "vod_play_from": "PornBaker",
            "vod_play_url": "正片$pb:" + vid,
        }]}

    def _sources(self, h):
        out = []
        seen = set()

        def add(nm, url):
            url = html_lib.unescape(str(url or "")).strip()
            if not url or url in seen:
                return
            seen.add(url)
            out.append({"n": nm, "v": url})

        h = h or ""
        m = re.search(r'var\s+videoHigh\s*=\s*"([^"]+)"', h)
        if m:
            add("高清", m.group(1))
        m = re.search(r'var\s+videoLow\s*=\s*"([^"]+)"', h)
        if m:
            add("标清", m.group(1))
        if not out:
            for m in re.finditer(r"<source\b[^>]*>", h):
                tag = m.group(0)
                sm = re.search(r'\bsrc="([^"]+)"', tag)
                if not sm:
                    continue
                tm = re.search(r'\btitle="([^"]*)"', tag)
                cm = tm.group(1).strip().lower() if tm else ""
                if cm == "high":
                    nm = "高清"
                elif cm == "low":
                    nm = "标清"
                elif cm:
                    nm = cm
                else:
                    nm = "播放"
                add(nm, sm.group(1))
        return out

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "").strip()
        if "$" in u:
            u = u.split("$")[-1]
        if u.startswith("pb:"):
            slug = u[3:].strip()
            if slug:
                h = self._get("/" + quote(slug) + "/")
                vals = self._sources(h)
                if vals:
                    hdr = {"User-Agent": UA, "Referer": self.host + "/" + quote(slug) + "/"}
                    if len(vals) > 1:
                        return {"parse": 0, "jx": 0, "playUrl": "",
                                "url": {"values": vals, "position": 0}, "header": hdr}
                    return {"parse": 0, "jx": 0, "playUrl": "",
                            "url": vals[0]["v"], "header": hdr}
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "",
                    "msg": "没有取到播放地址 " + u, "header": {}}
        if u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                    "header": {"User-Agent": UA, "Referer": self.host + "/"}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                "header": {"Referer": self.host + "/"}}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".mp4" in u or ".m3u8" in u

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def getDependence(self):
        return []

    def destroy(self):
        self._cache = {}
