"""
Abstraksi LLM multi-provider — ini yang bikin user "bebas pilih AI agent/API"
persis seperti di MoneyPrinterTurbo, tapi diimplementasi dengan cara yang lebih
ringan-maintenance: cuma 2 backend (Anthropic native + OpenAI-compatible generic),
dan hampir semua provider modern (OpenAI, Moonshot, DeepSeek, Qwen, Groq, Ollama,
OpenRouter, bahkan Gemini) resmi expose endpoint yang kompatibel format OpenAI,
jadi cukup ganti base_url.

Lihat PROVIDER_PRESETS di bawah untuk daftar preset siap pakai di UI.
"""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ProviderPreset:
    key: str
    label: str
    backend: str  # "anthropic" | "openai_compatible"
    base_url: Optional[str] = None
    api_key_placeholder: str = "sk-..."
    default_model: str = ""
    note: str = ""


PROVIDER_PRESETS = [
    ProviderPreset("anthropic", "Anthropic (Claude)", "anthropic",
                   default_model="claude-sonnet-5"),
    ProviderPreset("openai", "OpenAI", "openai_compatible",
                   base_url=None, default_model="gpt-4o-mini"),
    ProviderPreset("gemini", "Google Gemini", "openai_compatible",
                   base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                   # gemini-2.0-flash & gemini-2.5-flash sudah ditarik Google
                   # (HTTP 404 "no longer available") - diverifikasi 2026-08-18.
                   default_model="gemini-3.6-flash",
                   note="Newer models spend 'thinking tokens'. An empty reply means "
                        "you should raise max_tokens - it is not a connection failure."),
    ProviderPreset("moonshot", "Moonshot (Kimi)", "openai_compatible",
                   base_url="https://api.moonshot.cn/v1", default_model="moonshot-v1-8k"),
    ProviderPreset("deepseek", "DeepSeek", "openai_compatible",
                   base_url="https://api.deepseek.com",
                   # `deepseek-chat` dan `deepseek-reasoner` sudah TIDAK ada lagi di
                   # endpoint ini (diverifikasi 2026-08-18 lewat /models). Yang
                   # tersedia: deepseek-v4-flash, deepseek-v4-pro.
                   default_model="deepseek-v4-flash"),
    ProviderPreset("qwen", "Qwen (DashScope)", "openai_compatible",
                   base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                   default_model="qwen-plus"),
    ProviderPreset("groq", "Groq", "openai_compatible",
                   base_url="https://api.groq.com/openai/v1",
                   default_model="llama-3.3-70b-versatile"),
    ProviderPreset("openrouter", "OpenRouter", "openai_compatible",
                   base_url="https://openrouter.ai/api/v1",
                   default_model="anthropic/claude-sonnet-4.5"),
    ProviderPreset("ollama", "Ollama (local)", "openai_compatible",
                   base_url="http://localhost:11434/v1", api_key_placeholder="ollama",
                   default_model="llama3.1",
                   note="Start Ollama on your own machine first (ollama serve)."),
    ProviderPreset("custom", "Custom / other (OpenAI-compatible)", "openai_compatible",
                   base_url="", default_model="",
                   note="Enter your provider's base URL (OneAPI, LiteLLM, Azure, ...)."),
]

_PRESET_BY_KEY = {p.key: p for p in PROVIDER_PRESETS}


def get_preset(key: str) -> ProviderPreset:
    """Preset bawaan, ATAU slot custom milik user (key berawalan 'custom:').

    Import ditaruh di dalam fungsi supaya tidak ada lingkaran import: modul
    provider_store butuh ProviderPreset dari sini.
    """
    if key and key.startswith("custom:"):
        try:
            from . import provider_store
            slot = provider_store.cari_slot(key)
            if slot:
                return provider_store.sebagai_preset(slot)
        except Exception as exc:                      # noqa: BLE001
            print(f"[llm_client] slot custom '{key}' tidak terbaca: {exc}")
    return _PRESET_BY_KEY.get(key, PROVIDER_PRESETS[0])


class EmptyResponseError(RuntimeError):
    """Model terhubung tapi tidak mengembalikan teks apa pun.

    Dibedakan dari error jaringan/auth supaya pemanggil bisa memberi saran yang
    tepat (naikkan max_tokens / ganti model), bukan sekadar "gagal parse".
    """


@dataclass
class LLMConfig:
    provider: str = "anthropic"   # key dari PROVIDER_PRESETS
    api_key: str = ""
    base_url: str = ""            # override manual (opsional, dipakai kalau diisi)
    model: str = "claude-sonnet-5"


def chat(system: str, user_message: str, cfg: LLMConfig, max_tokens: int = 2000) -> str:
    """
    Satu pintu masuk untuk semua provider. Return teks response (string biasa).
    Melempar exception yang jelas kalau API key kosong / provider gagal.
    """
    preset = get_preset(cfg.provider)

    if not cfg.api_key and preset.key != "ollama":
        raise EnvironmentError(
            f"API key untuk provider '{preset.label}' belum diisi."
        )

    if preset.backend == "anthropic":
        return _chat_anthropic(system, user_message, cfg.api_key, cfg.model, max_tokens)
    return _chat_openai_compatible(
        system, user_message, cfg.api_key,
        cfg.base_url or preset.base_url, cfg.model, max_tokens,
    )


def _chat_anthropic(system: str, user_message: str, api_key: str, model: str, max_tokens: int) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": user_message}],
    )
    return "".join(b.text for b in resp.content if b.type == "text")


def _chat_openai_compatible(system: str, user_message: str, api_key: str,
                             base_url: str, model: str, max_tokens: int) -> str:
    import openai
    client = openai.OpenAI(api_key=api_key or "not-needed", base_url=base_url or None)
    resp = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_message},
        ],
    )
    choice = resp.choices[0]
    msg = choice.message
    content = (msg.content or "").strip()
    if content:
        return content

    # Balasan kosong. Ini TIDAK boleh diteruskan sebagai "" karena pemanggil akan
    # gagal parse JSON dengan pesan menyesatkan ("Expecting value: line 1 column 1")
    # yang menyembunyikan penyebab sebenarnya.

    # 1. Model reasoning (DeepSeek reasoner, dsb) menaruh keluaran di field terpisah.
    reasoning = (getattr(msg, "reasoning_content", None) or "").strip()
    if reasoning:
        return reasoning

    # 2. Selain itu: jelaskan apa yang sebenarnya terjadi.
    finish = getattr(choice, "finish_reason", "?")
    usage = getattr(resp, "usage", None)
    detail = f"finish_reason={finish}"
    if usage is not None:
        detail += f", token keluaran={getattr(usage, 'completion_tokens', '?')}"
        rincian = getattr(usage, "completion_tokens_details", None)
        thinking = getattr(rincian, "reasoning_tokens", None) if rincian else None
        if thinking:
            detail += f" (dipakai berpikir: {thinking})"

    saran = ""
    if finish == "length":
        saran = (" Token habis sebelum model sempat menjawab - naikkan max_tokens, "
                 "atau pakai model yang tidak memakai 'thinking token'.")

    raise EmptyResponseError(
        f"Model '{model}' mengembalikan balasan KOSONG ({detail}).{saran}"
    )
