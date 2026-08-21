"""
Slot provider custom yang bisa disimpan.

Preset bawaan di src/llm_client.py sifatnya tetap. Modul ini menambah slot yang
kamu definisikan sendiri - endpoint, key, dan model masing-masing - lalu tinggal
dipilih dari dropdown seperti provider lain. Berguna untuk gateway/router
(OneAPI, LiteLLM, new-api, dsb) atau endpoint internal.

KEAMANAN: file penyimpanannya berisi API KEY dalam bentuk teks biasa, sama seperti
`.env`. Karena itu `custom_providers.json` didaftarkan di `.gitignore`. Jangan
memindahkannya ke folder yang ikut dibagikan.
"""
import json
from pathlib import Path

import config

SLOT_PATH = config.ROOT_DIR / "custom_providers.json"
PREFIX = "custom:"


def _normalisasi(slot: dict) -> dict:
    return {
        "nama": str(slot.get("nama", "")).strip(),
        "base_url": str(slot.get("base_url", "")).strip(),
        "api_key": str(slot.get("api_key", "")).strip(),
        "model": str(slot.get("model", "")).strip(),
    }


def muat_slot() -> list:
    """Baca semua slot. Return [] kalau file tidak ada atau rusak - jangan pernah
    menggagalkan startup UI hanya karena file konfigurasi opsional bermasalah."""
    if not SLOT_PATH.is_file():
        return []
    try:
        data = json.loads(SLOT_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"[provider_store] {SLOT_PATH.name} tidak terbaca ({exc}) - diabaikan")
        return []

    slots = data.get("slots", data if isinstance(data, list) else [])
    hasil = []
    for s in slots:
        if not isinstance(s, dict):
            continue
        n = _normalisasi(s)
        if n["nama"] and n["base_url"]:
            hasil.append(n)
    return hasil


def simpan_slot(slots: list) -> Path:
    SLOT_PATH.write_text(
        json.dumps({
            "catatan": "Berisi API key dalam teks biasa. Sudah masuk .gitignore - "
                       "jangan pindahkan ke folder yang dibagikan.",
            "slots": [_normalisasi(s) for s in slots],
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return SLOT_PATH


def kunci_untuk(nama: str) -> str:
    """Key dropdown untuk sebuah slot, mis. 'custom:Router Kantor'."""
    return PREFIX + nama.strip()


def adalah_slot(kunci: str) -> bool:
    return bool(kunci) and kunci.startswith(PREFIX)


def cari_slot(kunci: str):
    """Slot yang cocok dengan key dropdown, atau None."""
    if not adalah_slot(kunci):
        return None
    nama = kunci[len(PREFIX):]
    for s in muat_slot():
        if s["nama"] == nama:
            return s
    return None


def sebagai_preset(slot: dict):
    """Ubah slot jadi ProviderPreset supaya bisa dipakai seperti provider bawaan."""
    from .llm_client import ProviderPreset
    return ProviderPreset(
        key=kunci_untuk(slot["nama"]),
        label=f"🔧 {slot['nama']}",
        backend="openai_compatible",
        base_url=slot.get("base_url", ""),
        api_key_placeholder="sk-...",
        default_model=slot.get("model", ""),
        note="Your own custom slot. Endpoint and key live in custom_providers.json.",
    )


def semua_preset() -> list:
    """Preset bawaan + semua slot custom, untuk mengisi dropdown provider."""
    from .llm_client import PROVIDER_PRESETS
    return list(PROVIDER_PRESETS) + [sebagai_preset(s) for s in muat_slot()]


def samarkan(key: str) -> str:
    """Tampilan aman sebuah key untuk daftar di UI: 'sk-a...9f2c'."""
    k = (key or "").strip()
    if not k:
        return "(empty)"
    if len(k) <= 10:
        return k[:2] + "…"
    return f"{k[:5]}…{k[-4:]}"
