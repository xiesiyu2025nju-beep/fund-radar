#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""send_mail.py —— 用本地 SMTP 把 HTML 简报直接发到邮箱（不依赖任何 MCP / 第三方服务）。

为什么需要它：很多自动化/定时环境（包括 WorkBuddy 的后台自动化会话）会裁掉"对外发送"类工具，
MCP 邮件工具在里面根本不可见；但本地 Python + SMTP 一定可用，所以留这条兜底通道。

只依赖标准库（smtplib / email），不需要装任何包。

首次配置（默认不保存授权码）：
  python send_mail.py --save-config --user you@163.com --to you@163.com
  将授权码放入 FUND_RADAR_SMTP_AUTHCODE 环境变量。

只有明确接受明文存储风险时才使用：
  python send_mail.py --save-config --user you@163.com --to you@163.com --store-authcode

  · 163/126 邮箱：网页版 → 设置 → POP3/SMTP/IMAP → 开启 SMTP 服务 → 生成「授权码」
    （是授权码，不是登录密码）
  · QQ 邮箱：设置 → 账户 → 开启 SMTP → 生成授权码
  · Gmail：需开启两步验证后生成「应用专用密码」

发送：
  python send_mail.py --subject "基金雷达 · 2026-11-16" --html cache/brief_2026-11-16.html
  python send_mail.py --subject "..." --html -        # 从 stdin 读正文

自检：
  python send_mail.py --test

退出码：0 成功 / 2 配置缺失 / 3 发送失败
"""
import os
import sys
import json
import ssl
import smtplib
import argparse
import getpass
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, ".mail_config.json")

# 常见邮箱预设：host, port
PRESETS = {
    "163.com": ("smtp.163.com", 465),
    "126.com": ("smtp.126.com", 465),
    "yeah.net": ("smtp.yeah.net", 465),
    "qq.com": ("smtp.qq.com", 465),
    "foxmail.com": ("smtp.qq.com", 465),
    "gmail.com": ("smtp.gmail.com", 465),
    "outlook.com": ("smtp.office365.com", 587),
    "hotmail.com": ("smtp.office365.com", 587),
    "aliyun.com": ("smtp.aliyun.com", 465),
}

ENV_MAP = (
    ("user", "FUND_RADAR_SMTP_USER"),
    ("authcode", "FUND_RADAR_SMTP_AUTHCODE"),
    ("to", "FUND_RADAR_SMTP_TO"),
    ("host", "FUND_RADAR_SMTP_HOST"),
    ("port", "FUND_RADAR_SMTP_PORT"),
)


def log(msg):
    print(msg, flush=True)


def guess_host(user):
    domain = (user or "").split("@")[-1].lower()
    return PRESETS.get(domain, ("smtp." + domain if domain else "smtp.163.com", 465))


def load_config():
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f) or {}
        except Exception as e:  # noqa: BLE001
            log(f"[WARN] 读取配置失败：{e}")
    for key, env in ENV_MAP:
        v = os.environ.get(env)
        if v:
            cfg[key] = v
    if not cfg.get("host"):
        cfg["host"], cfg["port"] = guess_host(cfg.get("user"))
    cfg.setdefault("port", 465)
    cfg.setdefault("from_name", "基金雷达")
    cfg.setdefault("to", cfg.get("user"))
    return cfg


def save_config(user=None, authcode=None, to=None, host=None, port=None, store_authcode=False):
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f) or {}
        except Exception:  # noqa: BLE001
            cfg = {}
    for k, v in (("user", user), ("to", to), ("host", host), ("port", port)):
        if v:
            cfg[k] = v
    if store_authcode and authcode:
        cfg["authcode"] = authcode
    elif not store_authcode:
        cfg.pop("authcode", None)
    if not cfg.get("host"):
        cfg["host"], cfg["port"] = guess_host(cfg.get("user"))
    cfg.setdefault("port", 465)
    cfg.setdefault("to", cfg.get("user"))
    cfg.setdefault("from_name", "基金雷达")
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except Exception:  # noqa: BLE001
        pass
    log(f"[OK] 配置已写入 {CONFIG_PATH}")
    log(f"     发件人 {cfg.get('user')} → 收件人 {cfg.get('to')}　SMTP {cfg.get('host')}:{cfg.get('port')}")
    if store_authcode:
        log("     警告：授权码以明文保存在本机；Windows 上 chmod 不能提供完整 ACL 保护。")
    else:
        log("     授权码未落盘；发送时请设置 FUND_RADAR_SMTP_AUTHCODE 环境变量。")
    return 0


def send(html, subject, cfg, to=None):
    user = (cfg.get("user") or "").strip()
    authcode = (cfg.get("authcode") or "").strip()
    to = (to or cfg.get("to") or user).strip()
    if not user or not authcode:
        log("[FAIL] 未配置发件邮箱或授权码。先执行：")
        log("       先用 --save-config 保存邮箱，再设置 FUND_RADAR_SMTP_AUTHCODE 环境变量")
        return 2
    if not to:
        log("[FAIL] 没有收件人，请用 --to 指定，或在配置里写 to。")
        return 2

    msg = MIMEText(html, "html", "utf-8")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((str(Header(cfg.get("from_name") or "基金雷达", "utf-8")), user))
    msg["To"] = to
    msg["Date"] = formatdate(localtime=True)

    host = cfg.get("host")
    port = int(cfg.get("port") or 465)
    ctx = ssl.create_default_context()
    last = None
    for attempt in range(1, 4):
        try:
            if port == 465:
                server = smtplib.SMTP_SSL(host, port, timeout=40, context=ctx)
            else:
                server = smtplib.SMTP(host, port, timeout=40)
                server.starttls(context=ctx)
            with server:
                server.login(user, authcode)
                server.sendmail(user, [to], msg.as_string())
            log(f"[OK] 邮件已发出 → {to}　主题：{subject}")
            return 0
        except smtplib.SMTPAuthenticationError as e:
            log(f"[FAIL] SMTP 认证失败：{e}")
            log("       多为授权码不正确或未开启 SMTP 服务（要用授权码，不是登录密码）。")
            return 3
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"[WARN] 第 {attempt}/3 次发送失败：{type(e).__name__}: {e}")
    log(f"[FAIL] 发送失败：{last}")
    return 3


def main():
    ap = argparse.ArgumentParser(description="基金雷达 · SMTP 直发")
    ap.add_argument("--save-config", action="store_true")
    ap.add_argument("--user", help="发件邮箱")
    ap.add_argument("--authcode", help="SMTP 授权码（不是登录密码）")
    ap.add_argument("--store-authcode", action="store_true",
                    help="明确允许将授权码明文保存到本地配置（不推荐）")
    ap.add_argument("--to", help="收件邮箱")
    ap.add_argument("--host", help="SMTP 服务器，默认按邮箱域名推断")
    ap.add_argument("--port", type=int, help="SMTP 端口，默认 465(SSL)")
    ap.add_argument("--subject", help="邮件主题")
    ap.add_argument("--html", help="HTML 正文文件，或 - 表示 stdin")
    ap.add_argument("--test", action="store_true", help="发一封自检邮件")
    args = ap.parse_args()

    if args.save_config:
        if not args.user:
            log("[FAIL] --save-config 需要 --user")
            return 2
        authcode = args.authcode
        if args.store_authcode and not authcode:
            authcode = getpass.getpass("SMTP 授权码（将明文保存到本机）：")
        if args.authcode and not args.store_authcode:
            log("[WARN] 未加 --store-authcode，授权码不会写入配置；请改用环境变量。")
        return save_config(args.user, authcode, args.to, args.host, args.port,
                           store_authcode=args.store_authcode)

    cfg = load_config()

    if args.test:
        html = ("<p>这是一封 <b>基金雷达邮件通道自检</b>。</p>"
                "<p>收到即代表本地 SMTP 直发可用，定时任务可改用这条通道。</p>")
        return send(html, "邮件通道自检 · 基金雷达", cfg, args.to)

    if not args.subject or not args.html:
        log("[FAIL] 发送需要 --subject 与 --html（或 --test）")
        return 2

    if args.html == "-":
        html = sys.stdin.read()
    else:
        if not os.path.exists(args.html):
            log(f"[FAIL] 找不到正文文件：{args.html}")
            return 2
        with open(args.html, "r", encoding="utf-8") as f:
            html = f.read()
    if not html.strip():
        log("[FAIL] 正文为空")
        return 2
    return send(html, args.subject, cfg, args.to)


if __name__ == "__main__":
    sys.exit(main())
