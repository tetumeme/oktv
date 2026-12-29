# -*- coding: utf-8 -*-
"""账号管理（登录管理源）— 纯标准库。

把各站点的登录集中在一个源里管理：
  列表   每个站点一张卡（带网站 favicon），副标题显示登录状态
  详情   点进站点后是操作菜单：登录 / 重新登录 / 复制CK / 退出登录
  登录   action() 回 {"web":{url, mode:"view", cookie:[{keys}]}}，
         FongMi 打开 WebView，监听指定 cookie 键「非空且有变化」后自动关窗，
         cookie 落在 App 共享 CookieManager，对应源用 cookie:True 请求即带上。
  退出   写入同名过期 cookie 覆盖（FongMi 没有「删 cookie」接口）。
  复制   dialog 弹窗 copyable 展示。

SITES 里每项：
  key      唯一键（也是 vod_id）
  name     显示名
  url      登录页（web 打开的地址）
  home     取 favicon / 写 cookie 用的站点根
  keys     登录完成后写入的 cookie 键（监听这些键）
"""

import json
import re

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass


SITES = [
    {
        "key": "missav",
        "name": "MissAV",
        "url": "https://missav.mrst.one/cn/saved",
        "home": "https://missav.mrst.one",
        "keys": ["user_uuid"],
        "aliases": ["https://missav.media", "https://missav.ws"],
        "desc": "登录后可同步收藏与观看记录",
    },
]

ACTIONS = [
    ("login", "登录", "打开登录页，登录成功后自动关闭并保存"),
    ("relogin", "重新登录", "清除登录状态并重新打开登录页"),
    ("input", "手动填CK", "粘贴 Cookie 串（name=value; ...）直接写入"),
    ("copy", "复制CK", "以弹窗显示当前站点的 Cookie"),
    ("logout", "退出登录", "清除当前站点的登录状态"),
]


def _favicon(home):
    host = re.sub(r"^https?://", "", home).split("/")[0]
    return "https://www.google.com/s2/favicons?domain=%s&sz=64" % host


class Spider(BaseSpider):
    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass

    def init(self, extend=""):
        self.ext = {}
        if isinstance(extend, dict):
            self.ext = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                self.ext = json.loads(extend)
            except Exception:
                self.ext = {}

    # ---------- 工具 ----------

    @staticmethod
    def _site(sid):
        for s in SITES:
            if s["key"] == sid:
                return s
        return None

    def _cookie(self, url):
        net = getattr(self, "net", None)
        if net is None:
            return ""
        try:
            return str(net.getCookie(url) or "")
        except Exception:
            return ""

    @staticmethod
    def _ck_get(cookie, name):
        for kv in str(cookie or "").split(";"):
            kv = kv.strip()
            if kv.startswith(name + "="):
                return kv[len(name) + 1:]
        return ""

    def _logged(self, s):
        ck = self._cookie(s["home"] + "/")
        return all(self._ck_get(ck, k) for k in s["keys"])

    def _set_cookie(self, url, name, value, max_age=None):
        """写 cookie；max_age=0 表示过期（等价于删除）。"""
        net = getattr(self, "net", None)
        if net is None:
            return False
        parts = [name + "=" + value, "path=/"]
        if max_age is not None:
            parts.append("max-age=%d" % max_age)
        try:
            net.setCookie(url, "; ".join(parts))
            return True
        except Exception:
            return False

    def _sync(self, s):
        """登录成功后把登录键同步写到各镜像域（cookie 按域隔离，MissAV 源按 host 回退链请求）。"""
        ck = self._cookie(s["home"] + "/")
        for k in s["keys"]:
            v = self._ck_get(ck, k)
            if not v:
                continue
            for a in s.get("aliases", []):
                self._set_cookie(a + "/", k, v)

    def _clear(self, s):
        for home in [s["home"]] + list(s.get("aliases", [])):
            for k in s["keys"]:
                self._set_cookie(home + "/", k, "", 0)

    def _card(self, s):
        """站点卡：favicon 封面，角标显示登录状态；点击进入操作列表。"""
        logged = self._logged(s)
        return {
            "vod_id": "site:" + s["key"],
            "vod_name": s["name"],
            "vod_pic": _favicon(s["home"]),
            "vod_remarks": "已登录" if logged else "未登录",
            "vod_content": s.get("desc", ""),
            "vod_tag": "folder",
            "style": {"type": "rect", "ratio": 1.0},
        }

    def _op_card(self, s, act, name, desc):
        """操作卡：带 action 字段，点击直接触发 action()（返回 web 时由 App 弹窗）。"""
        return {
            "vod_id": s["key"] + ":" + act,
            "vod_name": name,
            "vod_pic": "",
            "vod_remarks": desc,
            "action": act + ":" + s["key"],
            "style": {"type": "list"},
        }

    # ---------- 入口 ----------

    def homeContent(self, filter=None):
        for s in SITES:
            self._sync(s)
        return {
            "class": [{"type_id": "all", "type_name": "站点"}],
            "filters": {},
            "list": [self._card(s) for s in SITES],
        }

    def homeVideoContent(self):
        return {"list": [self._card(s) for s in SITES]}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        t = str(tid or "all")
        if t.startswith("site:"):
            s = self._site(t[5:])
            if s is None:
                return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
            lst = [self._op_card(s, a, n, d) for a, n, d in ACTIONS]
            return {"list": lst, "page": 1, "pagecount": 1,
                    "limit": len(lst), "total": len(lst)}
        return {"list": [self._card(s) for s in SITES],
                "page": 1, "pagecount": 1, "limit": len(SITES), "total": len(SITES)}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip().lower()
        if not kw:
            return {"list": []}
        return {"list": [self._card(s) for s in SITES
                         if kw in s["name"].lower() or kw in s["key"].lower()]}

    def detailContent(self, ids):
        """详情页只展示状态；操作在列表层用 action 卡片完成（详情页的 web 不会弹窗）。"""
        raw = str(ids[0] if ids else "")
        sid = raw[5:] if raw.startswith("site:") else raw.split(":")[0]
        s = self._site(sid)
        if s is None:
            return {"list": []}
        logged = self._logged(s)
        ck = self._cookie(s["home"] + "/")
        lines = ["状态：" + ("已登录" if logged else "未登录"),
                 "登录键：" + ", ".join(s["keys"]),
                 "Cookie 长度：%d" % len(ck)]
        if not logged and ck:
            lines.append("有 Cookie 但缺登录键，可能需要重新登录")
        return {"list": [{
            "vod_id": sid,
            "vod_name": s["name"],
            "vod_pic": _favicon(s["home"]),
            "vod_remarks": "已登录" if logged else "未登录",
            "vod_content": "\n".join(lines),
        }]}

    def action(self, action):
        a = str(action or "").strip()
        if ":" in a:
            act, _, sid = a.partition(":")
        else:
            act, sid = a, SITES[0]["key"] if SITES else ""
        s = self._site(sid)
        if s is None or not act:
            return {}
        if act in ("login", "relogin"):
            if act == "relogin":
                self._clear(s)
            return {"web": {
                "url": s["url"],
                "mode": "view",
                "cookie": [{"url": s["home"] + "/", "keys": list(s["keys"])}],
            }}
        if act == "logout":
            self._clear(s)
            return {"msg": "已退出登录：" + s["name"]}
        if act == "input":
            try:
                result = self.dialog({
                    "title": s["name"] + " 手动填CK",
                    "message": "粘贴 Cookie 串，格式 name=value; name2=value2",
                    "cancelable": True,
                    "inputs": [{
                        "name": "ck", "label": "Cookie", "type": "textarea",
                        "required": True,
                        "helperText": "登录键：" + ", ".join(s["keys"]),
                    }],
                    "buttons": [{"id": "ok", "label": "写入"}],
                })
            except Exception as e:
                return {"msg": "弹窗失败：" + type(e).__name__}
            if not result or result.get("button") != "ok":
                return {}
            text = str((result.get("values") or {}).get("ck") or "").strip()
            if not text:
                return {"msg": "未填写 Cookie"}
            pairs = {}
            for kv in re.split(r"[;\n]", text):
                kv = kv.strip()
                if "=" not in kv:
                    continue
                k, _, v = kv.partition("=")
                k, v = k.strip(), v.strip()
                if k:
                    pairs[k] = v
            if not pairs:
                return {"msg": "没有解析到 name=value"}
            missing = [k for k in s["keys"] if k not in pairs]
            for home in [s["home"]] + list(s.get("aliases", [])):
                for k, v in pairs.items():
                    self._set_cookie(home + "/", k, v)
            if missing:
                return {"msg": "已写入 %d 项，但缺登录键 %s" % (len(pairs), ", ".join(missing))}
            return {"msg": "已写入 %d 项 Cookie" % len(pairs)}
        if act == "copy":
            ck = self._cookie(s["home"] + "/")
            if not ck:
                return {"msg": "当前站点没有 Cookie"}
            try:
                self.dialog({
                    "title": s["name"] + " Cookie",
                    "message": ck,
                    "copyable": True,
                    "cancelable": True,
                    "buttons": [{"id": "ok", "label": "确定"}],
                })
            except Exception as e:
                return {"msg": ck}
            return {}
        return {}

    def isVideoFormat(self, url):
        return False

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
