# -*- coding: utf-8 -*-
"""黄果短剧（hgduanju2.net，x99dh 发布页「黄果短剧」条目全镜像）自建源 — 纯标准库。

站点结构（2026-12-29 实测）：
  HTML 页面有 x-index-auth 拦截页，但 JSON 接口不需要 cookie：
  分类  /api/site/categories/video                    -> [{name, route}]
  列表  /api/videos/category/{route}?page=N           -> data.items + pagination
  最新  /api/home/latest、推荐 /api/home/recommends
  榜单  /api/ranks/hot                                -> data.items[{video_id...}]
  搜索  /api/search?q=关键词&page=N
  详情  /api/videos/{id}                              -> episodes[{ep_num,title,duration}]
  播放  POST /api/videos/{id}/episodes/{ep}/playback  -> data.streams.main (m3u8)
"""

import json
import re
import ssl
import struct
from urllib.parse import quote
from urllib.request import Request, urlopen

HOST = "https://hgduanju2.net"
HOSTS = ["https://hgduanju2.net", "https://hgduanju2.com", "https://hgduanju1.net", "https://hgduanju1.com"]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
# 站点的 CryptoImageProtocol 配置：AES-128-CBC（key/iv 是 16 字节 ASCII 串），与 cg51 同一套协议
IMG_KEY = b"f5d965df75336270"
IMG_IV = b"97b60394abc2fbe1"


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

BASE_CLASSES = [
    {"type_id": "sort:new", "type_name": "最近更新"},
    {"type_id": "sort:popular", "type_name": "当前最热"},
    {"type_id": "cat:ai-duanju", "type_name": "短剧"},
    {"type_id": "cat:ai-manju", "type_name": "漫剧"},
    {"type_id": "cat:ai-huanlian", "type_name": "AI换脸"},
    {"type_id": "cat:ai-mogai", "type_name": "AI魔改"},
    {"type_id": "long", "type_name": "长视频"},
    {"type_id": "rank:hot", "type_name": "热门榜"},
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
        self._icache = {}
        self._host = ""

    def init(self, extend=""):
        self._ctx = None
        self._icache = {}
        self._host = ""

    def _h(self):
        if self._host:
            return self._host
        try:
            v = self.local.get("last_host")
            if v:
                self._host = str(v)
                return self._host
        except Exception:
            pass
        return HOST

    def _set_h(self, b):
        self._host = b
        try:
            self.local.set("last_host", b)
        except Exception:
            pass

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

    def _open(self, url, data=None, headers=None, timeout=25):
        hd = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": self._h() + "/",
            "X-Requested-With": "XMLHttpRequest",
        }
        if headers:
            hd.update(headers)
        try:
            req = Request(url, data=data, headers=hd, method="POST" if data is not None else "GET")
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
        except Exception:
            return ""

    def _open_bytes(self, url, timeout=25):
        hd = {"User-Agent": UA, "Referer": self._h() + "/", "Accept": "*/*"}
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
            return b
        except Exception:
            return None

    def _pic(self, u):
        u = str(u or "").strip()
        if not u.startswith("http"):
            return u
        try:
            return self.proxyUrl({"u": u})
        except Exception:
            return u

    def _api(self, path):
        txt = ""
        base = self._h()
        for b in [base] + [x for x in HOSTS if x != base]:
            txt = self._open(b + path)
            if txt:
                if b != base:
                    self._set_h(b)
                break
        if not txt:
            return None
        try:
            j = json.loads(txt)
        except Exception:
            return None
        if isinstance(j, dict):
            return j.get("data")
        return j

    # ---------- 卡片 ----------

    def _card(self, it):
        vid = str(it.get("id") or it.get("video_id") or "")
        title = str(it.get("title") or "").strip()
        pic = self._pic(str(it.get("cover") or ""))
        ep = it.get("episode_count") or 0
        total = it.get("total_episodes") or 0
        fin = bool(it.get("is_finished"))
        if fin and total:
            ep_txt = "全%d集" % int(total)
        elif ep:
            ep_txt = "更新至%d集" % int(ep)
        else:
            ep_txt = ""
        score = it.get("score")
        rems = [ep_txt]
        if score:
            rems.append(str(score) + "分")
        remark = " · ".join([x for x in rems if x])
        tags = it.get("tags") or []
        year = ""
        for k in ("created_at", "last_ep_at", "new_at"):
            v = str(it.get(k) or "")
            if len(v) >= 4 and v[:4].isdigit():
                year = v[:4]
                break
        actors = []
        for a in (it.get("actors") or []):
            if isinstance(a, dict):
                nm = a.get("name") or a.get("title") or ""
            else:
                nm = str(a or "")
            if nm:
                actors.append(str(nm))
        author = it.get("author") or {}
        director = str(author.get("name") or "") if isinstance(author, dict) else ""
        return {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": " · ".join([str(t) for t in tags[:3] if t]),
            "vod_year": year,
            "vod_actor": " / ".join(actors),
            "vod_director": director,
        }

    def _cards(self, data):
        if isinstance(data, dict):
            arr = data.get("items") or []
        elif isinstance(data, list):
            arr = data
        else:
            arr = []
        out = []
        for it in arr:
            if isinstance(it, dict):
                c = self._card(it)
                if c["vod_id"] and c["vod_name"]:
                    out.append(c)
        return out

    # ---------- 入口 ----------

    def homeContent(self, filter=None):
        classes = list(BASE_CLASSES)
        try:
            d = self._api("/api/site/categories/video")
            items = (d or {}).get("items") or []
            cats = []
            for x in items:
                r = str(x.get("route") or "").strip()
                n = str(x.get("name") or r).strip()
                if r:
                    cats.append({"type_id": "cat:" + r, "type_name": n})
            if cats:
                classes = ([{"type_id": "sort:new", "type_name": "最近更新"},
                            {"type_id": "sort:popular", "type_name": "当前最热"}]
                           + cats
                           + [{"type_id": "long", "type_name": "长视频"},
                              {"type_id": "rank:hot", "type_name": "热门榜"}])
        except Exception:
            pass
        home = self._api("/api/videos/sort/new?page=1")
        return {"class": classes, "filters": {}, "list": self._cards(home)}

    def homeVideoContent(self):
        return {"list": self._cards(self._api("/api/videos/sort/new?page=1"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "latest").strip()
        page = int(pg) if str(pg).isdigit() else 1
        data = None
        if tid.startswith("sort:"):
            data = self._api("/api/videos/sort/%s?page=%d" % (quote(tid[5:]), page))
        elif tid == "long":
            data = self._api("/api/videos/long?page=%d" % page)
        elif tid == "rank:hot":
            data = self._api("/api/ranks/hot")
        elif tid.startswith("cat:"):
            route = tid[4:]
            data = self._api("/api/videos/category/%s?page=%d" % (quote(route), page))
        elif tid.startswith("tag:"):
            data = self._api("/api/videos/tag/%s?page=%d" % (quote(tid[4:]), page))
        else:
            data = self._api("/api/videos/category/%s?page=%d" % (quote(tid), page))
        cards = self._cards(data)
        pages = 1
        if isinstance(data, dict):
            p = data.get("pagination") or {}
            if isinstance(p, dict) and p.get("pages"):
                pages = int(p.get("pages") or 1)
        return {"list": cards, "page": page, "pagecount": max(pages, page),
                "limit": len(cards), "total": 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        data = self._api("/api/search?q=%s&page=%d" % (quote(kw), page))
        cards = self._cards(data)
        pages = 1
        if isinstance(data, dict):
            p = data.get("pagination") or {}
            pages = int(p.get("pages") or 1) if isinstance(p, dict) else 1
        return {"list": cards, "page": page, "pagecount": max(pages, page),
                "limit": len(cards), "total": 999999}

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip()
        if not vid:
            return {"list": []}
        d = self._api("/api/videos/%s" % quote(vid))
        if not isinstance(d, dict):
            return {"list": []}
        title = str(d.get("title") or vid).strip()
        pic = self._pic(str(d.get("cover") or ""))
        tags = d.get("tags") or []
        actors = []
        for a in (d.get("actors") or []):
            nm = (a.get("name") or a.get("title") or "") if isinstance(a, dict) else str(a or "")
            if nm:
                actors.append(str(nm))
        author = d.get("author") or {}
        director = str(author.get("name") or "") if isinstance(author, dict) else ""
        desc = str(d.get("description") or "").strip()
        ep = d.get("episode_count") or 0
        total = d.get("total_episodes") or 0
        fin = bool(d.get("is_finished"))
        if fin and total:
            ep_txt = "全%d集" % int(total)
        elif ep:
            ep_txt = "更新至%d集" % int(ep)
        else:
            ep_txt = ""
        score = d.get("score")
        remark = " · ".join([x for x in (ep_txt, (str(score) + "分") if score else "") if x])
        year = ""
        for k in ("created_at", "last_ep_at", "new_at"):
            v = str(d.get(k) or "")
            if len(v) >= 4 and v[:4].isdigit():
                year = v[:4]
                break

        # 选集：ep_num + 名称（站点 title 可能是一大段剧情，所以用「第N集」）
        eps = d.get("episodes") or []
        lines = []
        for e in eps:
            if not isinstance(e, dict):
                continue
            n = e.get("ep_num")
            if n is None:
                continue
            try:
                n = int(n)
            except Exception:
                continue
            nm = "第%d集" % n
            lines.append("%s$%s:%d" % (nm, vid, n))
        play = "#".join(lines)

        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": " · ".join([str(t) for t in tags[:3] if t]),
            "vod_year": year,
            "vod_area": "国产",
            "vod_actor": " / ".join(actors),
            "vod_director": director,
            "vod_content": desc,
            "vod_play_from": "在线播放",
            "vod_play_url": play,
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or "")
        if "$" in raw:
            raw = raw.split("$")[-1]
        vid, _, ep = raw.partition(":")
        if not vid or not ep:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        url = "%s/api/videos/%s/episodes/%s/playback" % (self._h(), quote(vid), quote(ep))
        txt = self._open(url, data=b"{}", headers={
            "Content-Type": "application/json",
            "Referer": "%s/video/%s/" % (self._h(), vid),
        })
        u = ""
        try:
            j = json.loads(txt)
            data = j.get("data") or {}
            streams = data.get("streams") or {}
            u = str(streams.get("main") or streams.get("preview") or "")
        except Exception:
            u = ""
        if not u:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                "header": {"User-Agent": UA, "Referer": self._h() + "/"}}

    def isVideoFormat(self, url):
        return ".m3u8" in str(url or "").lower()

    def manualVideoCheck(self):
        return False

    def proxy(self, param):
        return self.localProxy(param)

    def localProxy(self, param):
        if not isinstance(param, dict):
            param = {}
        target = str(param.get("u") or param.get("url") or "").strip()
        if not target:
            return [404, "text/plain", b"Not Found", {}]
        if target in self._icache:
            body, mime = self._icache[target]
            return [200, mime, body, {"Content-Type": mime}]
        body = self._open_bytes(target)
        if not body:
            return [502, "text/plain", b"image failed", {}]
        mime = _sniff(body)
        if not mime:
            dec = _img_decrypt(body)
            if dec:
                body = dec
                mime = _sniff(body)
        mime = mime or "image/jpeg"
        self._icache[target] = (body, mime)
        return [200, mime, body, {"Content-Type": mime}]

    def getDependence(self):
        return []

    def destroy(self):
        pass
