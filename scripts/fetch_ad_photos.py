"""Baixa as fotos de estoque (Pixabay) usadas nos banners. Roda no GitHub Actions (precisa de PIXABAY_API_KEY)."""
import json, os, sys, urllib.parse, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHOTOS = {"ingles": 927394, "espanhol": 4118058}
key = os.environ.get("PIXABAY_API_KEY", "")
out = os.path.join(ROOT, "static", "ads")
os.makedirs(out, exist_ok=True)
credits_path = os.path.join(out, "credits.json")
credits = json.load(open(credits_path)) if os.path.exists(credits_path) else {}
if not key:
    print("Sem PIXABAY_API_KEY: banners ficam com a ilustração."); sys.exit(0)
for name, pid in PHOTOS.items():
    dest = os.path.join(out, f"{name}.jpg")
    if os.path.exists(dest):
        continue
    try:
        api = "https://pixabay.com/api/?" + urllib.parse.urlencode({"key": key, "id": pid})
        hit = json.loads(urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0"}), timeout=25).read())["hits"][0]
        data = urllib.request.urlopen(urllib.request.Request(hit["webformatURL"].replace("_640", "_960") if False else hit["largeImageURL"], headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read()
        open(dest, "wb").write(data)
        credits[name] = {"user": hit.get("user", ""), "page": hit.get("pageURL", "")}
        print("OK", name, len(data))
    except Exception as e:  # noqa: BLE001
        print("falhou", name, e)
json.dump(credits, open(credits_path, "w"), ensure_ascii=False, indent=1)
