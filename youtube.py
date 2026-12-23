"""YouTube Data API v3: yuklash, statistika, trend musiqa."""
from typing import Optional

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def _svc(creds=None, key: Optional[str] = None):
    if creds is not None:
        return build("youtube", "v3", credentials=creds, cache_discovery=False)
    return build("youtube", "v3", developerKey=key, cache_discovery=False)


def upload_video(creds, path: str, title: str, description: str, tags: list,
                 privacy: str, category_id: str) -> str:
    yt = _svc(creds)
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags[:30],
            "categoryId": category_id,
        },
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(path, mimetype="video/*", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk(num_retries=3)
    return resp["id"]


def my_channel_title(creds) -> Optional[str]:
    yt = _svc(creds)
    items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    return items[0]["snippet"]["title"] if items else None


def channel_stats(creds) -> Optional[dict]:
    yt = _svc(creds)
    items = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute().get("items", [])
    if not items:
        return None
    c = items[0]
    uploads = c["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=10).execute()
    ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    videos = []
    if ids:
        v = yt.videos().list(part="snippet,statistics", id=",".join(ids)).execute()
        for it in v.get("items", []):
            st = it.get("statistics", {})
            videos.append({
                "id": it["id"],
                "title": it["snippet"]["title"],
                "views": int(st.get("viewCount", 0)),
                "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0)),
            })
    st = c.get("statistics", {})
    return {
        "title": c["snippet"]["title"],
        "subs": st.get("subscriberCount"),
        "views": st.get("viewCount"),
        "videos": st.get("videoCount"),
        "recent": videos,
    }


def format_stats(d: dict) -> str:
    lines = [
        f"📊 Kanal: {d['title']}",
        f"👥 Obunachilar: {d['subs'] or 'yashirin'}   👁 Ko'rishlar: {d['views']}   🎞 Videolar: {d['videos']}",
    ]
    if d["recent"]:
        lines.append("\nSo'nggi videolar:")
        for i, v in enumerate(d["recent"], 1):
            lines.append(f"{i}. {v['title'][:60]}\n   👁 {v['views']}  👍 {v['likes']}  💬 {v['comments']}\n   https://youtube.com/shorts/{v['id']}")
        best = max(d["recent"], key=lambda x: x["views"])
        lines.append(f"\n🏆 Eng yaxshisi: {best['title'][:60]} ({best['views']} ko'rish)")
    return "\n".join(lines)


def trending_music(region: str, limit: int = 15, creds=None, key: Optional[str] = None) -> list:
    """Hududdagi eng ommabop musiqa videolari (kategoriya 10). Faqat metadata — audio yuklab olinmaydi."""
    yt = _svc(creds=None if key else creds, key=key)
    resp = yt.videos().list(
        part="snippet,statistics", chart="mostPopular", videoCategoryId="10",
        regionCode=region, maxResults=limit,
    ).execute()
    out = []
    for it in resp.get("items", []):
        out.append({
            "id": it["id"],
            "title": it["snippet"]["title"],
            "channel": it["snippet"]["channelTitle"],
            "views": int(it.get("statistics", {}).get("viewCount", 0)),
        })
    return out
