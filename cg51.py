# -*- coding: utf-8 -*-
# 51吃瓜（51cg1）FongMi py 源 v11
#
# 封面图源处理（依据站点 /usr/themes/Mirages/js/7.10.0/image.20261030.min.js）：
#   1. 列表把封面地址放在 div.blog-background 的 x-bg-loader-url 属性里；
#   2. 该属性并不是真实可显示地址。image.js 用 Worker 取回字节后调用 decryptjs：
#        AES.decrypt(cipher, Utf8.parse(charCodes), {iv: Utf8.parse(charCodes), mode: CBC, padding: Pkcs7})
#      key = f5d965df75336270, iv = 97b60394abc2fbe1（均由字符码数组拼出）；
#   3. 解密结果是图片原始字节（JPEG/GIF），再 createObjectURL 显示。
#   所以直接给 URL、或用代理原样转发，拿到的都是密文，播放器一律渲染不出图。
# 本源在本地代理里下载密文 -> AES-128-CBC 解密 -> 按实际文件头返回 image/*。
import gzip
import html as html_lib
import json
import re
import ssl
import struct
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

PUB = "https://cg51.com/"
SITE = "https://avoid.sbazviql.cc"
UA = ("Mozilla/5.0 (Linux; Android 16; PKM110 Build/BP2A.250605.015) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.7204.179 Mobile Safari/537.36")
IMG_KEY = b"f5d965df75336270"
IMG_IV = b"97b60394abc2fbe1"
SITE_KEY = "cg51v5"
IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")

DEF_CATS = [
    {"type_id": "mrds", "type_name": "每日大赛"},
    {"type_id": "whhj", "type_name": "网黄合集"},
    {"type_id": "mrdg", "type_name": "吃瓜榜单"},
    {"type_id": "qghj", "type_name": "瓜友点播"},
    {"type_id": "rdsj", "type_name": "热门大瓜"},
    {"type_id": "bkdg", "type_name": "必看大瓜"},
    {"type_id": "ysyl", "type_name": "成人视频"},
    {"type_id": "lldd", "type_name": "伦理道德"},
    {"type_id": "gcjq", "type_name": "国产视频"},
    {"type_id": "thjx", "type_name": "探花精选"},
    {"type_id": "xsxy", "type_name": "学生校园"},
    {"type_id": "whhl", "type_name": "网红黑料"},
    {"type_id": "snsn", "type_name": "骚男骚女"},
    {"type_id": "whmx", "type_name": "明星爆料"},
    {"type_id": "hwcg", "type_name": "海外吃瓜"},
    {"type_id": "rrcg", "type_name": "人人吃瓜"},
    {"type_id": "ldcg", "type_name": "领导干部"},
    {"type_id": "jpll", "type_name": "软萌甜妹"},
    {"type_id": "sjb", "type_name": "竞技吃瓜"},
    {"type_id": "qubk", "type_name": "吃瓜看戏"},
    {"type_id": "dcbq", "type_name": "擦边撩骚"},
    {"type_id": "zzs", "type_name": "性爱技巧"},
    {"type_id": "cgxw", "type_name": "吃瓜新闻"},
    {"type_id": "51djc", "type_name": "51原创短剧"},
    {"type_id": "yczq", "type_name": "原创博主"},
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
        page = self._get(PUB, 10)
        hosts = []
        for m in re.findall(r"https?://([a-z0-9][a-z0-9\-.]*\.(?:sbazviql\.cc|51cg1\.com))", page or ""):
            if m not in hosts:
                hosts.append(m)
        for h in hosts[:3]:
            base = "https://" + h
            if "post-card" in self._get(base + "/", 8):
                return self._origin(base)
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
            return ("http://127.0.0.1:9978/proxy?do=py&siteKey=%s&url=%s"
                    % (SITE_KEY, quote(u, safe="")))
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

    def _cards(self, h):
        out = []
        first_raw = ""
        for seg in re.split(r'<div class="post-card" id="post-card-', h or "")[1:]:
            m = re.match(r"(\d+)", seg)
            if not m:
                continue
            vid = m.group(1)
            tx = re.search("<[hH]2[^>]*class=" + chr(34) + "post-card-title" + chr(34) + "[^>]*>(.*?)</[hH]2>", seg, re.S)
            if not tx:
                continue
            name = self._txt(tx.group(1))
            b = re.search("[xz]-bg-loader-url=" + chr(34) + "([^" + chr(34) + "]+)" + chr(34), seg)
            raw = html_lib.unescape(b.group(1)) if b else ""
            if raw and not first_raw:
                first_raw = raw
            year = ""
            ym = re.search(r'datePublished[^>]*?(?:datetime|content)="(\d{4})', seg)
            if ym:
                year = ym.group(1)
            cat = ""
            tg = re.findall(r'post-card-tag[^>]*>([^<]{1,20})<', seg)
            if tg:
                cat = " · ".join(self._txt(x) for x in tg[:2])
            out.append({"vod_id": vid, "vod_name": name,
                        "vod_pic": self._pic(raw), "vod_remarks": "",
                        "type_name": cat, "vod_year": year})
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

    def detailContent(self, ids):
        self.host = self._resolve()
        vid = str(ids[0]) if ids else ""
        h = self._get("%s/archives/%s/" % (self.host, vid))
        name = ""
        m = re.search(r'<meta property="og:title" content="([^"]*)"', h)
        if m:
            name = html_lib.unescape(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", h, re.S)
            if m:
                name = re.split(r"\s*\|\s*", html_lib.unescape(m.group(1)))[0]
        name = (name or "").replace("$", " ").replace("#", " ").strip()

        pic = ""
        for pat in (r'x-bg-loader-url="([^"]+)"', r'<meta property="og:image" content="([^"]*)"'):
            m = re.search(pat, h)
            if m:
                cand = html_lib.unescape(m.group(1))
                if "social-default" in cand:
                    continue
                pic = self._pic(cand)
                break

        desc = ""
        m = re.search(r'<meta name="description" content="([^"]*)"', h)
        if m:
            desc = html_lib.unescape(m.group(1))

        year = ""
        ym = re.search(r'datePublished[^>]*?(?:datetime|content)="(\d{4})', h)
        if ym:
            year = ym.group(1)
        cats = []
        pm = re.search(r'post-meta([\s\S]{0,700})', h)
        if pm:
            for cm in re.finditer(r'/category/[^"]*"[^>]*>([^<]+)</a>', pm.group(1)):
                cv = self._txt(cm.group(1))
                if cv and cv not in cats:
                    cats.append(cv)
        type_name = " · ".join(cats[:2])

        urls = []
        urls_ok = 0
        cfgs = self._cfgs(h)
        for c in cfgs:
            try:
                j = json.loads(html_lib.unescape(c))
            except Exception:
                continue
            urls_ok += 1
            vv = j.get("video") if isinstance(j.get("video"), dict) else {}
            u = str(j.get("url") or vv.get("url") or "").strip()
            if u and u not in urls:
                urls.append(u)
        if not urls:
            subs = self._sub_links(h)
            if subs:
                eps = []
                for nm, sid in subs:
                    nm = nm.replace("$", " ").replace("#", " ").strip() or sid
                    eps.append("%s$sub:%s" % (nm, sid))
                return {"list": [{
                    "vod_id": vid,
                    "vod_name": name or vid,
                    "vod_pic": pic,
                    "type_name": type_name,
                    "vod_year": year,
                    "vod_content": desc,
                    "vod_play_from": "51吃瓜",
                    "vod_play_url": "#".join(eps),
                }]}
            return {"list": [], "msg": "无播放地址 len=%d attr=%d cfg=%d js=%d" % (len(h), len(re.findall("data-config", h)), len(cfgs), urls_ok)}

        if len(urls) == 1:
            play = "播放$" + urls[0]
        else:
            play = "#".join(["第%d段$%s" % (i + 1, u) for i, u in enumerate(urls)])
        return {"list": [{
            "vod_id": vid,
            "vod_name": name or vid,
            "vod_pic": pic,
            "type_name": type_name,
            "vod_year": year,
            "vod_content": desc,
            "vod_play_from": "51吃瓜",
            "vod_play_url": play,
        }]}

    def _sub_links(self, h):
        out = []
        seen = set()
        s = str(h or "")
        i = s.find("articleBody")
        if i >= 0:
            s = s[i:]
        k = s.find('<div class="post-near')
        if k > 0:
            s = s[:k]
        pat = r'<a([^>]+)href="(?:https?://[^"/]+)?/archives/(\d+)/"[^>]*>([\s\S]{1,200}?)</a>'
        for m in re.finditer(pat, s):
            txt = self._txt(m.group(3))
            if not txt:
                continue
            if "详情" not in txt and "btn" not in m.group(1):
                continue
            sid = m.group(2)
            if sid in seen:
                continue
            seen.add(sid)
            nm = txt
            if "点我查看详情帖" in nm:
                nm = nm.split("点我查看详情帖", 1)[1]
            elif "点击查看详情" in nm:
                nm = nm.split("点击查看详情", 1)[0]
            elif "查看详情" in nm:
                nm = nm.split("查看详情", 1)[0]
            nm = re.sub(r"^[👉➡→\s]+", "", nm)
            nm = nm.strip(" ｜|→-…")
            if not nm:
                nm = sid
            out.append((nm, sid))
        return out

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        header = {"User-Agent": UA, "Referer": self.host + "/"}
        if u.startswith("sub:"):
            sid = u[4:].strip()
            h2 = self._get("%s/archives/%s/" % (self.host, sid))
            hit = ""
            for c in self._cfgs(h2):
                try:
                    j = json.loads(html_lib.unescape(c))
                except Exception:
                    continue
                vv = j.get("video") if isinstance(j.get("video"), dict) else {}
                uu = str(j.get("url") or vv.get("url") or "").strip()
                if uu.startswith("http"):
                    hit = uu
                    break
            if not hit:
                return {"parse": 1, "jx": 0, "playUrl": "", "url": "",
                        "header": header, "msg": "子帖无播放地址：" + sid}
            u = hit
        if u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u, "header": header}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u, "header": header}

    # ---------- 代理 ----------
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
