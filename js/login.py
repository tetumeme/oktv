# -*- coding: utf-8 -*-
"""账号管理（登录管理源）— 纯标准库。

各站点登录集中管理：
  列表   站点卡（favicon 封面），角标显示「未登录」或「已登录」
  详情   点进站点是操作列表：登录 / 重新登录 / 手动填CK / 复制CK / 退出登录
  登录   dialog 填邮箱密码 → 爬虫 POST 站点登录接口 → 拿用户名存 self.local，
         登录 cookie（session）由 net 自动存入 WebView CookieManager，
         对应源用 cookie:True 请求即带上。
  退出   清 self.local 记录 + 覆盖写该域所有 cookie 为过期。
  复制   dialog copyable 展示当前 cookie。

SITES 每项：
  key      唯一键
  name     显示名
  home     站点根（写/读 cookie 与登录接口都基于它）
  login    登录接口路径（POST，JSON body: email/password/remember）
  aliases  需要同步写 cookie 的镜像域
"""

import json
import re

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")

SITES = [
    {
        "key": "missav",
        "name": "MissAV",
        "home": "https://missav.mrst.one",
        "login": "https://missav.mrst.one/cn/saved",
        "login_api": "/cn/api/login",
        "icon": "https://www.google.com/s2/favicons?domain=missav.mrst.one&sz=64",
        "aliases": ["https://missav.media", "https://missav.ws"],
        "desc": "登录后可同步收藏与观看记录",
    },
    {
        "key": "javdb",
        "name": "JavDB",
        "home": "https://javdb.com",
        "login": "https://javdb.com/login",
        "icon": "https://www.google.com/s2/favicons?domain=javdb.com&sz=64",
        "aliases": [],
        "desc": "登录需图形验证码；登录后点「手动填CK」保存",
    },
    {
        "key": "archivebate",
        "name": "ArchiveBate",
        "home": "https://archivebate.com",
        "login": "https://archivebate.com/login",
        "icon": "https://www.google.com/s2/favicons?domain=archivebate.com&sz=64",
        "aliases": [],
        "desc": "登录后点「手动填CK」保存",
    },
    {
        "key": "pornhub",
        "name": "Pornhub",
        "home": "https://cn.pornhub.com",
        "login": "https://cn.pornhub.com/login",
        "icon": "https://www.google.com/s2/favicons?domain=pornhub.com&sz=64",
        "aliases": [],
        "desc": "登录需验证码；登录后点「手动填CK」保存",
    },
    {
        "key": "jable",
        "name": "Jable",
        "home": "https://jable.tv",
        "login": "https://jable.tv/",
        "icon": "https://www.google.com/s2/favicons?domain=jable.tv&sz=64",
        "aliases": [],
        "desc": "网页登录后点「手动填CK」保存（脚本走 WebView 自带 cookie）",
    },
    {
        "key": "18av",
        "name": "18AV",
        "home": "https://18av.mm-cg.com",
        "login": "https://18av.mm-cg.com/zh/",
        "icon": "https://www.google.com/s2/favicons?domain=18av.mm-cg.com&sz=64",
        "aliases": [],
        "desc": "登录后点「手动填CK」保存",
    },
]

ACTIONS = [
    ("login", "登录", "填邮箱密码登录"),
    ("relogin", "重新登录", "清除状态后重新登录"),
    ("input", "手动填CK", "粘贴 Cookie 串，可选填用户名"),
    ("copy", "复制CK", "弹窗显示当前站点 Cookie"),
    ("logout", "退出登录", "清除登录状态"),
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

    def _username(self, s):
        """登录用户名存 self.local（按 Site.key 隔离，清缓存不删）。"""
        try:
            return str(self.local.get(s["key"] + "_user") or "")
        except Exception:
            return ""

    def _local_get(self, key):
        try:
            return str(self.local.get(key) or "")
        except Exception:
            return ""

    def _local_set(self, key, val):
        try:
            self.local.set(key, str(val or ""))
        except Exception:
            pass

    def _local_del(self, key):
        try:
            self.local.delete(key)
        except Exception:
            pass

    def _save_user(self, s, name):
        try:
            self.local.set(s["key"] + "_user", str(name or ""))
        except Exception:
            pass

    def _clear_user(self, s):
        self._local_del(s["key"] + "_user")
        self._local_del(s["key"] + "_before")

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

    def _logged(self, s):
        """已登录 = 用户名记录存在，或 login_cookie 相对登录动作时的基准值已变化（Laravel 登录 regenerate）。"""
        if self._username(s):
            return True
        key = s.get("login_cookie")
        if not key:
            return False
        cur = self._ck_get(self._cookie(s["home"] + "/"), key)
        before = self._local_get(s["key"] + "_before")
        return bool(cur) and bool(before) and cur != before

    def _clear_domain_cookies(self, home):
        """清掉某域下所有 cookie（覆盖为过期）。"""
        ck = self._cookie(home + "/")
        for kv in str(ck or "").split(";"):
            kv = kv.strip()
            if "=" in kv:
                k = kv.split("=", 1)[0].strip()
                if k:
                    self._set_cookie(home + "/", k, "", 0)

    def _clear(self, s):
        self._clear_user(s)
        for home in [s["home"]] + list(s.get("aliases", [])):
            self._clear_domain_cookies(home)

    def _card(self, s):
        return {
            "vod_id": "site:" + s["key"],
            "vod_name": s["name"],
            "vod_pic": s.get("icon") or _favicon(s["home"]),
            "vod_remarks": "已登录" if self._logged(s) else "未登录",
            "vod_content": s.get("desc", ""),
            "vod_tag": "folder",
            "style": {"type": "rect", "ratio": 1.0},
        }

    def _name_card(self, s):
        """「网站设置」tab：网站名+设置 一行一个，点击进操作列表。"""
        return {
            "vod_id": "site:" + s["key"],
            "vod_name": s["name"] + " 设置",
            "vod_pic": s.get("icon") or _favicon(s["home"]),
            "vod_remarks": "已登录" if self._logged(s) else "未登录",
            "vod_tag": "folder",
            "style": {"type": "list"},
        }

    def _op_card(self, s, act, name, desc):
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
        # list 留空：避免 App 自动加写死的「推荐」tab，分类名由我们自定
        return {
            "class": [
                {"type_id": "all", "type_name": "总表"},
                {"type_id": "names", "type_name": "网站设置"},
            ],
            "filters": {},
            "list": [],
        }

    def homeVideoContent(self):
        # 置空，避免 App 在「推荐」tab 重复显示
        return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        t = str(tid or "all")
        if t.startswith("site:"):
            s = self._site(t[5:])
            if s is None:
                return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
            lst = [self._op_card(s, a, n, d) for a, n, d in ACTIONS]
            return {"list": lst, "page": 1, "pagecount": 1,
                    "limit": len(lst), "total": len(lst)}
        if t == "names":
            lst = [self._name_card(s) for s in SITES]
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
        raw = str(ids[0] if ids else "")
        sid = raw[5:] if raw.startswith("site:") else raw.split(":")[0]
        s = self._site(sid)
        if s is None:
            return {"list": []}
        logged = self._logged(s)
        ck = self._cookie(s["home"] + "/")
        lines = ["状态：" + ("已登录" if logged else "未登录"),
                 "Cookie 长度：%d" % len(ck)]
        return {"list": [{
            "vod_id": sid,
            "vod_name": s["name"],
            "vod_pic": s.get("icon") or _favicon(s["home"]),
            "vod_remarks": "已登录" if logged else "未登录",
            "vod_content": "\n".join(lines),
        }]}

    def _do_login(self, s):
        try:
            result = self.dialog({
                "title": s["name"] + " 登录",
                "message": "输入注册邮箱和密码登录",
                "cancelable": True,
                "inputs": [
                    {"name": "email", "label": "邮箱", "type": "text", "required": True},
                    {"name": "password", "label": "密码", "type": "password", "required": True},
                ],
                "buttons": [{"id": "ok", "label": "登录"}],
            })
        except Exception as e:
            return {"msg": "弹窗失败：" + type(e).__name__}
        if not result or result.get("button") != "ok":
            return {}
        vals = result.get("values") or {}
        email = str(vals.get("email") or "").strip()
        password = str(vals.get("password") or "")
        if not email or not password:
            return {"msg": "请填写邮箱和密码"}
        # 登录前清掉旧 cookie（参考 missu：先 ClearCookies 再 POST）
        self._clear_user(s)
        for home in [s["home"]] + list(s.get("aliases", [])):
            self._clear_domain_cookies(home)
        try:
            r = self.net.req(s["home"] + s.get("login_api", "/cn/api/login"), {
                "method": "POST",
                "postType": "json",
                "data": {"email": email, "password": password, "remember": True},
                "cookie": True,
                "headers": {
                    "Accept": "application/json",
                    "User-Agent": UA,
                    "Origin": s["home"],
                    "Referer": s["home"] + "/cn/saved",
                },
                "timeout": 20000,
            })
        except Exception as e:
            return {"msg": "请求失败：" + type(e).__name__}
        err = str((r or {}).get("error") or "")
        if err:
            return {"msg": "请求异常：" + err[:60]}
        content = (r or {}).get("content") or ""
        try:
            data = json.loads(content) if isinstance(content, str) else content
        except Exception:
            data = {}
        user = data.get("user") if isinstance(data, dict) else None
        if user and isinstance(user, dict):
            name = str(user.get("name") or user.get("username")
                       or user.get("email") or email)
            self._save_user(s, name)
            return {"msg": "登录成功"}
        code = str((r or {}).get("code") or "")
        return {"msg": "登录失败 HTTP %s，请检查账号密码" % (code or "?")}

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
            if s.get("login_api"):
                return self._do_login(s)
            return {"web": {"url": s.get("login") or s["home"], "mode": "view"}}
        if act == "logout":
            try:
                self.net.req(s["home"] + "/cn/logout", {
                    "cookie": True,
                    "headers": {"User-Agent": UA},
                    "timeout": 15000,
                })
            except Exception:
                pass
            self._clear(s)
            return {"msg": "已退出登录：" + s["name"]}
        if act == "input":
            try:
                result = self.dialog({
                    "title": s["name"] + " 手动填CK",
                    "message": "粘贴 Cookie 串（name=value; name2=value2），用户名可选",
                    "cancelable": True,
                    "inputs": [
                        {"name": "ck", "label": "Cookie", "type": "textarea", "required": True},
                        {"name": "user", "label": "用户名（可选）", "type": "text"},
                    ],
                    "buttons": [{"id": "ok", "label": "写入"}],
                })
            except Exception as e:
                return {"msg": "弹窗失败：" + type(e).__name__}
            if not result or result.get("button") != "ok":
                return {}
            vals = result.get("values") or {}
            text = str(vals.get("ck") or "").strip()
            uname = str(vals.get("user") or "").strip()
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
            for home in [s["home"]] + list(s.get("aliases", [])):
                for k, v in pairs.items():
                    self._set_cookie(home + "/", k, v)
            self._save_user(s, uname or "已登录")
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
            except Exception:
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
