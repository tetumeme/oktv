# -*- coding: utf-8 -*-
"""18AV 自建 Python 源 — 纯标准库（原 csp_GM/18av.user.js 迁移，加域名池）。

列表  /zh/{tid}_list/all/{页码}.html
搜索  /zh/?search_keyword=关键词&search_type=fc&op=search
详情  /zh/{vid}   （vid 形如 chinese_content/323691/SNOS-130.html）
播放  详情页 mvarr 数组里的密文经 AES-128-CBC 解密得 id，
      请求 /js/player/play.php?numresolution=分辨率&id=xxx，
      从 videoSources 拿到多档 m3u8（1080P / 720P …，默认最高档）

域名池：x99dh 发布页（条目「18av」）+ 种子，失败自动换域。
"""

import base64
import html as html_lib
import json
import re
import ssl
import struct
import time
from urllib.error import HTTPError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
COOKIE = "x-index-auth=authed"
PUBLISH = ["https://x99dh.github.io/", "https://99dh.ws/", "https://99dh.site/"]
PUB_TTL = 12 * 3600
PUB_NAME = "18av"
SEED = [
    "https://www.18av1.net", "https://www.18av02.com", "https://www.18av01.cc",
    "https://www.18av.ws", "https://www.18av.pw", "https://www.18av01.net",
    "https://www.18av.nl",
]
CATS = [
    ("chinese", "中文字幕"),
    ("censored", "有码AV"),
    ("uncensored", "无码AV"),
    ("amateurjav", "素人AV"),
    ("animation", "H动画"),
    ("dt", "国产自拍"),
]

# ---------- AES-128-CBC 解密（纯 Python，标准库无 Crypto） ----------


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        if a & 0x80:
            a = ((a << 1) ^ 0x1B) & 0xFF
        else:
            a = (a << 1) & 0xFF
        b >>= 1
    return p & 0xFF


def _tables():
    exp = [0] * 512
    lg = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        lg[x] = i
        x ^= _gmul(x, 2)
    for i in range(255, 512):
        exp[i] = exp[i - 255]

    def inv(a):
        return 0 if a == 0 else exp[255 - lg[a]]

    sb = [0] * 256
    for a in range(256):
        b = inv(a)
        s = b
        for _ in range(4):
            b = ((b << 1) | (b >> 7)) & 0xFF
            s ^= b
        sb[a] = s ^ 0x63
    isb = [0] * 256
    for i, v in enumerate(sb):
        isb[v] = i
    t0 = [0] * 256
    t1 = [0] * 256
    t2 = [0] * 256
    t3 = [0] * 256
    for i in range(256):
        s = isb[i]
        v = ((_gmul(s, 14) << 24) | (_gmul(s, 9) << 16) |
             (_gmul(s, 13) << 8) | _gmul(s, 11)) & 0xFFFFFFFF
        t0[i] = v
        t1[i] = ((v >> 16) | (v << 16)) & 0xFFFFFFFF
        t2[i] = ((v >> 24) | (v << 8)) & 0xFFFFFFFF
        t3[i] = ((v >> 8) | (v << 24)) & 0xFFFFFFFF
    return sb, isb, t0, t1, t2, t3


SBOX, ISB, TD0, TD1, TD2, TD3 = _tables()


def _expand(key):
    w = list(struct.unpack(">4I", key))
    rc = 1
    for i in range(4, 44):
        t = w[i - 1]
        if i % 4 == 0:
            t = ((t << 8) | (t >> 24)) & 0xFFFFFFFF
            t = ((SBOX[t >> 24] << 24) | (SBOX[(t >> 16) & 255] << 16) |
                 (SBOX[(t >> 8) & 255] << 8) | SBOX[t & 255])
            t ^= rc << 24
            rc = _gmul(rc, 2)
        w.append(w[i - 4] ^ t)
    return w


def _imc(w):
    a0 = (w >> 24) & 255
    a1 = (w >> 16) & 255
    a2 = (w >> 8) & 255
    a3 = w & 255
    return (((_gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)) << 24) |
            ((_gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)) << 16) |
            ((_gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)) << 8) |
            (_gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)))


def _dec_key(w):
    d = list(w)
    for r in range(1, 10):
        for i in range(4):
            d[4 * r + i] = _imc(d[4 * r + i])
    return d


def aes_cbc_dec(key, iv, data):
    """AES-128-CBC (PKCS7) 解密，key/iv 为 16 字节 ASCII。"""
    if not data or len(data) % 16:
        return b""
    k = _dec_key(_expand(key))
    ivw = struct.unpack(">4I", iv)
    out = bytearray(len(data))
    t0, t1, t2, t3 = TD0, TD1, TD2, TD3
    isb = ISB
    p0, p1, p2, p3 = ivw
    unpack = struct.unpack_from
    pack = struct.pack_into
    for off in range(0, len(data), 16):
        c0, c1, c2, c3 = unpack(">4I", data, off)
        s0 = c0 ^ k[40]
        s1 = c1 ^ k[41]
        s2 = c2 ^ k[42]
        s3 = c3 ^ k[43]
        for r in range(9, 0, -1):
            b = r * 4
            a0 = t0[s0 >> 24] ^ t3[(s3 >> 16) & 255] ^ t1[(s2 >> 8) & 255] ^ t2[s1 & 255] ^ k[b]
            a1 = t0[s1 >> 24] ^ t3[(s0 >> 16) & 255] ^ t1[(s3 >> 8) & 255] ^ t2[s2 & 255] ^ k[b + 1]
            a2 = t0[s2 >> 24] ^ t3[(s1 >> 16) & 255] ^ t1[(s0 >> 8) & 255] ^ t2[s3 & 255] ^ k[b + 2]
            a3 = t0[s3 >> 24] ^ t3[(s2 >> 16) & 255] ^ t1[(s1 >> 8) & 255] ^ t2[s0 & 255] ^ k[b + 3]
            s0, s1, s2, s3 = a0, a1, a2, a3
        d0 = ((isb[s0 >> 24] << 24) | (isb[(s3 >> 16) & 255] << 16) |
              (isb[(s2 >> 8) & 255] << 8) | isb[s1 & 255]) ^ k[0]
        d1 = ((isb[s1 >> 24] << 24) | (isb[(s0 >> 16) & 255] << 16) |
              (isb[(s3 >> 8) & 255] << 8) | isb[s2 & 255]) ^ k[1]
        d2 = ((isb[s2 >> 24] << 24) | (isb[(s1 >> 16) & 255] << 16) |
              (isb[(s0 >> 8) & 255] << 8) | isb[s3 & 255]) ^ k[2]
        d3 = ((isb[s3 >> 24] << 24) | (isb[(s2 >> 16) & 255] << 16) |
              (isb[(s1 >> 8) & 255] << 8) | isb[s0 & 255]) ^ k[3]
        pack(">4I", out, off, d0 ^ p0, d1 ^ p1, d2 ^ p2, d3 ^ p3)
        p0, p1, p2, p3 = c0, c1, c2, c3
    pad = out[-1]
    if 1 <= pad <= 16:
        del out[-pad:]
    return bytes(out)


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
        return "18AV"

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

    def _probe_path(self):
        return "/zh/chinese_list/all/1.html"

    def _discover(self):
        last = self._local_get("last")
        if last:
            if not self._bad(self._raw(last + self._probe_path())):
                self._host = last.rstrip("/")
                return self._host
        for b in self._candidates():
            if not self._bad(self._raw(b + self._probe_path())):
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
        for m in re.finditer(r"<div class=['\"]post\s[^'\"]*['\"][\s\S]{0,5000}?</h3>", s):
            seg = m.group(0)
            hm = re.search(r'href="[^"]*?/zh/([a-z_]+_content/\d+/[^"]+\.html)"', seg)
            if not hm:
                continue
            vid = hm.group(1)
            if vid in seen:
                continue
            tm = re.search(r"<h3[^>]*>[\s\S]*?<a[^>]*>([\s\S]*?)</a>", seg)
            name = self._clean(tm.group(1)) if tm else ""
            if not name:
                continue
            pm = re.search(r"<img[^>]+src=['\"]([^'\"]+)['\"]", seg)
            pic = html_lib.unescape(pm.group(1)) if pm else ""
            if pic.startswith("//"):
                pic = "https:" + pic
            dm = re.search(r"class=['\"]meta['\"]>([^<]*)", seg)
            date = self._clean(dm.group(1)) if dm else ""
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": "",
                "vod_year": date.replace("/", "-")[:4] if date else "",
            })
        return out

    def homeContent(self, filter=None):
        cls = [{"type_id": k, "type_name": n} for k, n in CATS]
        return {"class": cls, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "censored")
        page = int(pg) if str(pg).isdigit() else 1
        if tid not in dict(CATS):
            tid = "censored"
        h = self._fetch("/zh/%s_list/all/%d.html" % (tid, page))
        cards = self._cards(h) if h else []
        pc = 999
        if h:
            nums = [int(x) for x in re.findall(r"/zh/%s_list/all/(\d+)\.html" % re.escape(tid), h)]
            if nums:
                pc = max(nums)
        if not h:
            cards = [{"vod_id": "diag", "vod_name": "18AV 域名失效",
                      "vod_pic": "", "vod_remarks": "域名全失效"}]
        return {"list": cards, "page": page, "pagecount": pc,
                "limit": len(cards), "total": len(cards) or 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        h = self._fetch("/zh/?search_keyword=%s&search_type=fc&op=search" % quote(kw))
        cards = self._cards(h) if h else []
        return {"list": cards, "page": 1, "pagecount": 1,
                "limit": len(cards), "total": len(cards)}

    # ---------- 详情 ----------

    @staticmethod
    def _pick_str(h, name, dflt):
        m = re.search(r"var\s+%s\s*=\s*'([^']+)'" % name, h)
        if not m:
            return dflt
        v = m.group(1)
        return v if len(v) == 16 else dflt

    @staticmethod
    def _pick_num(h, name, dflt):
        m = re.search(r"%s=(\d+)" % name, h)
        if not m:
            return dflt
        try:
            return int(m.group(1))
        except Exception:
            return dflt

    def _unwrap(self, cipher, key, iv, radix, xor_k):
        try:
            sep = chr(radix + 97)
            parts = str(cipher).split(sep)
            raw = bytes((int(p, radix) ^ xor_k) & 0xFF for p in parts if p != "")
            b64 = raw.decode("ascii", "ignore")
            b64 += "=" * (-len(b64) % 4)
            ct = base64.b64decode(b64)
            pt = aes_cbc_dec(key, iv, ct)
            return pt.decode("utf-8", "ignore").strip()
        except Exception:
            return ""

    def _detail_fields(self, h):
        d = {}
        for name in ("番號", "影片時長", "導演", "發行商", "製作商", "影片類別", "網站發佈"):
            m = re.search(
                r"<li class=['\"]posts-headline['\"]>\s*%s\s*[:：]?\s*</li>\s*"
                r"<li class=['\"]posts-message['\"]>([\s\S]*?)</li>" % name, h)
            if not m:
                continue
            raw = m.group(1)
            links = [self._clean(x) for x in re.findall(r"<a[^>]*>([\s\S]*?)</a>", raw)]
            links = [x for x in links if x]
            d[name] = links if links else [self._clean(raw)]
        actors = []
        im = h.find("女優")
        if im >= 0:
            seg = h[im:im + 6000]
            for a in re.finditer(r"<p>\s*<a[^>]*>([\s\S]*?)</a>\s*</p>", seg):
                nm = self._clean(a.group(1))
                if nm and nm not in actors:
                    actors.append(nm)
        d["女優"] = actors
        d["日期"] = ""
        raw_date = d.get("網站發佈") or []
        if raw_date:
            dm = re.search(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date[0] or "")
            if dm:
                d["日期"] = dm.group(0)
        return d

    def _sources(self, h):
        """解析详情页 mvarr → play.php → videoSources，返回按画质降序的 [(name, url)]。"""
        key = self._pick_str(h, "argdeqweqweqwe", "06e7747100b4def0")
        iv = self._pick_str(h, "hdddedg252", "fa57fbf150ffdf94")
        radix = self._pick_num(h, "hcdeedg252", 3)
        xor_k = self._pick_num(h, "hadeedg252", 14)
        if radix > 25:
            radix = radix % 25
        pairs = []
        for m in re.finditer(
                r"\[\s*'(a_iframe_id_[^']*)'\s*,\s*'([^']+)'[\s\S]{0,500}?"
                r"'(//[^']*play\.php\?numresolution=(\d+)&id=)'", h):
            cipher = m.group(2)
            prefix = m.group(3)
            res = int(m.group(4)) if m.group(4).isdigit() else 0
            pairs.append((res, prefix, cipher))
        found = {}
        for res, prefix, cipher in pairs:
            pid = self._unwrap(cipher, key.encode("ascii", "ignore"),
                               iv.encode("ascii", "ignore"), radix, xor_k)
            if not pid:
                continue
            url = ("https:" + prefix + quote(pid)) if prefix.startswith("//") else (prefix + quote(pid))
            ph = self._raw(url, timeout=20)
            if not ph:
                continue
            for sm in re.finditer(
                    r"\{\s*src\s*:\s*'([^']+)'\s*,\s*type\s*:\s*'[^']*'\s*,\s*size\s*:\s*(\d+)\s*\}",
                    ph):
                src = sm.group(1)
                size = int(sm.group(2)) if sm.group(2).isdigit() else res
                if src.startswith("//"):
                    src = "https:" + src
                if src.startswith("http"):
                    found.setdefault(src, size)
        out = sorted(found.items(), key=lambda kv: kv[1], reverse=True)
        return [(kv[1], kv[0]) for kv in out]

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip()
        if not vid:
            return {"list": []}
        h = self._fetch("/zh/" + vid.lstrip("/"))
        if not h:
            return {"list": [{
                "vod_id": vid, "vod_name": "18AV", "vod_pic": "",
                "vod_content": "详情获取失败",
                "vod_play_from": "", "vod_play_url": "",
            }]}
        tm = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", h)
        title = self._clean(tm.group(1)) if tm else vid
        if not title:
            title = vid
        d = self._detail_fields(h)
        code = (d.get("番號") or [""])[0]
        duration = (d.get("影片時長") or [""])[0]
        director = (d.get("導演") or [""])[0]
        maker = (d.get("發行商") or [""])[0] or (d.get("製作商") or [""])[0]
        cats = d.get("影片類別") or []
        actors = d.get("女優") or []
        date = d.get("日期") or ""
        pm = re.search(r'<div id="player-wrap"[^>]*>\s*<img[^>]+src=[\'"]([^\'"]+)[\'"]', h)
        pic = html_lib.unescape(pm.group(1)) if pm else ""
        if not pic:
            pm = re.search(r'<meta property="og:image" content="([^"]+)"', h)
            pic = html_lib.unescape(pm.group(1)) if pm else ""

        srcs = self._sources(h)
        eps2 = []
        for size, url in srcs:
            e = "%dP$%s" % (size, url)
            if e not in eps2:
                eps2.append(e)
        play_url = "#".join(eps2)

        info = []
        if code:
            info.append("番号：" + code)
        if duration:
            info.append("时长：" + duration)
        if date:
            info.append("发行：" + date)
        if director:
            info.append("导演：" + director)
        if maker:
            info.append("片商：" + maker)
        if cats:
            info.append("类别：" + "、".join(cats))
        if actors:
            info.append("女优：" + " / ".join(actors))
        if not srcs:
            info.append("未解析到播放地址")
        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_remarks": " · ".join(x for x in (duration, cats[0] if cats else "") if x),
            "type_name": cats[0] if cats else "",
            "vod_year": date[:4] if date else "",
            "vod_area": "日本",
            "vod_actor": " / ".join(actors),
            "vod_director": maker,
            "vod_content": "\n".join(info),
            "vod_play_from": "在线播放" if eps2 else "",
            "vod_play_url": play_url,
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        u = html_lib.unescape(u).strip()
        if u.startswith("//"):
            u = "https:" + u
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
