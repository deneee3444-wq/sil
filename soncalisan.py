import os
import re
import base64
import time
import json
import requests
from urllib.parse import urlparse, parse_qs
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# ── Ayarlar ────────────────────────────────────────────────
FIREBASE_API_KEY = "AIzaSyAzUV2NNUOlLTL04jwmUw9oLhjteuv6Qr4"
EMAIL            = "s.t.ev.e.cr.a.f.tstor.y@gmail.com"
CONTINUE_URL     = "https://www.mage.space/explore?onboarding=1"
SCOPES           = ["https://www.googleapis.com/auth/gmail.readonly"]

FIREBASE_HEADERS = {
    "Content-Type": "application/json",
    "Origin": "https://www.mage.space",
    "x-client-version": "Chrome/JsCore/10.14.1/FirebaseCore-web",
    "x-firebase-gmpid": "1:816167389238:web:a5e9b7798fccb4ca517097",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
}

MAGE_HEADERS_BASE = {
    "accept": "text/x-component",
    "accept-language": "tr-TR,tr;q=0.9",
    "content-type": "text/plain;charset=UTF-8",
    "origin": "https://www.mage.space",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
}

# ── ADIM 1: Magic link isteği gönder ──────────────────────
def adim1_magic_link_gonder():
    print("\n" + "="*60)
    print("📨 ADIM 1: Magic link e-posta isteği gönderiliyor...")
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={FIREBASE_API_KEY}"
    payload = {
        "requestType": "EMAIL_SIGNIN",
        "email": EMAIL,
        "clientType": "CLIENT_TYPE_WEB",
        "continueUrl": CONTINUE_URL,
        "canHandleCodeInApp": True
    }
    resp = requests.post(url, headers=FIREBASE_HEADERS, json=payload)
    data = resp.json()
    print(f"   ✅ Sonuç → HTTP {resp.status_code}: {data}")
    return data

# ── ADIM 2: Gmail bağlan ───────────────────────────────────
def adim2_gmail_baglan():
    print("\n" + "="*60)
    print("📬 ADIM 2: Gmail bağlantısı kuruluyor...")
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as token:
            token.write(creds.to_json())
    service = build("gmail", "v1", credentials=creds)
    print("   ✅ Gmail bağlantısı başarılı!")
    return service

# ── ADIM 2 (devam): Mailden magic link çek ─────────────────
def adim2_magic_link_al(service, bekleme_suresi=120, kontrol_araligi=5):
    print(f"   ⏳ Mage magic link maili bekleniyor (maks {bekleme_suresi}s)...")

    def govdeden_link_cek(mesaj):
        def parcalari_tara(payload):
            body_data = payload.get("body", {}).get("data", "")
            if body_data:
                metin = base64.urlsafe_b64decode(body_data).decode("utf-8", errors="ignore")
                eslesen = re.findall(
                    r'https://www\.mage\.space/[^\s"\'<>]+oobCode=[^\s"\'<>&]+(?:&[^\s"\'<>]*)*',
                    metin
                )
                if eslesen:
                    return eslesen[0]
            for part in payload.get("parts", []):
                sonuc = parcalari_tara(part)
                if sonuc:
                    return sonuc
            return None

        link = parcalari_tara(mesaj["payload"])
        if link:
            link = link.replace("&amp;", "&")
            print(f"   🔗 Magic link bulundu: {link[:80]}...")
            return link
        return None

    for deneme in range(bekleme_suresi // kontrol_araligi):
        time.sleep(kontrol_araligi)
        print(f"   🔄 {deneme+1}. kontrol...")
        sonuc = service.users().messages().list(
            userId="me",
            q='subject:"Sign in to" newer_than:1d',
            maxResults=10
        ).execute()
        mesajlar = sonuc.get("messages", [])
        if not mesajlar:
            continue
        for msg in mesajlar:
            detay = service.users().messages().get(
                userId="me", id=msg["id"], format="full"
            ).execute()
            headers = {h["name"]: h["value"] for h in detay["payload"]["headers"]}
            subject = headers.get("Subject", "")
            sender  = headers.get("From", "")
            mage_match = (
                "Sign in to" in subject and (
                    "mage" in subject.lower() or "mage.space" in sender.lower()
                )
            )
            if mage_match:
                print(f"   ✅ Mail bulundu: {subject}")
                link = govdeden_link_cek(detay)
                if link:
                    return link
    raise TimeoutError("❌ Mage magic link maili süresi içinde gelmedi.")

# ── ADIM 3: Firebase project config GET ───────────────────
def adim3_project_config():
    print("\n" + "="*60)
    print("🔧 ADIM 3: Firebase project config alınıyor...")
    url = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/getProjectConfig?key={FIREBASE_API_KEY}&cb={int(time.time()*1000)}"
    headers = {**FIREBASE_HEADERS, "Content-Type": "application/json"}
    resp = requests.get(url, headers=headers)
    data = resp.json()
    print(f"   ✅ HTTP {resp.status_code} | authorizedDomains sayısı: {len(data.get('authorizedDomains', []))}")
    return data

# ── ADIM 5: oobCode parse et & Firebase ile giriş ─────────
def adim5_firebase_giris(magic_url):
    print("\n" + "="*60)
    print("🔑 ADIM 5: Firebase signInWithEmailLink...")
    params = parse_qs(urlparse(magic_url).query)
    oob_code = params.get("oobCode", [None])[0]
    if not oob_code:
        raise ValueError("❌ oobCode URL'de bulunamadı!")
    print(f"   oobCode: {oob_code[:30]}...")

    url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithEmailLink?key={FIREBASE_API_KEY}"
    payload = {"email": EMAIL, "oobCode": oob_code}
    resp = requests.post(url, headers=FIREBASE_HEADERS, json=payload)
    data = resp.json()
    if "idToken" not in data:
        raise Exception(f"❌ Giriş başarısız: {data}")
    print(f"   ✅ idToken  : {data['idToken'][:40]}...")
    print(f"   ✅ localId  : {data.get('localId')}")
    print(f"   ✅ email    : {data.get('email')}")
    return data, oob_code

# ── ADIM 6: accounts:lookup ────────────────────────────────
def adim6_lookup(id_token):
    print("\n" + "="*60)
    print("👤 ADIM 6: Firebase accounts:lookup...")
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={FIREBASE_API_KEY}"
    payload = {"idToken": id_token}
    resp = requests.post(url, headers=FIREBASE_HEADERS, json=payload)
    data = resp.json()
    user = data.get("users", [{}])[0]
    print(f"   ✅ localId        : {user.get('localId')}")
    print(f"   ✅ email          : {user.get('email')}")
    print(f"   ✅ emailVerified  : {user.get('emailVerified')}")
    print(f"   ✅ emailLinkSignin: {user.get('emailLinkSignin')}")
    return data

# ── ADIM 6b: __session cookie al (idToken → session JWT) ──
def adim6b_session_cookie_al(session, id_token, oob_code):
    """
    idToken'ı kullanarak mage.space'ten __session cookie alır.
    Bu, sil.py'deki step3b_mage_session_al() ile aynı mantık.
    Sunucu idToken'ı alıp Firebase Admin createSessionCookie ile
    __session JWT'si oluşturur ve Set-Cookie olarak döner.
    """
    print("\n" + "="*60)
    print("🍪 ADIM 6b: __session cookie alınıyor (idToken → session)...")
    
    url = (
        f"https://www.mage.space/explore?onboarding=1"
        f"&apiKey={FIREBASE_API_KEY}"
        f"&oobCode={oob_code}"
        f"&mode=signIn&lang=en"
    )
    
    # idToken'ı payload olarak gönder — sunucu bunu alıp session cookie oluşturur
    payload = json.dumps([id_token])
    
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "4004fa8154c009bd653c4222ef20aac441a3043a9e",
        "next-router-state-tree": _router_state_tree(oob_code),
        "referer": url,
    }
    
    resp = session.post(url, headers=headers, data=payload)
    print(f"   HTTP {resp.status_code}")
    print(f"   Response (ilk 200 karakter): {resp.text[:200]}")
    
    # Set-Cookie header'ından __session çek
    set_cookie = resp.headers.get("set-cookie", "")
    match = re.search(r'__session=([^;]+)', set_cookie)
    if match:
        session_cookie = match.group(1)
        session.cookies.set("__session", session_cookie, domain="www.mage.space", path="/")
        print(f"   ✅ __session cookie alındı (Set-Cookie): {session_cookie[:40]}...")
        return session_cookie
    
    # session.cookies'den kontrol et (requests otomatik set etmiş olabilir)
    if "__session" in session.cookies:
        print(f"   ✅ __session cookie alındı (auto): {session.cookies['__session'][:40]}...")
        return session.cookies['__session']
    
    # Bulunamadıysa debug bilgisi ver
    print(f"   ⚠️  __session cookie alınamadı!")
    print(f"   Set-Cookie headers: {resp.headers.get('set-cookie', 'YOK')[:200]}")
    print(f"   Tüm response headers:")
    for k, v in resp.headers.items():
        if 'cookie' in k.lower() or 'session' in k.lower():
            print(f"      {k}: {v[:100]}")
    
    # Fallback: idToken'ı doğrudan __session olarak dene
    print("   ⚠️  Fallback: idToken doğrudan __session olarak set ediliyor...")
    session.cookies.set("__session", id_token, domain="www.mage.space", path="/")
    return id_token

# ── ADIM 7: mage.space explore server action (oturum kur) ──
def adim7_mage_session(session, oob_code):
    print("\n" + "="*60)
    print("🌐 ADIM 7: mage.space oturum server action...")
    url = (
        f"https://www.mage.space/explore?onboarding=1"
        f"&apiKey={FIREBASE_API_KEY}"
        f"&oobCode={oob_code}"
        f"&mode=signIn&lang=en"
    )
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "00245a0b70f1ba436b2abe58fc19beac1d9baeeec3",
        "next-router-state-tree": _router_state_tree(oob_code),
        "referer": url,
    }
    resp = session.post(url, headers=headers, data="[]")
    print(f"   ✅ HTTP {resp.status_code}")
    print(f"   Response (ilk 200 karakter): {resp.text[:200]}")
    
    # __session cookie kontrol
    if "__session" in session.cookies:
        print(f"   🍪 __session cookie mevcut: {session.cookies['__session'][:40]}...")
    
    return resp.text

# ── ADIM 8: userMembership kontrol ────────────────────────
def adim8_membership(session, oob_code):
    print("\n" + "="*60)
    print("💳 ADIM 8: mage.space membership kontrol...")
    url = (
        f"https://www.mage.space/explore?onboarding=1"
        f"&apiKey={FIREBASE_API_KEY}"
        f"&oobCode={oob_code}"
        f"&mode=signIn&lang=en"
    )
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "7fd5b6c358c95a20468ba9513b91864fed302c6b65",
        "next-router-state-tree": _router_state_tree(oob_code),
        "referer": url,
    }
    resp = session.post(url, headers=headers, data="[]")
    print(f"   ✅ HTTP {resp.status_code}")
    print(f"   Response: {resp.text[:300]}")
    return resp.text

def _router_state_tree(oob_code):
    import urllib.parse
    page = f'/explore?onboarding=1&apiKey={FIREBASE_API_KEY}&oobCode={oob_code}&mode=signIn&lang=en'
    page_key = f'__PAGE__?{{"onboarding":"1","apiKey":"{FIREBASE_API_KEY}","oobCode":"{oob_code}","mode":"signIn","lang":"en"}}'
    tree = ["", {"children": ["explore", {"children": [page_key, {}, page, "refresh"]}]}, None, None, True]
    return urllib.parse.quote(json.dumps(tree), safe='')

def adim9_profile_sync(session, oob_code, local_id):
    print("\n" + "="*60)
    print("🔄 ADIM 9: mage.space profil senkronizasyonu...")
    url = (
        f"https://www.mage.space/explore?onboarding=1"
        f"&apiKey={FIREBASE_API_KEY}"
        f"&oobCode={oob_code}"
        f"&mode=signIn&lang=en"
    )
    payload = json.dumps([local_id, "$undefined"])
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "60fbf9c6e97689cc92c14fb6fd8cd6e7eb95ee2480",
        "next-router-state-tree": _router_state_tree(oob_code),
        "referer": url,
        "content-length": str(len(payload)),
    }
    resp = session.post(url, headers=headers, data=payload)
    print(f"   ✅ HTTP {resp.status_code}")
    print(f"   Response: {resp.text[:300]}")
    return resp.text

def adim10_gems(session, oob_code):
    print("\n" + "="*60)
    print("💎 ADIM 10: mage.space gem/token bilgisi alınıyor...")
    url = (
        f"https://www.mage.space/explore?onboarding=1"
        f"&apiKey={FIREBASE_API_KEY}"
        f"&oobCode={oob_code}"
        f"&mode=signIn&lang=en"
    )
    payload = "[]"
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "00bc62c146d5aaa0ad44e56f342716e57dc83efaaf",
        "next-router-state-tree": _router_state_tree(oob_code),
        "referer": url,
        "content-length": "2",
    }
    resp = session.post(url, headers=headers, data=payload)
    print(f"   ✅ HTTP {resp.status_code}")
    print(f"\n{'='*60}\n🎯 FINAL RESPONSE (ADIM 10):\n{'='*60}")
    print(resp.text)

    matches = re.findall(r'\{[^{}]+\}', resp.text)
    for m in matches:
        try:
            parsed = json.loads(m)
            if any(k in parsed for k in ("membership", "onDemand", "total")):
                print(f"✅ Gem bilgisi:")
                print(f"   membership : {parsed.get('membership')}")
                print(f"   onDemand   : {parsed.get('onDemand')}")
                print(f"   total      : {parsed.get('total')}")
        except:
            pass
    return resp.text

# ── ADIM 11: İçerik ayarlarını değiştir (settings) ────────
def adim11_settings(session):
    print("\n" + "="*60)
    print("⚙️  ADIM 11: mage.space içerik ayarları değiştiriliyor...")
    url = "https://www.mage.space/settings"
    payload = json.dumps([{
        "rating": "M+",
        "moderation": ["suggestive", "nudity", "violence", "nsfw"]
    }])
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "403d0eb104c134d56b2406261bf1fb90279d3f8030",
        "next-router-state-tree": _settings_router_state_tree(),
        "referer": "https://www.mage.space/settings",
    }
    resp = session.post(url, headers=headers, data=payload)
    print(f"   ✅ HTTP {resp.status_code}")
    print(f"   Response: {resp.text[:300]}")
    return resp.text

def _settings_router_state_tree():
    import urllib.parse
    tree = ["", {"children": ["settings", {"children": ["__PAGE__", {}, "/settings", "refresh"]}]}, None, None, True]
    return urllib.parse.quote(json.dumps(tree), safe='')

def _explore_router_state_tree():
    import urllib.parse
    tree = ["", {"children": ["explore", {"children": ["__PAGE__", {}, "/explore", "refresh"]}]}, None, None, True]
    return urllib.parse.quote(json.dumps(tree), safe='')

# ── ADIM 12: Resim yükle → CDN URL al ────────────────────
def adim12_resim_yukle(session, resim_yolu, local_id):
    print("\n" + "="*60)
    print(f"📤 ADIM 12: Resim yükleniyor → {resim_yolu}")
    if not os.path.exists(resim_yolu):
        print(f"   ❌ Dosya bulunamadı: {resim_yolu}")
        return None

    with open(resim_yolu, "rb") as f:
        ham = f.read()

    # MIME türünü uzantıdan tahmin et
    uzanti = os.path.splitext(resim_yolu)[1].lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    mime = mime_map.get(uzanti, "image/jpeg")

    b64 = base64.b64encode(ham).decode("utf-8")
    data_uri = f"data:{mime};base64,{b64}"

    payload = json.dumps([data_uri, local_id])

    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "60b80f08a867ba84df1c0c9354a85ae5eccc3f9f31",
        "next-router-state-tree": _explore_router_state_tree(),
        "referer": "https://www.mage.space/explore",
    }
    resp = session.post("https://www.mage.space/explore", headers=headers, data=payload.encode("utf-8"), timeout=120)
    print(f"   ✅ HTTP {resp.status_code}")

    # CDN URL'yi yanıttan çek
    cdn_url = None
    for satir in resp.text.splitlines():
        if satir.startswith("1:"):
            deger = satir[2:].strip().strip('"')
            if deger.startswith("http"):
                cdn_url = deger
                break

    if not cdn_url:
        # regex ile dene
        match = re.search(r'"(https://cdn3\.mage\.space/uploads/[^"]+)"', resp.text)
        if match:
            cdn_url = match.group(1)

    if cdn_url:
        print(f"   ✅ CDN URL: {cdn_url}")
    else:
        print(f"   ❌ CDN URL alınamadı. Yanıt:\n{resp.text[:500]}")
    return cdn_url

# ── ADIM 13: Görsel üret ─────────────────────────────────
def adim13_gorsel_uret(
    session,
    cdn_url,
    id_token,
    prompt="hello",
    model_id="mango-v2",
    architecture="mango",
    aspect_ratio="portrait",
    resolution="2K",
    fast_mode=True,
):
    print("\n" + "="*60)
    print(f"🎨 ADIM 13: Görsel üretiliyor → prompt: '{prompt}' | model: {model_id}")

    payload_obj = [{
        "architectureConfig": {
            "seed": None,
            "prompt": prompt,
            "model_id": model_id,
            "fast_mode": fast_mode,
            "resolution": resolution,
            "architecture": architecture,
            "aspect_ratio": aspect_ratio,
            "prompt_extend": False,
            "additional_images": [],
            "image": cdn_url,
        },
        "architectureConfigToSave": "$0:0:architectureConfig",
        "authToken": id_token,
        "conceptId": None,
        "activePowerPack": None,
    }]

    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "40b4e3d260af5ec332817cad1adf8470dbac10537b",
        "next-router-state-tree": _explore_router_state_tree(),
        "referer": "https://www.mage.space/explore",
    }
    resp = session.post(
        "https://www.mage.space/explore",
        headers=headers,
        data=json.dumps(payload_obj).encode("utf-8"),
        timeout=120,
    )
    print(f"   ✅ HTTP {resp.status_code}")
    print(f"   Response (ilk 300 karakter): {resp.text[:300]}")

    # history_id çek
    h_match = re.search(r'"history_id":"([^"]+)"', resp.text)
    if h_match:
        history_id = h_match.group(1)
        print(f"   ✅ History ID: {history_id}")
        return history_id
    else:
        print(f"   ❌ History ID alınamadı.")
        return None

# ── ADIM 14: Sonucu bekle (/creations polling) ───────────
def _creations_router_state_tree():
    import urllib.parse
    tree = ["", {"children": ["creations", {"children": ["__PAGE__", {}, "/creations", "refresh"]}]}, None, None, True]
    return urllib.parse.quote(json.dumps(tree), safe='')

def adim14_sonuc_bekle(session, history_id, local_id, maks_deneme=60, aralik=5):
    """
    /creations endpoint'ini polling ile sorgulayarak sonucu bekler.
    Tarayıcıdaki gibi: POST /creations → histories array → history_id eşleştir.
    """
    print("\n" + "="*60)
    print(f"⏳ ADIM 14: Sonuç bekleniyor (History: {history_id[:20]}...)")
    print(f"   İlk bekleme (üretim süresi için 15s)...")
    time.sleep(15)  # İlk bekleme — üretim genelde 13-20s sürüyor

    url = "https://www.mage.space/creations"
    payload = json.dumps([local_id, 100, 0, {"status": "success", "type": "$undefined"}])
    headers = {
        **MAGE_HEADERS_BASE,
        "next-action": "78e94247359b1e376c258d471702a625a78c66df7b",
        "next-router-state-tree": _creations_router_state_tree(),
        "referer": "https://www.mage.space/creations",
    }

    for i in range(maks_deneme):
        resp = session.post(url, headers=headers, data=payload, timeout=30)
        print(f"   🔄 Kontrol {i+1}/{maks_deneme} (HTTP {resp.status_code})")

        # Yanıttan history_id'yi ara
        if history_id not in resp.text:
            print(f"      History henüz listede yok")
            time.sleep(aralik)
            continue

        # Response'u JSON olarak parse et
        # Format: "0:{...}\n1:{...}" — satır satır oku
        histories_data = None
        for line in resp.text.splitlines():
            # "1:{...}" formatındaki satırı bul (histories içeren)
            if line.startswith("1:"):
                try:
                    histories_data = json.loads(line[2:])
                except json.JSONDecodeError:
                    pass

        if not histories_data or "histories" not in histories_data:
            print(f"      History bulundu ama JSON parse edilemedi")
            # Fallback: regex ile dene
            img_match = re.search(
                r'"image":"(https://cdn3\.mage\.space/temp/[^"]+)"',
                resp.text
            )
            if img_match:
                result_url = img_match.group(1)
                print(f"\n   ✨ Resim hazır (regex fallback)!")
                print(f"   🔗 URL: {result_url}")
                return result_url
            time.sleep(aralik)
            continue

        # Hedef history'yi bul
        for h in histories_data["histories"]:
            if h.get("id") != history_id:
                continue

            status = h.get("status", "unknown")
            print(f"      Status: {status}")

            if status == "failed":
                print(f"   ❌ Üretim başarısız! Hata: {h.get('error')}")
                return None

            if status == "success":
                # result → data → image yolunu takip et
                result = h.get("result", {})
                data = result.get("data", {})
                image_url = data.get("image")
                if image_url:
                    print(f"\n   ✨ Resim hazır!")
                    print(f"   🔗 URL: {image_url}")
                    return image_url
                else:
                    print(f"      ⚠️ Status success ama image URL yok!")
                    print(f"      data keys: {list(data.keys())}")
            else:
                print(f"      Hâlâ işleniyor...")
            break

        time.sleep(aralik)

    print("   ❌ Zaman aşımı — sonuç alınamadı.")
    return None

# ══════════════════════════════════════════════════════════
# ANA AKIŞ
# ══════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("\n🚀 MAGE.SPACE TAM GİRİŞ AKIŞI BAŞLIYOR")
    print("="*60)

    # ── Ayarlanabilir parametreler ─────────────────────────
    RESIM_YOLU   = "test.jpg"        # Yüklenecek resim dosyası
    PROMPT       = "hello"           # Üretim prompt'u
    MODEL_ID     = "mango-v2"        # Model: mango-v2, guava-pro, vb.
    ARCHITECTURE = "mango"           # Mimari: mango, guava, vb.
    ASPECT_RATIO = "portrait"        # portrait, landscape, square, cinema
    RESOLUTION   = "2K"              # 1K, 2K
    FAST_MODE    = True

    # requests.Session → cookie'leri adımlar arasında taşı
    session = requests.Session()
    session.headers.update({
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
    })

    # ADIM 1: Magic link gönder
    adim1_magic_link_gonder()

    # ADIM 2: Gmail'den magic link al
    gmail_service = adim2_gmail_baglan()
    magic_url = adim2_magic_link_al(gmail_service, bekleme_suresi=120, kontrol_araligi=5)

    # ADIM 3: Firebase project config
    adim3_project_config()

    # ADIM 5: Firebase giriş → idToken
    firebase_data, oob_code = adim5_firebase_giris(magic_url)
    id_token  = firebase_data["idToken"]
    local_id  = firebase_data["localId"]

    # ADIM 6: accounts:lookup
    adim6_lookup(id_token)

    # ADIM 6b: __session cookie al (KRİTİK - bu olmadan 9 ve 10 çalışmaz!)
    adim6b_session_cookie_al(session, id_token, oob_code)

    # ADIM 7-10: mage.space server actions (giriş akışı)
    adim7_mage_session(session, oob_code)
    adim8_membership(session, oob_code)
    adim9_profile_sync(session, oob_code, local_id)
    adim10_gems(session, oob_code)

    # ADIM 11: İçerik ayarlarını M+ yap
    adim11_settings(session)

    # ADIM 12: Resim yükle
    cdn_url = adim12_resim_yukle(session, RESIM_YOLU, local_id)
    if not cdn_url:
        print("\n❌ Resim yüklenemedi, işlem durduruluyor.")
        exit(1)

    # ADIM 13: Görsel üret
    history_id = adim13_gorsel_uret(
        session, cdn_url, id_token,
        prompt=PROMPT,
        model_id=MODEL_ID,
        architecture=ARCHITECTURE,
        aspect_ratio=ASPECT_RATIO,
        resolution=RESOLUTION,
        fast_mode=FAST_MODE,
    )
    if not history_id:
        print("\n❌ Üretim tetiklenemedi, işlem durduruluyor.")
        exit(1)

    # ADIM 14: Sonucu bekle (SSE event stream)
    result_url = adim14_sonuc_bekle(session, history_id, local_id)
    if result_url:
        print(f"\n{'='*60}")
        print(f"🎉 TAMAMLANDI! Üretilen görsel:")
        print(f"🔗 {result_url}")
        print(f"{'='*60}")
    else:
        print("\n❌ Sonuç alınamadı.")

    print("\n✅ TÜM ADIMLAR TAMAMLANDI!")