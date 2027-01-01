# -*- coding: utf-8 -*-
"""LissAV / LissAV国产区（madou8 站群）自建源 — 纯标准库。

同一个站的两个频道，fun.json 里用 ext 区分：
  ext 空 / "asian" -> /asian/zh-CN    （日本区，列表封面横图 cover-n.jpg）
  ext "domestic"   -> /domestic/zh-CN （国产区，竖版封面 cover.jpg）

列表  /{zone}/videos/{new-releases|recent|hot/today|hot/week|hot/month}/page/N
      /{zone}/videos/genre/{中文}/page/N
      /{zone}/videos/search/{关键词}/page/N
详情  /{zone}/video/cid/{番号}（日本区） /video/vid/{uid}（国产区）
播放  GET /{zone}/api/video/stream?video_uid=UID -> playlist[].url（多 m3u8 镜像，
      其中可能有返回 tip.ts 的失效线路，逐个探测取第一条有效）

域名池：x99dh 发布页（条目名「LissAV」/「LissAV国产区」）+ 种子，失败自动换域。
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
SEED = [
    "https://madou8.one", "https://madou8.nl", "https://lissav.sbs",
    "https://huangguo04.net", "https://huangguo03.net", "https://lissav1.com",
    "https://huangguo02.net", "https://huangguo01.net", "https://lissav.my",
    "https://madou8.pw", "https://huangguo123.com", "https://madou8.ws",
    "https://tktube.nl", "https://madou666.net", "https://tktube.vip",
    "https://mdba8.net", "https://lissav.nl", "https://lissav.one",
    "https://lissav.ws", "https://madou8.my", "https://mdba8.com",
    "https://lissav.vip", "https://javxx.sbs", "https://lissav.net",
    "https://lissav.com",
]
BASE_CATS = [
    ("new", "新作上市", "/videos/new-releases/page/%d"),
    ("recent", "最近更新", "/videos/recent/page/%d"),
    ("hot_today", "今日热门", "/videos/hot/today/page/%d"),
    ("hot_week", "本周热门", "/videos/hot/week/page/%d"),
    ("hot_month", "本月热门", "/videos/hot/month/page/%d"),
]
ASIAN_GENRES = [
    "中文字幕", "无码流出", "高清", "单体作品", "独家", "中出", "巨乳", "人妻",
    "素人", "熟女", "美少女", "口交", "薄格", "自拍", "痴女", "多人运动",
    "苗条", "骑乘", "潮吹", "4K", "NTR", "美乳", "乳交", "女高中生",
    "4小时以上", "颜射", "淫乱", "剧情", "手淫", "乱伦", "搭讪", "合集",
]
DOMESTIC_GENRES = [
    "探花", "自拍流出", "国产AV", "日本", "AI成人短剧", "麻豆传媒", "OnlyFan",
    "糖心Vlog", "蜜桃影像传媒", "香蕉视频传媒", "星空无限传媒", "杏吧传媒",
    "天美传媒", "爱豆传媒", "精东影业", "皇家华人", "果冻传媒", "萝莉社",
    "起点传媒", "大象传媒", "91制片厂", "台湾本土", "AI短剧",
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
        self._zone = "asian"
        self._prefix = "/asian/zh-CN"
        self._pub_name = "LissAV"

    def getName(self):
        return "LissAV"

    def init(self, extend=""):
        z = str(extend or "").strip().lower()
        if z.startswith("dom"):
            self._zone = "domestic"
            self._prefix = "/domestic/zh-CN"
            self._pub_name = "LissAV国产区"
        else:
            self._zone = "asian"
            self._prefix = "/asian/zh-CN"
            self._pub_name = "LissAV"
        self._host = ""
        self._ctx = None

    # ---------- 基础工具 ----------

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

    # ---------- 网络 / 域名池 ----------

    def _raw(self, url, timeout=15):
        hd = {"User-Agent": UA, "Accept": "*/*", "Cache-Control": "no-cache",
              "Accept-Language": "zh-CN,zh;q=0.9"}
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
        want = self._pub_name
        for it in (data if isinstance(data, list) else []):
            if not isinstance(it, dict):
                continue
            nm = str(it.get("name") or "").strip()
            if nm != want:
                continue
            for u in (it.get("urls") or []):
                if not isinstance(u, dict):
                    continue
                t = str(u.get("testUrl") or "")
                x = str(u.get("url") or "")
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

    def _probe_path(self):
        return self._prefix + "/videos/new-releases"

    def _discover(self):
        last = self._local_get("last")
        if last:
            h = self._raw(last + self._probe_path())
            if not self._bad(h):
                self._host = last.rstrip("/")
                return self._host
        for b in self._candidates():
            h = self._raw(b + self._probe_path())
            if not self._bad(h):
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

    def _get_json(self, path):
        if not self._host:
            self._discover()
        order = [self._host] if self._host else []
        for b in self._candidates():
            if b not in order:
                order.append(b)
        for b in order:
            t = self._raw(b + path)
            if not t:
                continue
            try:
                return json.loads(t)
            except Exception:
                continue
        return None

    # ---------- 列表 ----------

    def _cats(self):
        src = DOMESTIC_GENRES if self._zone == "domestic" else ASIAN_GENRES
        return BASE_CATS, src

    def _fixpic(self, u):
        """封面修正：站点已把 cover.jpg 换成「迁移至 9527.men」公告图，
        日本区高清封面在 cover-n.jpg；spic2/spic3 旧图床整体 302 到公告图，
        换到仍可用的 imgcdn10 同路径。国产区（storage-x527）的 cover.jpg 正常，不动。"""
        u = str(u or "")
        if not u or self._zone != "asian":
            return u
        if u.endswith("/cover.jpg"):
            u = u[:-len("cover.jpg")] + "cover-n.jpg"
        m = re.match(r"https?://spic\d+-[0-9A-Za-z.]+\.vcwinford\.cc(/.*)$", u)
        if m:
            u = "https://imgcdn10.vcwinford.cc" + m.group(1)
        return u

    def _cards(self, h):
        out, seen = [], set()
        s = str(h or "")
        marks = [m.start() for m in re.finditer(r'<div class="streamit-video-card', s)]
        for i, st in enumerate(marks):
            en = marks[i + 1] if i + 1 < len(marks) else st + 4000
            seg = s[st:min(en, st + 4000)]
            am = re.search(r'href="[^"]*/video/(?:cid|vid)/([^"]+)"', seg)
            if not am:
                continue
            vid = am.group(1).strip("/")
            if vid in seen:
                continue
            tm = re.search(r'title="([^"]+)"', seg)
            name = html_lib.unescape(tm.group(1)).strip() if tm else ""
            if not name:
                tm2 = re.search(r'alt="([^"]+)"', seg)
                name = html_lib.unescape(tm2.group(1)).strip() if tm2 else vid
            im = re.search(r'<img[^>]+src="([^"]+)"', seg)
            pic = html_lib.unescape(im.group(1)) if im else ""
            if self._zone == "asian" and pic:
                pic = pic.replace("cover-t.jpg", "cover-n.jpg")
            pic = self._fixpic(pic)
            if pic.startswith("//"):
                pic = "https:" + pic
            dur = ""
            dm = re.search(r'streamit-video-card__time[^>]*>[\s\S]{0,200}?<p[^>]*>([^<]+)</p>', seg)
            if dm:
                dur = dm.group(1).strip()
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic,
                "vod_remarks": dur,
            })
        return out

    def homeContent(self, filter=None):
        base, genres = self._cats()
        cls = [{"type_id": k, "type_name": n} for k, n, _ in base]
        cls += [{"type_id": "g:" + g, "type_name": g} for g in genres]
        return {"class": cls, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": []}

    @staticmethod
    def _max_page(h):
        m = re.search(r'data-max-page="(\d+)"', str(h or ""))
        if m:
            try:
                return max(1, int(m.group(1)))
            except Exception:
                pass
        return 999

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "new")
        page = int(pg) if str(pg).isdigit() else 1
        if tid.startswith("g:"):
            path = "%s/videos/genre/%s/page/%d" % (self._prefix, quote(tid[2:]), page)
        else:
            fmt = None
            for k, _, p in BASE_CATS:
                if k == tid:
                    fmt = p
                    break
            if not fmt:
                fmt = BASE_CATS[0][2]
            path = self._prefix + (fmt % page)
        h = self._fetch(path)
        cards = self._cards(h) if h else []
        if not h:
            cards = [{"vod_id": "diag", "vod_name": "LissAV 域名失效",
                      "vod_pic": "", "vod_remarks": "域名全失效"}]
        return {"list": cards, "page": page, "pagecount": self._max_page(h),
                "limit": len(cards), "total": len(cards) or 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        path = "%s/videos/search/%s/page/%d" % (self._prefix, quote(kw), page)
        h = self._fetch(path)
        cards = self._cards(h) if h else []
        return {"list": cards, "page": page, "pagecount": self._max_page(h),
                "limit": len(cards), "total": len(cards)}

    # ---------- 详情 ----------

    def _detail_path(self, vid):
        kind = "vid" if self._zone == "domestic" else "cid"
        return "%s/video/%s/%s" % (self._prefix, kind, quote(vid))

    def _dl_fields(self, h):
        d = {}
        for m in re.finditer(r'<div class="streamit-video-detail-meta__row">([\s\S]*?)</div>', h):
            seg = m.group(1)
            dt = re.search(r"<dt[^>]*>([\s\S]*?)</dt>", seg)
            dd = re.search(r"<dd[^>]*>([\s\S]*?)</dd>", seg)
            if not dt or not dd:
                continue
            key = self._clean(dt.group(1)).rstrip(":：")
            raw = dd.group(1)
            links = [self._clean(x) for x in re.findall(r"<a[^>]*>([\s\S]*?)</a>", raw)]
            links = [x for x in links if x]
            d[key] = links if links else self._clean(raw)
        return d

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip()
        if not vid:
            return {"list": []}
        h = self._fetch(self._detail_path(vid))
        if not h:
            return {"list": [{
                "vod_id": vid, "vod_name": "LissAV", "vod_pic": "",
                "vod_content": "详情获取失败",
                "vod_play_from": "", "vod_play_url": "",
            }]}
        tm = re.search(r'<h3[^>]*streamit-video-detail-headline[^>]*>([\s\S]*?)</h3>', h)
        title = self._clean(tm.group(1)) if tm else vid
        sm = re.search(r'<p class="streamit-video-detail-section__synopsis[^"]*">([\s\S]*?)</p>', h)
        synopsis = self._clean(sm.group(1)) if sm else ""
        d = self._dl_fields(h)

        def as_list(v):
            if isinstance(v, list):
                return v
            return [v] if v else []

        actors = as_list(d.get("女优"))
        genres = as_list(d.get("类型"))
        series = as_list(d.get("系列"))
        studio = as_list(d.get("发行商"))
        tags = as_list(d.get("标签"))
        code = d.get("番号") or ""
        if isinstance(code, list):
            code = code[0] if code else ""
        date = d.get("发行日期") or ""
        if isinstance(date, list):
            date = date[0] if date else ""
        if "标题" in d and isinstance(d.get("标题"), str) and not title:
            title = d.get("标题")

        pm = re.search(r'poster:\s*"([^"]+)"', h)
        pic = html_lib.unescape(pm.group(1)) if pm else ""
        if not pic:
            om = re.search(r'<meta property="og:image" content="([^"]+)"', h)
            pic = html_lib.unescape(om.group(1)) if om else ""
        pic = self._fixpic(pic)
        um = re.search(r'var videoUid = "([^"]+)"', h)
        uid = um.group(1) if um else vid

        info = []
        if synopsis:
            info.append(synopsis)
        meta = []
        if code:
            meta.append("番号：" + str(code))
        if date:
            meta.append("发行：" + str(date))
        if genres:
            meta.append("类型：" + "、".join(genres))
        if series:
            meta.append("系列：" + "、".join(series))
        if studio:
            meta.append("发行商：" + "、".join(studio))
        if actors:
            meta.append("女优：" + " / ".join(actors))
        if tags:
            meta.append("标签：" + "、".join(tags))
        content = "\n".join(info + meta)

        remarks = str(code) if code else (genres[0] if genres else "")
        year = str(date)[:4] if date else ""
        type_name = genres[0] if genres else ""
        return {"list": [{
            "vod_id": vid,
            "vod_name": title or vid,
            "vod_pic": pic,
            "vod_remarks": remarks,
            "type_name": type_name,
            "vod_year": year,
            "vod_area": "国产" if self._zone == "domestic" else "日本",
            "vod_actor": " / ".join(actors),
            "vod_director": "、".join(studio),
            "vod_content": content,
            "vod_play_from": "在线播放",
            "vod_play_url": "正片$" + uid,
        }]}

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags=None):
        uid = str(id or "")
        if "$" in uid:
            uid = uid.split("$")[-1]
        uid = uid.strip()
        if not uid:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        j = self._get_json("%s/api/video/stream?video_uid=%s" % (self._prefix, quote(uid)))
        urls = []
        try:
            for it in ((j or {}).get("playlist") or []):
                u = str(it.get("url") or "").strip()
                if u.startswith("//"):
                    u = "https:" + u
                if u.startswith("http") and u not in urls:
                    urls.append(u)
        except Exception:
            urls = []
        pick = ""
        for u in urls[:4]:
            t = self._raw(u, timeout=10)
            if t and "#EXTM3U" in t[:200] and "tip.ts" not in t[:800]:
                pick = u
                break
        if not pick and urls:
            pick = urls[0]
        hdr = {"User-Agent": UA, "Referer": (self._host or SEED[0]) + self._prefix + "/"}
        if not pick:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "", "header": hdr}
        return {"parse": 0, "jx": 0, "playUrl": "", "url": pick, "header": hdr}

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
