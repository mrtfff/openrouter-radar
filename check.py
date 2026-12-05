import json
import os
import re
import sys
import urllib.error
import urllib.request

OPENROUTER_URL = "https://openrouter.ai/api/v1/models?output_modalities=all"
STATE_FILE = "models.json"


def get_telegram_chats():
    """TELEGRAM_CHAT_ID ve TELEGRAM_CHAT_IDS'ten alıcı listesi çıkarır.

    Virgül, noktalı virgül veya boşlukla ayrılmış birden fazla ID desteklenir.
    Aynı ID birden fazla kez yazılırsa tek sefer gönderilir.
    """
    raw = ",".join([
        os.environ.get("TELEGRAM_CHAT_ID", ""),
        os.environ.get("TELEGRAM_CHAT_IDS", ""),
    ])
    chats = []
    for part in re.split(r"[,;\s]+", raw):
        part = part.strip()
        if part and part not in chats:
            chats.append(part)
    return chats


def send_notification(text):
    tg_token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    tg_chats = get_telegram_chats()
    ntfy_topic = os.environ.get("NTFY_TOPIC", "").strip()

    if tg_token and tg_chats:
        url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
        for tg_chat in tg_chats:
            payload = json.dumps({
                "chat_id": tg_chat,
                "text": text,
                "disable_web_page_preview": True
            }).encode("utf-8")
            req = urllib.request.Request(
                url, data=payload, headers={"Content-Type": "application/json"}
            )
            try:
                urllib.request.urlopen(req, timeout=15)
                print(f"Telegram gonderildi: {tg_chat}")
            except urllib.error.HTTPError as e:
                # Ornek: sohbet baslatilmamis (403) veya hatali ID (400)
                body = e.read().decode("utf-8", "replace")
                print(f"Telegram hatası ({tg_chat}): {e.code} {body}")
            except Exception as e:
                print(f"Telegram hatası ({tg_chat}): {e}")

    if ntfy_topic:
        url = f"https://ntfy.sh/{ntfy_topic}"
        req = urllib.request.Request(
            url,
            data=text.encode("utf-8"),
            headers={"Title": "OpenRouter Stealth Radar", "Priority": "high"}
        )
        try:
            urllib.request.urlopen(req, timeout=15)
        except Exception as e:
            print(f"ntfy hatası: {e}")


def is_stealth_model(m):
    m_id = m.get("id", "").lower()
    name = (m.get("name") or "").lower()
    desc = (m.get("description") or "").lower()

    # 1. Resmi stealth/ sağlayıcısı (ox-alpha, crouton-alpha, space-bunny-alpha vb.)
    if m_id.startswith("stealth/"):
        return True

    # 2. ID veya isimde doğrudan "stealth" geçiyorsa
    if "stealth" in m_id or "stealth" in name:
        return True

    # 3. Açıklamada aktif stealth/gizli model olduğu yazıyorsa
    if "is a stealth model" in desc or "is an anonymous" in desc:
        return True

    return False


def main():
    # Elle test: RADAR_TEST_MESSAGE doluysa model kontrolü yapmadan
    # sadece bu mesajı tüm alıcılara gönderir.
    test_message = os.environ.get("RADAR_TEST_MESSAGE", "").strip()
    if test_message:
        send_notification(f"🧪 Radar test mesajı:\n{test_message}")
        return

    req = urllib.request.Request(
        OPENROUTER_URL,
        headers={"User-Agent": "OpenRouter-Stealth-Radar/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"API hatası, bu tur atlanıyor: {e}")
        sys.exit(0)

    models = data.get("data", [])
    if not models:
        print("Boş model listesi, atlanıyor.")
        sys.exit(0)

    is_first_run = not os.path.exists(STATE_FILE)
    known_ids = set()
    if not is_first_run:
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            # Eski sözlük formatından liste formatına sorunsuz geçiş
            known_ids = set(loaded.keys() if isinstance(loaded, dict) else loaded)
        except (json.JSONDecodeError, OSError) as e:
            # Bozuk/okunamayan state tüm turu düşürmesin: sıfırla, bir kez
            # karşılama mesajı at ve dosyayı yeniden yaz.
            print(f"State okunamadı, sıfırlanıyor: {e}")
            is_first_run = True

    # Sadece stealth modelleri filtrele
    current_stealth = [m for m in models if is_stealth_model(m)]
    current_ids = sorted([m["id"] for m in current_stealth])

    if set(current_ids) != known_ids:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(current_ids, f, indent=2)

    if is_first_run:
        send_notification(
            f"✅ OpenRouter Stealth Radar Başlatıldı!\n"
            f"Şu an aktif stealth model sayısı: {len(current_ids)}"
        )
        return

    # Yeni eklenen stealth modelleri bildir
    for m in current_stealth:
        if m["id"] not in known_ids:
            ctx_len = m.get("context_length")
            ctx = f"{round(ctx_len / 1024)}K" if ctx_len else "?"
            msg = (
                f"🕵️‍♂️ YENİ STEALTH MODEL!\n"
                f"🤖 İsim: {m.get('name', m['id'])}\n"
                f"🆔 ID: {m['id']}\n"
                f"📏 Context: {ctx}\n"
                f"🔗 https://openrouter.ai/{m['id']}"
            )
            send_notification(msg)


if __name__ == "__main__":
    main()
