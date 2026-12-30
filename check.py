#!/usr/bin/env python3
# 直连源(type=1)健康巡检：连续失败自动摘除，复活自动恢复，重建 ys.json
import json, os, ssl, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
YS = os.path.join(ROOT, "ys.json")
STATE = os.path.join(ROOT, ".state", "health.json")
TMP = os.environ.get("RUNNER_TEMP") or "/tmp"

WORDS = ["心诉", "甄嬛传"]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
THRESH = 3
BIG_FAIL = 5
TIMEOUT = 20

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=CTX) as r:
        return r.read()


def probe(api):
    for wd in WORDS:
        url = "%s?ac=videolist&wd=%s&at=json" % (api, urllib.parse.quote(wd))
        try:
            txt = fetch(url).decode("utf-8", "ignore").strip()
            i = txt.find("{")
            if i < 0:
                continue
            obj = json.loads(txt[i:])
            if int(obj.get("total") or 0) > 0 or obj.get("list"):
                return True
        except Exception:
            continue
    return False


def main():
    with open(YS, encoding="utf-8") as f:
        cur = json.load(f)
    cur_sites = cur.get("sites") or []
    name = cur.get("name") or "影视·直连速取"

    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
        st.setdefault("name", name)
        st.setdefault("sites", [])
    else:
        st = {"name": name, "sites": [{"def": s, "fail": 0, "ok": "", "active": True} for s in cur_sites]}

    known = {e["def"]["api"]: e for e in st["sites"]}
    for s in cur_sites:
        if s["api"] not in known:
            e = {"def": s, "fail": 0, "ok": "", "active": True}
            st["sites"].append(e)
            known[s["api"]] = e

    apis = [e["def"]["api"] for e in st["sites"]]
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(probe, apis))

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    fails = 0
    for e, ok in zip(st["sites"], results):
        if ok:
            e["fail"] = 0
            e["ok"] = today
        else:
            e["fail"] = int(e.get("fail") or 0) + 1
            fails += 1

    lines = ["== 巡检 %s ==" % today]
    for e, ok in zip(st["sites"], results):
        lines.append("%-4s fail=%d  %s  %s" % ("OK" if ok else "FAIL", e["fail"], e["def"]["name"], e["def"]["api"]))
    print("\n".join(lines))

    if fails >= BIG_FAIL:
        print("!! 本次失败 %d 个 >= %d，判定为出口异常，本轮不摘除、不改 ys.json" % (fails, BIG_FAIL))
    else:
        for e in st["sites"]:
            want = int(e.get("fail") or 0) < THRESH
            if want != bool(e.get("active")):
                e["active"] = want
                print("%s: %s" % ("恢复" if want else "摘除", e["def"]["name"]))

    new_sites = [e["def"] for e in st["sites"] if e.get("active")]
    if [s["api"] for s in new_sites] != [s["api"] for s in cur_sites]:
        cur["name"] = name
        cur["sites"] = new_sites
        with open(YS, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("已重建 ys.json：%d 站" % len(new_sites))

    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
        f.write("\n")

    dead = [e["def"]["name"] + "  " + e["def"]["api"] for e in st["sites"] if not e.get("active")]
    if dead:
        p = os.path.join(TMP, "removed.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("以下直连源连续 %d 次探测失败，已从 ys.json 移除：\n\n" % THRESH)
            for d in dead:
                f.write("- " + d + "\n")
            f.write("\n如确认是巡检出口误判，可手动把它们加回 ys.json。\n")
        print("已写移除清单 -> %s" % p)


if __name__ == "__main__":
    main()