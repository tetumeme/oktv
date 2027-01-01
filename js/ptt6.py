# -*- coding: utf-8 -*-
"""三级片资源，稀缺资源（ptt6 站群）自建源 — 纯标准库。

列表  /p/{分类ID}?page=N（1 电影 / 3 电视剧 / 4 动漫 / 2 综艺 / 66 短剧 / 53 体育）
搜索  /node/search?keyword=关键词（站群当前对搜索页返回维护页，可用时自动生效）
详情  /{id}   JSON-LD VideoObject（简介/年份/时长/m3u8）+ 线路 tab + a.seq 选集
播放  /{id}/{集}/{线路} 页面 <source src="…m3u8">

域名池：x99dh 发布页（条目「三级片资源，稀缺资源」）+ 种子，失败自动换域。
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
PUB_NAME = "三级片资源，稀缺资源"
SEED = [
    "https://ptt6.com", "https://ptt03.net", "https://ptt03.com", "https://ptt2.my",
    "https://ptt01.com", "https://ptt02.nl", "https://ptt02.cc", "https://ptt02.net",
    "https://ptt2.nl", "https://ptt02.com", "https://ptt2.art", "https://ptt2.one",
    "https://ptt01.ws", "https://ptt2.top",
]
CATS = [
    ("movie", "电影", "/p/1"),
    ("tv", "电视剧", "/p/3"),
    ("anime", "动漫", "/p/4"),
    ("variety", "综艺", "/p/2"),
    ("duanju", "短剧", "/p/66"),
    ("sports", "体育", "/p/53"),
]
CAT_MAP = dict((c[0], c[2]) for c in CATS)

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
        return "三级片资源"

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
        for k in ("站点维护中", "x-index-auth", "页面未找到", "頁面未找到",
                  "继续继续访问", "Continue\" to enter"):
            if k in s:
                return True
        return False

    def _raw(self, url, timeout=15):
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
            if not self._bad(self._raw(last + "/p/1")):
                self._host = last.rstrip("/")
                return self._host
        for b in self._candidates():
            if not self._bad(self._raw(b + "/p/1")):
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
        marks = [m.start() for m in re.finditer(r'<div class="col-[^"]*\bitem\b[^"]*"', s)]
        for i, st in enumerate(marks):
            en = marks[i + 1] if i + 1 < len(marks) else st + 3000
            seg = s[st:min(en, st + 3000)]
            am = re.search(r'href="/(\d+)"', seg)
            if not am:
                continue
            vid = am.group(1)
            if vid in seen:
                continue
            im = re.search(r"<img[^>]+src=\"([^\"]+)\"", seg)
            pic = html_lib.unescape(im.group(1)) if im else ""
            tm = re.search(r'alt="([^"]*)"', seg)
            name = html_lib.unescape(tm.group(1)).strip() if tm else ""
            if not name:
                tm = re.search(r'<div class=[\'"]lines lines2[\'"]>\s*<a[^>]*>([\s\S]*?)</a>', seg)
                name = self._clean(tm.group(1)) if tm else ""
            if not name or name.startswith("data:image"):
                continue
            ym = re.search(r'badge text-bg-dark[^>]*>([^<]+)', seg)
            year = ym.group(1).strip().rstrip("年") if ym else ""
            rm = re.search(r'badge text-bg-success[^>]*>([^<]+)', seg)
            remark = self._clean(rm.group(1)) if rm else ""
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": remark,
                "vod_year": year,
            })
        return out

    def homeContent(self, filter=None):
        cls = [{"type_id": c[0], "type_name": c[1]} for c in CATS]
        return {"class": cls, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "movie")
        page = int(pg) if str(pg).isdigit() else 1
        base = CAT_MAP.get(tid) or CAT_MAP["movie"]
        path = "%s?page=%d" % (base, page)
        h = self._fetch(path)
        cards = self._cards(h) if h else []
        if not h:
            cards = [{"vod_id": "diag", "vod_name": "三级片资源 域名失效",
                      "vod_pic": "", "vod_remarks": "域名全失效"}]
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": len(cards) or 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        if not self._host:
            self._discover()
        base = self._host or SEED[0]
        h = self._raw(base + "/node/search?keyword=%s" % quote(kw), timeout=20)
        cards = self._cards(h) if h and not self._bad(h) else []
        return {"list": cards, "page": page, "pagecount": 1,
                "limit": len(cards), "total": len(cards)}

    # ---------- 详情 ----------

    @staticmethod
    def _iso_dur(s):
        m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(s or ""))
        if not m:
            return 0
        try:
            return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)
        except Exception:
            return 0

    @staticmethod
    def _fmt_dur(sec):
        if sec <= 0:
            return ""
        return "%d:%02d:%02d" % (sec // 3600, (sec % 3600) // 60, sec % 60)

    def _jsonld(self, h):
        for m in re.finditer(r'<script[^>]+type="application/ld\+json"[^>]*>([\s\S]*?)</script>', h):
            try:
                j = json.loads(m.group(1).strip())
            except Exception:
                continue
            if isinstance(j, dict) and j.get("@type") == "VideoObject":
                return j
        return {}

    @staticmethod
    def _source_src(h):
        m = re.search(r'<source[^>]+src="([^"]+)"', str(h or ""))
        return html_lib.unescape(m.group(1)) if m else ""

    def _episodes(self, h, vid):
        out, seen = [], set()
        for m in re.finditer(r'<a[^>]+class="seq[^"]*"[^>]*href="([^"]+)"[^>]*>([^<]*)</a>', h):
            href = html_lib.unescape(m.group(1)).strip()
            label = self._clean(m.group(2)) or ""
            if not href or href in seen:
                continue
            seen.add(href)
            if not label or label.isdigit():
                nm = "第%s集" % (label or str(len(out) + 1))
            else:
                nm = label
            out.append((nm, href))
        return out

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip().strip("/")
        if not vid:
            return {"list": []}
        h = self._fetch("/" + quote(vid))
        if not h:
            return {"list": [{
                "vod_id": vid, "vod_name": "三级片资源", "vod_pic": "",
                "vod_content": "详情获取失败",
                "vod_play_from": "", "vod_play_url": "",
            }]}
        ld = self._jsonld(h)
        title = str(ld.get("name") or "").strip()
        if not title:
            tm = re.search(r"<title>([\s\S]*?)</title>", h)
            title = self._clean(tm.group(1)).split(" - ")[0] if tm else vid
        desc = self._clean(str(ld.get("description") or ""))
        if not desc:
            dm = re.search(r'<meta name="description" content="([^"]*)"', h)
            desc = html_lib.unescape(dm.group(1)) if dm else ""
        thumb = html_lib.unescape(str(ld.get("thumbnailUrl") or ""))
        if not thumb:
            om = re.search(r'<meta property="og:image" content="([^"]+)"', h)
            thumb = html_lib.unescape(om.group(1)) if om else ""
        upload = str(ld.get("uploadDate") or "")[:10]
        dur_sec = self._iso_dur(ld.get("duration"))
        dur = self._fmt_dur(dur_sec)

        eps = self._episodes(h, vid)
        if not eps:
            src = self._source_src(h) or str(ld.get("contentUrl") or "")
            if src:
                eps = [("正片", "/" + quote(vid))]
        play_url = "#".join("%s$%s" % (nm, href) for nm, href in eps)

        info = []
        if desc:
            info.append(desc)
        if upload:
            info.append("发布：" + upload)
        if dur:
            info.append("时长：" + dur)
        return {"list": [{
            "vod_id": vid,
            "vod_name": title or vid,
            "vod_pic": thumb,
            "vod_remarks": dur,
            "type_name": "",
            "vod_year": upload[:4] if upload else "",
            "vod_area": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": "\n".join(info),
            "vod_play_from": "在线播放" if eps else "",
            "vod_play_url": play_url,
        }]}

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        u = html_lib.unescape(u).strip()
        if not u:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        if u.startswith("http"):
            url = u
        else:
            url = (self._host or SEED[0]) + "/" + u.lstrip("/")
        h = self._raw(url, timeout=20)
        src = self._source_src(h) if h else ""
        if not src:
            return {"parse": 1, "jx": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA, "Referer": (self._host or SEED[0]) + "/"}}
        return {"parse": 0, "jx": 0, "playUrl": "", "url": src,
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
