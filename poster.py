import asyncio, json, math, os, sys, tempfile, datetime
from collections import Counter
import requests
from telethon import TelegramClient
from telethon.sessions import StringSession

CHANNELS = ["moazvideos", "memovideos"]
STATE = "state.json"
WHO = {"moazvideos": "معاذ عليان", "memovideos": "محمود داود"}
TITLES = json.load(open("titles.json")) if os.path.exists("titles.json") else {}
PRIVACY = os.environ.get("YT_PRIVACY", "public")  # unlisted | public | private
BACKFILL = int(os.environ.get("BACKFILL", "10"))
MAX_PER_RUN = int(os.environ.get("MAX_PER_RUN", "50"))
DAILY_LIMIT = {"memovideos": 3}  # per UTC day; moazvideos unlimited, always processed first
TODAY = datetime.datetime.utcnow().strftime("%Y-%m-%d")

def yt_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]

def upload(path, title, desc):
    tok = yt_token()
    meta = {"snippet": {"title": title[:100], "description": desc[:4900], "categoryId": "22"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    size = os.path.getsize(path)
    h = {"Authorization": "Bearer " + tok, "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/*"}
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                      headers=h, data=json.dumps(meta), timeout=60)
    r.raise_for_status()
    url = r.headers["Location"]
    with open(path, "rb") as f:
        r = requests.put(url, data=f, headers={"Content-Length": str(size), "Content-Type": "video/*"}, timeout=7200)
    r.raise_for_status()
    return r.json()["id"]

import re
TAGS = "#مقارنة_الأديان #مقارنة_أديان #الإسلام #أديان #حوار_الأديان"
KEYWORDS = ("مقارنة الأديان، مناظرات، حوار الأديان، الإسلام والمسيحية، الإسلام واليهودية، "
            "أسئلة عن الأديان، ردود وشبهات، فيديوهات دينية")

def clean(t):
    t = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufe0e\ufe0f\ufeff]", "", t)  # invisible chars
    t = re.sub(r"(?<=[\u0600-\u06FF])[.\u2026_*~\-\u00b7\u066b\u066c]+(?=[\u0600-\u06FF])", "", t)  # dots inside words
    t = re.sub(r"\s+([!?\u061F,\u060C])", r"\1", t)
    t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", t)         # tashkeel + tatweel
    t = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\u20e3]", "", t)  # emojis
    t = re.sub(r"https?://\S+|@\w+|t\.me/\S+", "", t)
    t = re.sub(r"[.\u2026_*~=\-|#]{2,}", " ", t)
    t = re.sub(r"^[\s.,;:!?\-_*#|\u060C\u061B]+|[\s.,;:\-_*#|\u060C\u061B]+$", "", t)
    t = re.sub(r"([!?\u061F])\1+", r"\1", t)
    t = re.sub(r"([!?\u061F\u060C])(?=[\u0600-\u06FF])", r"\1 ", t)  # space after punctuation
    return re.sub(r"\s+", " ", t).strip()

DANGLING = {"هل","حوار","في","من","على","عن","إلى","الذي","التي","أن","إن","و","أو","مع","يا","هذا","هذه","كان","ثم","قد","تخيل"}

def short_title(t, limit=62):
    t = t.strip()
    if len(t) <= limit: return t
    head = t[:limit + 1]
    out = ""
    for m in reversed(list(re.finditer(r"[!?\u061F:\u060C.]", head))):
        cand = head[:m.end()] if head[m.start()] in "!?\u061F" else head[:m.start()]
        cand = re.sub(r"[\s.,;:\u060C\-_|]+$", "", cand)
        if len(cand) >= 30:
            out = cand
            break
    if not out:
        out = re.sub(r"[\s.,;:\u060C\-_|]+$", "", head[:limit].rsplit(" ", 1)[0])
    words = out.split(" ")
    while len(words) > 3 and (words[-1] in DANGLING or len(words[-1]) <= 2):
        words.pop()
    return " ".join(words)

def make_meta(caption, channel_title, date, override=None, who=""):
    base = override or clean((caption or "").strip().split("\n")[0]) or clean(channel_title)
    title = short_title(base)
    if "\u0645\u0642\u0627\u0631\u0646\u0629" not in title:
        title += " | \u0645\u0642\u0627\u0631\u0646\u0629 \u0627\u0644\u0623\u062f\u064a\u0627\u0646"
    body = clean(" ".join((caption or "").split("\n")[1:]))
    desc = f"{base}\n\n"
    if body: desc += body + "\n\n"
    desc += f"\u0645\u0642\u0637\u0639 \u0645\u0646 \u062d\u0648\u0627\u0631 \u0648\u0645\u0642\u0627\u0631\u0646\u0629 \u0628\u064a\u0646 \u0627\u0644\u0623\u062f\u064a\u0627\u0646 \u0628\u0627\u0644\u062f\u0644\u064a\u0644.\n\u0627\u0634\u062a\u0631\u0643 \u0641\u064a \u0627\u0644\u0642\u0646\u0627\u0629 \u0644\u064a\u0635\u0644\u0643 \u0643\u0644 \u0645\u0642\u0637\u0639 \u062c\u062f\u064a\u062f.\n\n#\u0645\u0642\u0627\u0631\u0646\u0629_\u0627\u0644\u0623\u062f\u064a\u0627\u0646 #\u0627\u0644\u0625\u0633\u0644\u0627\u0645 #\u0627\u0644\u0645\u0633\u064a\u062d\u064a\u0629 #\u0627\u0644\u0643\u0646\u064a\u0633\u0629"
    return title[:100], desc

def transcribe(path):
    # free speech-to-text on the runner; gist only, used to title captionless posts
    try:
        import subprocess
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "faster-whisper"], check=True)
            from faster_whisper import WhisperModel
        wav = path + ".wav"
        subprocess.run(["ffmpeg", "-y", "-i", path, "-vn", "-ac", "1", "-ar", "16000", wav], check=True, capture_output=True)
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = model.transcribe(wav, language="ar", beam_size=1)
        return " ".join(x.text.strip() for x in segs)[:3000]
    except Exception as e:
        return "ERROR " + str(e)[:200]

def vinfo(m):
    from telethon.tl.types import DocumentAttributeVideo
    for a in (m.document.attributes if m.document else []):
        if isinstance(a, DocumentAttributeVideo):
            return a.w, a.h, a.duration
    return 0, 0, 0

def is_video(m):
    if m.video: return True
    d = m.document
    return bool(d and (d.mime_type or "").startswith("video/"))

def upload_rate(state, days=3):
    c = Counter(e[5] for e in state.get("_log", []) if len(e) > 5)
    vals = [c[d] for d in sorted(c)[-days:]]
    return round(sum(vals) / len(vals), 1) if vals else 0.0

async def collect_pending(c, state):
    out = []
    for ch in CHANNELS:
        try:
            ent = await c.get_entity(ch)
        except Exception:
            continue
        last = state.get(ch) or 0
        lim = DAILY_LIMIT.get(ch)
        try:
            items = []
            if lim:
                # capped channel: only the newest `lim` unuploaded videos will ever be uploaded
                async for m in c.iter_messages(ent, limit=max(lim * 4, 12)):
                    if m.id <= last:
                        break
                    if is_video(m):
                        t = clean((m.message or "").strip().split("\n")[0])
                        items.append({"channel": ch, "msg_id": m.id, "title": (t or "")[:90]})
                items = list(reversed(items))[-lim:]
            else:
                async for m in c.iter_messages(ent, min_id=last, reverse=True, limit=60):
                    if is_video(m):
                        t = clean((m.message or "").strip().split("\n")[0])
                        items.append({"channel": ch, "msg_id": m.id, "title": (t or "")[:90]})
            out.extend(items)
        except Exception as e:
            print("pending scan failed", ch, str(e)[:150])
    return out

async def main():
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    state.setdefault("_skipold_moazvideos", True)  # moaz already caught up; only memo skips old
    c = TelegramClient(StringSession(os.environ["TG_SESSION"]), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await c.connect()
    if not await c.is_user_authorized():
        print("Telegram session not authorized"); sys.exit(1)
    done = 0
    stop = False
    blocked = None
    for ch in CHANNELS:
        if stop: break
        ent = await c.get_entity(ch)
        last = state.get(ch)
        if not state.get("_skipold_" + ch):
            # new-only mode: ignore everything already posted on Telegram, upload only what arrives from now on
            lm = [m async for m in c.iter_messages(ent, limit=1)]
            state[ch] = lm[0].id if lm else 0
            state["_skipold_" + ch] = True
            print(ch, "skip old, start after", state[ch]); continue
        if last is None:
            # first run: start from now, do not upload old videos
            vids = []
            async for m in c.iter_messages(ent, limit=400):
                if is_video(m): vids.append(m.id)
                if len(vids) >= BACKFILL: break
            state[ch] = (min(vids) - 1) if vids else 0
            print(ch, "backfill from", state[ch]); last = state[ch]
        new = [m async for m in c.iter_messages(ent, min_id=last, reverse=True) if m]
        lim = DAILY_LIMIT.get(ch)
        if lim is not None and new:
            # newest-first policy for capped channels: today's quota goes to the most recent videos.
            # Anything older than those is dropped for good and never uploaded later.
            used = sum(1 for e in state.get("_log", []) if e[0] == ch and len(e) > 5 and e[5] == TODAY)
            room = max(0, min(lim - used, MAX_PER_RUN - done))
            vids = [m for m in new if is_video(m)]
            if room <= 0:
                if vids:
                    print(ch, "quota done for today;", len(vids), "video(s) wait, tomorrow takes the newest")
                continue
            newest = vids[-room:]
            dropped = vids[:-room]
            for m in dropped:
                state.setdefault("_dropped", []).append([ch, m.id, TODAY])
                print(ch, m.id, "dropped: older than the newest", len(newest), "unuploaded video(s)")
            state["_dropped"] = state.get("_dropped", [])[-300:]
            if dropped:
                state[ch] = dropped[-1].id  # keep the newest ones queued for this run
            new = newest
        for m in new:
            if done >= MAX_PER_RUN: break
            lim = DAILY_LIMIT.get(ch)
            if lim is not None and is_video(m):
                used = sum(1 for e in state.get("_log", []) if e[0] == ch and len(e) > 5 and e[5] == TODAY)
                if used >= lim:
                    print(ch, "daily limit reached, waiting"); break
            if is_video(m):
                title, desc = make_meta(m.message, ent.title, m.date, TITLES.get(f"{ch}:{m.id}"), WHO.get(ch, ent.title))
                w, h, dur = vinfo(m)
                short = h >= w and 0 < dur <= 180
                note = "SHORTS" if short else f"NOT-SHORT w={w} h={h} dur={dur}s"
                if short:
                    desc += " #Shorts"
                try:
                    with tempfile.TemporaryDirectory() as d:
                        p = await c.download_media(m, file=d + "/v")
                        tr = transcribe(p) if not clean((m.message or "").strip()) else None
                        vid = upload(p, title, desc)
                except requests.HTTPError as e:
                    body = e.response.text[:500]
                    print("upload failed", e.response.status_code, body)
                    reason = "uploadLimitExceeded" if "uploadLimitExceeded" in body else f"http{e.response.status_code}"
                    blocked = {"reason": reason, "status": e.response.status_code, "channel": ch,
                               "msg_id": m.id, "at": datetime.datetime.utcnow().isoformat() + "Z"}
                    stop = True; break
                print(ch, m.id, "uploaded", vid); done += 1
                state.setdefault("_log", []).append([ch, m.id, vid, title, note, TODAY])
                if tr is not None:
                    state.setdefault("_transcripts", {})[f"{ch}:{m.id}"] = {"vid": vid, "text": tr}
            state[ch] = m.id
    if blocked:
        pend = await collect_pending(c, state)
        rate = upload_rate(state)
        blocked["pending"] = pend
        blocked["pending_count"] = len(pend)
        blocked["recent_daily_rate"] = rate
        blocked["estimated_days"] = math.ceil(len(pend) / rate) if rate > 0 else None
        per = Counter(p["channel"] for p in pend)
        blocked["pending_by_channel"] = dict(per)
        blocked["daily_cap"] = dict(DAILY_LIMIT)
        blocked["days_at_cap"] = {ch: (math.ceil(per.get(ch, 0) / lim) if per.get(ch) else 0)
                                  for ch, lim in DAILY_LIMIT.items()}
        capch, caplim = "memovideos", DAILY_LIMIT.get("memovideos")
        if caplim:
            blocked["capped_backlog"] = {
                "channel": capch,
                "queued": per.get(capch, 0),
                "daily_cap": caplim,
                "days_at_cap": blocked["days_at_cap"].get(capch, 0),
            }
        state["_blocked"] = blocked
        print("BLOCKED", blocked["reason"], "pending", len(pend), "rate", rate, "days", blocked["estimated_days"],
              "capped", blocked.get("capped_backlog"))
    else:
        state.pop("_blocked", None)
    json.dump(state, open(STATE, "w"), indent=1)
    await c.disconnect()
    if blocked:
        print("::error::UPLOAD BLOCKED by YouTube (%s). %d videos queued, ~%.1f/day, about %s day(s) of backlog."
              % (blocked["reason"], blocked["pending_count"], blocked["recent_daily_rate"], blocked["estimated_days"]))
        cb = blocked.get("capped_backlog")
        if cb:
            print("::warning::%s queue: %d queued, capped at %d/day, so %s day(s) just for what is already queued."
                  % (cb["channel"], cb["queued"], cb["daily_cap"], cb["days_at_cap"]))
        sys.exit(1)

asyncio.run(main())
