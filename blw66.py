# -*- coding: utf-8 -*-
# 911爆料网（blw66.com）FongMi py 源 v1
#
# 站点 Typecho + Mirages（与 51吃瓜同系）：
#   列表 /category/{slug}/N/、搜索 /search/{kw}/N/、详情 /archives/{id}/。
#   卡片 div.post-card#post-card-{id}；封面地址在服务端源码
#   loadBannerDirect('<url>', ...) 的第一个参数里（blog-background 的 style 只是占位图）。
# 封面图床 pic.biacea.cn 返回 AES-128-CBC 加密字节（与 51吃瓜同一套）：
#   key = f5d965df75336270, iv = 97b60394abc2fbe1, padding Pkcs7；
#   站点 usr/plugins/ai/common/image.0821.js 的 worker decryptjs 负责解出，
#   usr/plugins/tbxw/js/zzz.js 实际是 CryptoJS。
#   本源在本地代理里下载密文 -> 解密 -> 按实际文件头返回 image/*。
# 播放：详情页 data-config（服务端源码里是单引号）内 video.url 与 video.urls[]；
#   m3u8 带 auth_key 有时效，故 playerContent 每次重抓详情页取最新地址。
import gzip
import html as html_lib
import json
import re
import ssl
import struct
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

SITE = "https://blw66.com"
UA = ("Mozilla/5.0 (Linux; Android 16; PKM110 Build/BP2A.250605.015) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.7204.179 Mobile Safari/537.36")
IMG_KEY = b"f5d965df75336270"
IMG_IV = b"97b60394abc2fbe1"
SITE_KEY = "blw66"
IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")

DEF_CATS = [
    {'type_id': 'jrgb', 'type_name': '今日大瓜'},
    {'type_id': 'aidj', 'type_name': 'AI短剧'},
    {'type_id': 'mrds', 'type_name': '每日大赛'},
    {'type_id': 'ssdbl', 'type_name': '热点吃瓜'},
    {'type_id': 'blqw', 'type_name': '猎奇吃瓜'},
    {'type_id': 'hjsq', 'type_name': '海角社区'},
    {'type_id': 'crfys', 'type_name': '午夜剧场'},
    {'type_id': 'thjx', 'type_name': '探花经典'},
    {'type_id': 'fljq', 'type_name': '福利视频'},
    {'type_id': 'dmhv', 'type_name': '动漫天堂'},
    {'type_id': 'crlz', 'type_name': '网黄专辑'},
    {'type_id': 'bgzq', 'type_name': '反差爆料'},
    {'type_id': 'tksm', 'type_name': '偷窥泄密'},
    {'type_id': 'rmgb', 'type_name': '911独家爆料'},
    {'type_id': 'xyss', 'type_name': '校园吃瓜'},
    {'type_id': 'whbl', 'type_name': '网红黑料'},
    {'type_id': 'zksr', 'type_name': 'SM专区'},
    {'type_id': 'slec', 'type_name': '影视床戏'},
    {'type_id': 'sgpjs', 'type_name': '水果派解说'},
    {'type_id': 'rlph', 'type_name': '黑料排行'},
    {'type_id': 'mxhl', 'type_name': '明星吃瓜'},
    {'type_id': 'kpzj', 'type_name': '看片专辑'},
    {'type_id': 'ntll', 'type_name': '男男女女'},
    {'type_id': 'mjmsjb', 'type_name': '世界杯黑料'},
    {'type_id': 'zqbb', 'type_name': '世界杯宝贝'},
    {'type_id': 'shijiebei', 'type_name': '优先投放区'},
]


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
    # 解密用 Td 表：Td0=[0e,09,0d,0b]，Td1/Td2/Td3 依次是它的 rotr16 / rotr24 / rotr8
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
    # 等价逆密码：中间轮密钥先过 InvMixColumns
    d = list(w)
    for r in range(1, 10):
        for i in range(4):
            d[4 * r + i] = _imc(d[4 * r + i])
    return d


RK = _dec_key(_expand(IMG_KEY))
IVW = struct.unpack(">4I", IMG_IV)


def _sniff(b):
    if not b:
        return None
    if b[:2] == b"\xff\xd8":
        return "image/jpeg"
    if b[:4] == b"GIF8":
        return "image/gif"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[:2] == b"BM":
        return "image/bmp"
    return None


def _img_decrypt(data):
    n = len(data)
    if n < 32 or (n % 16):
        return None
    out = bytearray(n)
    k = RK
    t0, t1, t2, t3 = TD0, TD1, TD2, TD3
    isb = ISB
    p0, p1, p2, p3 = IVW
    unpack = struct.unpack_from
    pack = struct.pack_into
    for off in range(0, n, 16):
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
        self.host = SITE
        self._last = ""
        self._ctx = None
        self._resolved = False
        self._icache = {}
        self._jmod = None

    def init(self, extend=""):
        cfg = {}
        if extend:
            try:
                cfg = json.loads(extend)
            except Exception:
                cfg = {}
        host = ""
        if isinstance(cfg, dict):
            host = str(cfg.get("host") or "").strip()
        self._ctx = None
        self._resolved = False
        if host:
            self.host = host.rstrip("/")
            self._resolved = True
        else:
            self.host = SITE

    # ---------- 网络 ----------
    def _ctxfeed(self):
        if self._ctx is None:
            try:
                c = ssl.create_default_context()
                c.check_hostname = False
                c.verify_mode = ssl.CERT_NONE
                self._ctx = c
            except Exception:
                self._ctx = False
        return self._ctx

    def _open(self, url, timeout=20, referer=None):
        headers = {
            "User-Agent": UA,
            "Referer": referer or (self.host + "/"),
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        try:
            req = Request(url, headers=headers)
            ctx = self._ctxfeed()
            if ctx:
                resp = urlopen(req, timeout=timeout, context=ctx)
            else:
                resp = urlopen(req, timeout=timeout)
            try:
                self._last = resp.geturl()
            except Exception:
                self._last = url
            body = resp.read()
            if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                try:
                    body = gzip.decompress(body)
                except Exception:
                    pass
            ctype = resp.headers.get("Content-Type") or ""
            try:
                resp.close()
            except Exception:
                pass
            return body, ctype
        except Exception:
            return None, ""

    def _raw(self, url, timeout=30):
        try:
            req = Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            ctx = self._ctxfeed()
            if ctx:
                resp = urlopen(req, timeout=timeout, context=ctx)
            else:
                resp = urlopen(req, timeout=timeout)
            body = resp.read()
            try:
                resp.close()
            except Exception:
                pass
            return body
        except Exception:
            return None

    def _get(self, url, timeout=20):
        body, _ = self._open(url, timeout)
        if body is None:
            return ""
        return body.decode("utf-8", "ignore")

    # ---------- 解密 ----------
    def _java_dec(self, data):
        mod = self._jmod
        if mod is False:
            return None
        if mod is None:
            try:
                from java import jclass
                mod = (jclass("javax.crypto.spec.SecretKeySpec"),
                       jclass("javax.crypto.spec.IvParameterSpec"),
                       jclass("javax.crypto.Cipher"))
                self._jmod = mod
            except Exception:
                self._jmod = False
                return None
        try:
            ks, ivs, ci = mod
            c = ci.getInstance("AES/CBC/PKCS5Padding")
            c.init(ci.DECRYPT_MODE, ks(IMG_KEY, "AES"), ivs(IMG_IV))
            out = c.doFinal(data)
            if hasattr(out, "tobytes"):
                return out.tobytes()
            return bytes(bytearray(out))
        except Exception:
            return None

    def _dec(self, data):
        r = self._java_dec(data)
        if r:
            return r
        return _img_decrypt(data)

    # ---------- 域名 ----------
    def _resolve(self):
        if self._resolved:
            return self.host
        self._resolved = True
        if 'post-card' in (self._get(self.host + '/', 12) or ''):
            return self._origin(self.host)
        return self.host

    def _origin(self, fallback):
        m = re.match(r"(https?://[^/]+)", self._last or "")
        return m.group(1) if m else fallback

    # ---------- 封面 ----------
    def _pic(self, url):
        if not url:
            return ""
        u = html_lib.unescape(url).strip()
        if not u.lower().startswith("http"):
            return ""
        try:
            _fn = getattr(self, 'proxyUrl', None)
            if callable(_fn):
                _got = _fn({'url': u})
                if _got:
                    return str(_got)
        except Exception:
            pass
        try:
            return ('http://127.0.0.1:9978/proxy?do=py&siteKey=%s&url=%s'
                    % (SITE_KEY, quote(u, safe='')))
        except Exception:
            return u

    def _img(self, url):
        if url in self._icache:
            return self._icache[url]
        body = self._raw(url)
        if body is None:
            body, _ = self._open(url, 30)
        if body is None:
            return None
        mime = _sniff(body)
        if mime is None and len(body) >= 32 and not (len(body) % 16):
            try:
                dec = self._dec(body)
            except Exception:
                dec = None
            if dec:
                m2 = _sniff(dec)
                if m2:
                    body, mime = dec, m2
        if mime is None:
            return None
        if len(self._icache) > 80:
            self._icache.clear()
        self._icache[url] = (body, mime)
        return body, mime

    def _probe(self, raw):
        if not raw:
            return "图:无"
        got = self._img(raw)
        if not got:
            b = self._raw(raw)
            if b is None:
                b, _ = self._open(raw, 30)
            return "图:失败 len=%d" % (len(b) if b else -1)
        return "图:OK %d %s" % (len(got[0]), got[1].replace("image/", ""))

    # ---------- 解析 ----------
    def _cfgs(self, h):
        out = []
        for m in re.finditer(r"""data-config=(["'])""", h or ""):
            start = m.end()
            if start >= len(h) or h[start] != "{":
                continue
            depth = 0
            i = start
            while i < len(h):
                ch = h[i]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        out.append(h[start:i + 1])
                        break
                i += 1
        return out

    def _txt(self, s):
        s = re.sub(r"<[^>]+>", "", s or "")
        s = html_lib.unescape(s)
        return re.sub(r"\s+", " ", s).strip()

    def _strip_ads(self, h):
        h = h or ""
        out = []
        i = 0
        while True:
            a = h.find("<article class=" + chr(34) + "ad-item", i)
            if a < 0:
                out.append(h[i:])
                break
            out.append(h[i:a])
            b = h.find("</article>", a)
            if b < 0:
                break
            i = b + 10
        return "".join(out)

    def _medias(self, h):
        h = h or ""
        out = []
        pos = 0
        while True:
            i = h.find("data-config=", pos)
            if i < 0:
                break
            st = h.find("{", i)
            if st < 0:
                break
            depth = 0
            j = st
            while j < len(h):
                c = h[j]
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth <= 0:
                        break
                j += 1
            raw = h[st:j + 1]
            pos = j + 1
            name = ""
            k = h.rfind("<h2", max(0, i - 4000), i)
            if k >= 0:
                gt = h.find(">", k)
                e = h.find("</h2>", gt)
                if gt > 0 and e > gt and e < i:
                    name = self._txt(h[gt + 1:e])
            if not name:
                k2 = h.rfind("data-video_title=" + chr(34), max(0, i - 4000), i)
                if k2 >= 0:
                    a2 = k2 + 18
                    b2 = h.find(chr(34), a2)
                    if b2 > a2:
                        name = self._txt(h[a2:b2])
            if not name:
                name = "视频%d" % (len(out) + 1)
            if len(name) > 60:
                name = name[:60]
            lines = []
            try:
                jj = json.loads(html_lib.unescape(raw))
            except Exception:
                jj = {}
            if isinstance(jj, dict):
                vv = jj.get("video") if isinstance(jj.get("video"), dict) else {}
                for it in (vv.get("urls") or []):
                    if not isinstance(it, dict):
                        continue
                    uu = str(it.get("url") or "").strip()
                    if uu and uu not in [x[1] for x in lines]:
                        lines.append((str(it.get("name") or "").strip(), uu))
                u0 = str(jj.get("url") or vv.get("url") or "").strip()
                if u0 and u0 not in [x[1] for x in lines]:
                    lines.append(("主力", u0))
            if lines:
                out.append((name, lines))
        return out

    def _cards(self, h):
        h = self._strip_ads(h)
        out = []
        first_raw = ""
        for seg in re.split(r'<div class="post-card" id="post-card-', h or "")[1:]:
            m = re.match(r"(\d+)", seg)
            if not m:
                continue
            vid = m.group(1)
            ci = seg.find("post-card-info")
            if ci >= 0:
                st2 = seg.find(">", ci)
                ce2 = seg.find("</div>", st2)
                if st2 > 0 and ce2 > st2 and not self._txt(seg[st2 + 1:ce2]):
                    continue
            t = re.search(r'<[hH]2[^>]*class=\x22post-card-title\x22[^>]*>(.*?)</[hH]2>', seg, re.S)
            name = self._txt(t.group(1)) if t else vid
            name = re.sub(r'^(热搜|置顶|HOT)\s*', '', name).strip()
            raw = ''
            for _p in (r'loadBannerDirect\(\s*\x27([^\x27]+)\x27',
                       r'loadBannerDirect\(\s*\x22([^\x22]+)\x22',
                       r'x-bg-loader-url=\x22([^\x22]+)\x22'):
                _b = re.search(_p, seg)
                if _b:
                    raw = html_lib.unescape(_b.group(1))
                    break
            if raw and not first_raw:
                first_raw = raw
            year = ""
            ym = re.search(r'datePublished[^>]*?(?:datetime|content)="(\d{4})', seg)
            if ym:
                year = ym.group(1)
            cat = ""
            im = re.search(r'post-card-info[^>]*>([\s\S]{0,700}?)</div>', seg)
            if im:
                cm2 = re.findall(r'<span(?![^>]*itemprop)[^>]*>\s*([^<]{1,40}?)\s*</span>', im.group(1))
                if cm2:
                    cat = self._txt(cm2[-1])
            out.append({"vod_id": vid, "vod_name": name,
                        "vod_pic": self._pic(raw), "vod_remarks": "",
                        "type_name": cat, "vod_year": year})
        if out:
            try:
                out[0]["vod_remarks"] = self._probe(first_raw)
            except Exception:
                out[0]["vod_remarks"] = "图:异常"
        return out

    # ---------- 入口 ----------
    def homeContent(self, filter=None):
        self.host = self._resolve()
        return {"class": DEF_CATS}

    def homeVideoContent(self):
        self.host = self._resolve()
        return {"list": self._cards(self._get(self.host + "/"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        self.host = self._resolve()
        p = int(pg) if str(pg).isdigit() else 1
        url = "%s/category/%s/" % (self.host, tid)
        if p > 1:
            url = "%s/category/%s/%d/" % (self.host, tid, p)
        vl = self._cards(self._get(url))
        return {"list": vl, "page": p, "pagecount": 999 if vl else p,
                "limit": len(vl) or 25, "total": 999}

    def searchContent(self, key, quick=False, pg="1"):
        self.host = self._resolve()
        p = int(pg) if str(pg).isdigit() else 1
        kw = quote(str(key or ""))
        url = "%s/search/%s/" % (self.host, kw)
        if p > 1:
            url = "%s/search/%s/%d/" % (self.host, kw, p)
        vl = self._cards(self._get(url))
        return {"list": vl, "page": p, "pagecount": 999 if vl else p,
                "limit": len(vl) or 25, "total": 999}

    # ---------- 明细 ----------
    def _lines(self, h):
        out = []
        for c in self._cfgs(h):
            try:
                j = json.loads(html_lib.unescape(c))
            except Exception:
                continue
            vv = j.get('video') if isinstance(j.get('video'), dict) else {}
            for it in (vv.get('urls') or []):
                if not isinstance(it, dict):
                    continue
                n = str(it.get('name') or '').strip()
                u = str(it.get('url') or '').strip()
                if u and u not in [x[1] for x in out]:
                    out.append((n or ('线路%d' % (len(out) + 1)), u))
            u0 = str(j.get('url') or vv.get('url') or '').strip()
            if u0 and u0 not in [x[1] for x in out]:
                out.append(('线路%d' % (len(out) + 1), u0))
        return out

    def _meta(self, h, key):
        h = h or ""
        q = chr(34)
        k = h.find("name=" + q + key + q)
        if k < 0:
            return ""
        k = h.find("content=" + q, k)
        if k < 0:
            return ""
        a = k + 8
        b = h.find(q, a)
        if b < 0:
            return ""
        return html_lib.unescape(h[a:b]).strip()

    @staticmethod
    def _drop_block(h, marker):
        i = h.find(marker)
        while i >= 0:
            st = h.rfind("<div", 0, i)
            if st < 0:
                break
            depth = 0
            j = st
            while j < len(h):
                if h.startswith("<div", j):
                    depth += 1
                    j += 4
                    continue
                if h.startswith("</div>", j):
                    depth -= 1
                    j += 6
                    if depth == 0:
                        break
                    continue
                j += 1
            if depth != 0:
                break
            h = h[:st] + h[j:]
            i = h.find(marker)
        return h

    @staticmethod
    def _junk(t):
        bad = ("正在连接线路", "线路加载失败", "换一条线路", "播放问题反馈", "提交反馈", "不透明度", "0.751.01.251.52.0", "音画不同步", "持续缓冲")
        for w in bad:
            if w in t:
                return True
        return False

    def _desc(self, h):
        h = h or ""
        h = self._drop_block(h, "opt-stage")
        seg = ""
        i = h.find("itemprop=" + chr(34) + "articleBody" + chr(34))
        if i < 0:
            i = h.find("class=" + chr(34) + "post-content" + chr(34))
        if i >= 0:
            j = h.find("article-action-row", i)
            if j < 0:
                j = h.find("xqbj-rank-title", i)
            if j < 0:
                j = h.find("content-copyright", i)
            seg = h[i:j] if j > i else h[i:i + 20000]
        if not seg:
            return ""
        ptitle = ""
        k = h.find("<h1")
        if k >= 0:
            gt = h.find(">", k)
            e = h.find("</h1>", gt)
            if gt > 0 and e > gt:
                ptitle = self._txt(h[gt + 1:e])
        if not ptitle:
            k = h.find("<title>")
            if k >= 0:
                e = h.find("</title>", k)
                if e > k:
                    ptitle = self._txt(h[k + 7:e])
                    pz = ptitle.find(" - ")
                    if pz > 0:
                        ptitle = ptitle[:pz].strip()
        low = seg.lower()
        out = []
        k = 0
        while True:
            a1 = low.find("<p", k)
            a2 = low.find("<h2", k)
            if a1 < 0:
                a = a2
            elif a2 < 0:
                a = a1
            else:
                a = a1 if a1 < a2 else a2
            if a < 0:
                break
            tag = "h2" if low[a:a + 3] == "<h2" else "p"
            close = low.find("</" + tag + ">", a)
            if close < 0:
                break
            inner = seg[a:close]
            gt = inner.find(">")
            if gt >= 0:
                inner = inner[gt + 1:]
            k = close + len(tag) + 3
            il = inner.lower()
            if "<a " in il or "<img" in il or "<iframe" in il or "<video" in il or "<script" in il:
                continue
            t = self._txt(inner)
            if not t:
                continue
            if self._junk(t):
                continue
            if ptitle and len(t) >= 8 and (t == ptitle or (ptitle in t and len(t) - len(ptitle) <= 14)):
                continue
            out.append(t)
            if t.startswith("关键词"):
                break
        if len(out) > 1 and len(out[-1]) <= 40 and ("。" not in out[-1]) and ("，" not in out[-1]) and (not out[-1].startswith("关键词")):
            out = out[:-1]
        return chr(10).join(out).strip()

    def _dpic(self, h):
        for c in self._cfgs(h):
            try:
                j = json.loads(html_lib.unescape(c))
            except Exception:
                continue
            vv = j.get('video') if isinstance(j.get('video'), dict) else {}
            u = str(vv.get('pic') or '').strip()
            if u:
                return self._pic(u)
        m = re.search(r'loadBannerDirect\(\s*\x27([^\x27]+)\x27', h or '')
        if m and m.group(1).lower().startswith('http'):
            return self._pic(html_lib.unescape(m.group(1)))
        return ''

    def detailContent(self, ids):
        self.host = self._resolve()
        vid = str(ids[0]) if ids else ''
        h = self._get('%s/archives/%s/' % (self.host, vid))
        name = ''
        m = re.search(r'<h1[^>]*>([\s\S]*?)</h1>', h)
        if m:
            name = self._txt(m.group(1))
        if not name:
            m = re.search(r'<meta property=\x22og:title\x22 content=\x22([^\x22]*)\x22', h)
            if m:
                name = html_lib.unescape(m.group(1))
        if not name:
            m = re.search(r'<title>(.*?)</title>', h, re.S)
            if m:
                name = re.split(r'\s*[-|]\s*', html_lib.unescape(m.group(1)))[0]
        name = (name or '').replace('$', ' ').replace('#', ' ').strip()

        desc = self._desc(h)
        if not desc:
            desc = self._meta(h, "description")
        medias = self._medias(h)
        eps = []
        for ix in range(len(medias)):
            nm = medias[ix][0] or ("视频%d" % (ix + 1))
            nm = nm.replace("$", " ").replace("#", " ").strip()
            if not nm:
                nm = "视频%d" % (ix + 1)
            eps.append("%s$blw%s_%d" % (nm, vid, ix))
        if not eps:
            subs = self._sub_links(h)
            for nm, sid in subs:
                nm = (nm or sid).replace("$", " ").replace("#", " ").strip() or sid
                eps.append("%s$blw%s_0" % (nm, sid))
        if not eps:
            return {"list": [], "msg": "无播放地址 len=%d cfg=%d" % (len(h), len(self._cfgs(h)))}
        play = "#".join(eps)
        year = ""
        ym = re.search(r'datePublished[^>]*?(?:datetime|content)="(\d{4})', h)
        if ym:
            year = ym.group(1)
        cats = []
        pm = re.search(r'post-meta([\s\S]{0,800})', h)
        if pm:
            for cm3 in re.finditer(r'/category/[^"]*"[^>]*>([^<]+)</a>', pm.group(1)):
                cv = self._txt(cm3.group(1))
                if cv and cv not in cats:
                    cats.append(cv)
        type_name = " · ".join(cats[:3])
        return {'list': [{
            'vod_id': vid,
            'vod_name': name or vid,
            'vod_pic': self._dpic(h),
            'type_name': type_name,
            'vod_year': year,
            'vod_content': desc,
            'vod_play_from': '911爆料',
            'vod_play_url': play,
        }]}

    def _sub_links(self, h):
        out = []
        seen = set()
        s = str(h or "")
        i = s.find("articleBody")
        if i >= 0:
            s = s[i:]
        cuts = []
        for stop in ('<div class="article-action-row', '<div class="opt-stage', 'class="post-near'):
            k = s.find(stop)
            if k > 0:
                cuts.append(k)
        if cuts:
            s = s[:min(cuts)]
        for m in re.finditer(r'<a\b([^>]*)>([\s\S]{1,400}?)</a>', s):
            at = m.group(1)
            hm = re.search(r'href="(?:https?://[^"/]+)?/archives/(\d+)/', at)
            if not hm:
                continue
            txt = self._txt(m.group(2))
            if not txt:
                continue
            if not any(x in txt for x in ("查看", "观看", "详情", "点我")) and "btn" not in at:
                continue
            sid = hm.group(1)
            if sid in seen:
                continue
            seen.add(sid)
            nm = txt
            if "点我查看详情帖" in nm:
                nm = nm.split("点我查看详情帖", 1)[1].strip()
            else:
                nm = re.sub(r"\s*点击观看\s*$", "", nm)
                nm = re.sub(r"\s*点击查看详情\s*→?\s*$", "", nm)
                nm = re.sub(r"\s*查看详情\s*→?\s*$", "", nm)
            nm = re.sub(r"^[👉➡→\s]+", "", nm).strip()
            if not nm:
                nm = sid
            out.append((nm, sid))
        return out

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        header = {"User-Agent": UA}
        vid = ""
        idx = 0
        i = u.find("blw")
        if i >= 0:
            j = i + 3
            while j < len(u) and u[j].isdigit():
                j += 1
            vid = u[i + 3:j]
            if j < len(u) and u[j:j + 1] == "_":
                k2 = j + 1
                while k2 < len(u) and u[k2].isdigit():
                    k2 += 1
                try:
                    idx = int(u[j + 1:k2])
                except Exception:
                    idx = 0
        if not vid:
            return {"parse": 1, "jx": 0, "playUrl": "", "url": u, "header": header}
        self.host = self._resolve()
        medias = self._medias(self._get("%s/archives/%s/" % (self.host, vid)))
        if not medias:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "", "msg": "没有取到播放地址 " + vid, "header": header}
        if idx < 0 or idx >= len(medias):
            idx = 0
        lines = medias[idx][1]
        for it in lines[:4]:
            body = None
            try:
                body, _ct = self._open(it[1], 6, referer=self.host + "/")
            except Exception:
                body = None
            if not body:
                continue
            if isinstance(body, bytes):
                if body[:64].find(b"#EXTM3U") >= 0:
                    return {"parse": 0, "jx": 0, "playUrl": "", "url": it[1], "header": header}
            else:
                if str(body)[:64].find("#EXTM3U") >= 0:
                    return {"parse": 0, "jx": 0, "playUrl": "", "url": it[1], "header": header}
        return {"parse": 0, "jx": 0, "playUrl": "", "url": lines[0][1] if lines else "", "header": header}
    def proxy(self, param):
        return self.localProxy(param)

    def localProxy(self, param):
        if not isinstance(param, dict):
            param = {}
        target = str(param.get("url") or "").strip()
        if not target:
            return [404, "text/plain", b"Not Found", {}]
        path = target.split("?")[0].lower()
        if path.endswith(IMG_EXT):
            got = self._img(target)
            if got:
                return [200, got[1], got[0], {"Content-Type": got[1]}]
            return [502, "text/plain", b"image failed", {}]
        body, ctype = self._open(target, 30)
        if body is None:
            return [502, "text/plain", b"upstream failed", {}]
        if b"#EXTM3U" in body[:16].upper():
            text = body.decode("utf-8", "ignore")
            base = target.rsplit("/", 1)[0] + "/"
            out = []
            for line in text.splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    out.append(urljoin(base, s))
                else:
                    out.append(line)
            return [200, "application/vnd.apple.mpegurl", "\n".join(out).encode("utf-8"), {}]
        mime = _sniff(body) or ctype or "application/octet-stream"
        return [200, mime, body, {}]
