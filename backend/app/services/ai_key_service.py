"""AI provider keys saved in the portal (US-59).

The Super Admin saves platform keys (institution_id NULL); a College Admin may
save the college's own. One key per owner is in use at a time.

Which key a request uses:
  1. the college's own key in use, when the Super Admin allows own keys there;
  2. the platform key in use;
  3. the server's settings (AI_PROVIDER / NVIDIA_API_KEY).
A failing key is reported, never silently replaced by the next one. Keys are
encrypted, never returned (last 4 characters only), logged or audited.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import ai_key_crypto
from app.ai import scans
from app.ai.base import ProviderError, ProviderNotConfigured, QuestionProvider
from app.ai.batched import BatchedProvider
from app.ai.factory import KEY_PROVIDERS, build_provider, default_model
from app.config import get_settings
from app.models import AiPlatformSettings, AiProviderKey, Institution
from app.services import ai_budget_service, chat_switch
from app.services.auth_service import AuthError, record_audit

NOT_READY = "AI keys cannot be saved yet: AI_KEYS_SECRET (32 or more random characters) is not set on the server."
UNREADABLE = "The saved AI key cannot be read. Ask an administrator to enter it again."
BAD_KEY = "Enter a valid API key"
BAD_MODEL = "Enter a model name"
NO_KEY = "Enter an API key first"
NOT_ALLOWED = "Your college cannot use its own AI key. Ask the Super Admin."
MAX_MODELS = 500

_KEY_RE = re.compile(r"[\x21-\x7e]{16,400}")
_MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")


def _provider(name: str) -> str:
    if name not in KEY_PROVIDERS:
        raise AuthError("Unknown AI provider", 404)
    return name


def _owner(institution_id: int | None):
    return (
        AiProviderKey.institution_id.is_(None)
        if institution_id is None
        else AiProviderKey.institution_id == institution_id
    )


async def _row(session: AsyncSession, institution_id: int | None, provider: str) -> AiProviderKey | None:
    return await session.scalar(
        select(AiProviderKey).where(_owner(institution_id), AiProviderKey.provider == provider)
    )


async def _lock_owner(session: AsyncSession, institution_id: int | None) -> None:
    """Changes to one owner's keys run one at a time."""
    if institution_id is None:
        await session.get(AiPlatformSettings, 1, with_for_update=True)
        return
    inst = await session.get(Institution, institution_id, with_for_update=True, populate_existing=True)
    if inst is None:
        raise AuthError("College not found", 404)


async def _check_allowed(session: AsyncSession, institution_id: int | None) -> None:
    if institution_id is None:
        return
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise AuthError("College not found", 404)
    if not inst.ai_own_key_allowed:
        raise AuthError(NOT_ALLOWED, 403)


def _clean_key(raw: str) -> str:
    key = raw.strip()
    if not _KEY_RE.fullmatch(key):
        raise AuthError(BAD_KEY, 422)
    return key


def _out(provider: str, row: AiProviderKey | None) -> dict:
    return {
        "provider": provider,
        "label": KEY_PROVIDERS[provider],
        "default_model": default_model(provider),
        "saved": row is not None,
        "last4": row.last4 if row else None,
        "model": row.model if row else None,
        "chat_model": row.chat_model if row else None,
        "scan_model": row.scan_model if row else None,
        "in_use": bool(row and row.in_use),
        "updated_at": row.updated_at if row else None,
        "tested_at": row.tested_at if row else None,
        "test_ok": row.test_ok if row else None,
    }


def _server_choice() -> tuple[str, str, bool]:
    """(provider, model, configured) from the server's settings."""
    s = get_settings()
    if s.ai_provider == "nvidia":
        return "nvidia", s.nvidia_model, bool(s.nvidia_api_key.strip())
    return s.ai_provider, "mock-1", s.ai_provider == "mock"


async def _key_in_use(session: AsyncSession, institution_id: int | None) -> tuple[AiProviderKey | None, bool]:
    """The saved key a request would use, and whether it is the college's own."""
    if institution_id is not None:
        inst = await session.get(Institution, institution_id)
        if inst is not None and inst.ai_own_key_allowed:
            own = await session.scalar(
                select(AiProviderKey).where(_owner(institution_id), AiProviderKey.in_use.is_(True))
            )
            if own is not None:
                return own, True
    platform = await session.scalar(
        select(AiProviderKey).where(_owner(None), AiProviderKey.in_use.is_(True))
    )
    return platform, False


def _model(row: AiProviderKey, chat: bool, scan: bool) -> str:
    return (chat and row.chat_model) or (scan and row.scan_model) or row.model


async def active(
    session: AsyncSession, institution_id: int | None = None, *, chat: bool = False, scan: bool = False
) -> dict:
    """What a request would use now: provider, model, configured, source.
    ``chat`` asks for the chatbot's model (US-63), ``scan`` for the one that
    reads scanned pages (US-135)."""
    row, own = await _key_in_use(session, institution_id)
    if row is None:
        provider, model, configured = _server_choice()
        return {"provider": provider, "model": model, "configured": configured, "source": "server"}
    return {
        "provider": row.provider, "model": _model(row, chat, scan),
        "configured": ai_key_crypto.ready(),
        "source": "college" if own else "platform",
    }


def _open(row: AiProviderKey) -> str:
    try:
        return ai_key_crypto.decrypt(row.encrypted_key, row.institution_id, row.provider)
    except ai_key_crypto.KeyStoreError as exc:
        raise ProviderNotConfigured(UNREADABLE) from exc


async def resolve(
    session: AsyncSession, institution_id: int | None = None, *, chat: bool = False, scan: bool = False
) -> QuestionProvider | None:
    """The provider for a request, or None to use the server's settings.
    Raises ProviderNotConfigured when the saved key cannot be used."""
    row, own = await _key_in_use(session, institution_id)
    if row is None:
        return None
    provider = build_provider(row.provider, _open(row), _model(row, chat, scan))
    provider.own_key = own
    return provider


# --- Managing keys ----------------------------------------------------------


async def list_keys(session: AsyncSession, institution_id: int | None) -> dict:
    rows = {
        r.provider: r
        for r in (await session.execute(select(AiProviderKey).where(_owner(institution_id)))).scalars()
    }
    out = {
        "can_save": ai_key_crypto.ready(),
        "chat_available": await chat_switch.available(session, institution_id),
        "active": await active(session, institution_id),
        "keys": [_out(p, rows.get(p)) for p in KEY_PROVIDERS],
    }
    if institution_id is not None:
        inst = await session.get(Institution, institution_id)
        if inst is None:
            raise AuthError("College not found", 404)
        out["allowed"] = inst.ai_own_key_allowed
        return out
    now = out["active"]
    out["active_priced"] = now["provider"] == "mock" or (
        await ai_budget_service.price_for(session, now["provider"], now["model"]) is not None
    )
    chat = await active(session, institution_id, chat=True)
    out["chat_priced"] = chat["provider"] == "mock" or (
        await ai_budget_service.price_for(session, chat["provider"], chat["model"]) is not None
    )
    scan = await active(session, institution_id, scan=True)
    out["scan_priced"] = scan["provider"] == "mock" or (
        await ai_budget_service.price_for(session, scan["provider"], scan["model"]) is not None
    )
    used = {
        r.institution_id: r
        for r in (
            await session.execute(
                select(AiProviderKey).where(
                    AiProviderKey.institution_id.is_not(None), AiProviderKey.in_use.is_(True)
                )
            )
        ).scalars()
    }
    colleges = (await session.execute(select(Institution).order_by(Institution.name))).scalars()
    out["colleges"] = [
        {
            "institution_id": c.id, "name": c.name, "code": c.code, "allowed": c.ai_own_key_allowed,
            "provider": used[c.id].provider if c.id in used else None,
            "model": used[c.id].model if c.id in used else None,
        }
        for c in colleges
    ]
    return out


async def save_key(
    session: AsyncSession, *, actor_id: int, institution_id: int | None, provider: str,
    api_key: str | None, model: str, in_use: bool, chat_model: str | None = None,
    scan_model: str | None = None,
) -> dict:
    """Add or replace a key, change its model, or start/stop using it.
    ``chat_model`` and ``scan_model``: None keeps the saved one, "" means the
    same as ``model``."""
    _provider(provider)
    await _lock_owner(session, institution_id)
    await _check_allowed(session, institution_id)
    model = (model or "").strip()
    if not _MODEL_RE.fullmatch(model):
        raise AuthError(BAD_MODEL, 422)
    chat_model, scan_model = (m if m is None else m.strip() for m in (chat_model, scan_model))
    if any(m and not _MODEL_RE.fullmatch(m) for m in (chat_model, scan_model)):
        raise AuthError(BAD_MODEL, 422)
    if not ai_key_crypto.ready():
        raise AuthError(NOT_READY, 503)
    new_key = _clean_key(api_key) if api_key and api_key.strip() else None
    row = await _row(session, institution_id, provider)
    if row is None and new_key is None:
        raise AuthError(NO_KEY, 422)
    chat = (row.chat_model if row else None) if chat_model is None else (chat_model or None)
    scan = (row.scan_model if row else None) if scan_model is None else (scan_model or None)
    models = {"model": model, "chat_model": chat, "scan_model": scan}
    previous = {**{name: getattr(row, name) for name in models}, "in_use": row.in_use} if row else None
    if in_use:
        # First, so that the "one key in use" index never sees two.
        await session.execute(
            update(AiProviderKey)
            .where(_owner(institution_id), AiProviderKey.provider != provider)
            .values(in_use=False)
        )
    if row is None:
        row = AiProviderKey(institution_id=institution_id, provider=provider)
        session.add(row)
    if new_key is not None:
        row.encrypted_key = ai_key_crypto.encrypt(new_key, institution_id, provider)
        row.last4 = new_key[-4:]
    if new_key is not None or previous is None or any(previous[m] != v for m, v in models.items()):
        row.tested_at = row.test_ok = None  # the last test was for something else
    for name, value in models.items():
        setattr(row, name, value)
    row.in_use = in_use
    row.updated_at = datetime.now(timezone.utc)
    row.updated_by_user_id = actor_id
    await record_audit(
        session, "ai.provider_key_saved", actor_user_id=actor_id, institution_id=institution_id,
        target=f"ai_provider:{provider}",
        detail={"provider": provider, "replaced": bool(previous and new_key), "previous": previous,
                "new": {**models, "in_use": in_use}},
    )
    await session.flush()
    return _out(provider, row)


async def delete_key(session: AsyncSession, *, actor_id: int, institution_id: int | None, provider: str) -> None:
    """Allowed even when own keys are turned off, so a college can always
    take its key back."""
    _provider(provider)
    await _lock_owner(session, institution_id)
    row = await _row(session, institution_id, provider)
    if row is None:
        raise AuthError("No key is saved for this provider", 404)
    await record_audit(
        session, "ai.provider_key_removed", actor_user_id=actor_id, institution_id=institution_id,
        target=f"ai_provider:{provider}", detail={"provider": provider, "was_in_use": row.in_use},
    )
    await session.delete(row)
    await session.flush()


async def set_allowed(session: AsyncSession, *, actor_id: int, institution_id: int, allowed: bool) -> dict:
    await _lock_owner(session, institution_id)
    inst = await session.get(Institution, institution_id)
    if inst.ai_own_key_allowed != allowed:
        inst.ai_own_key_allowed = allowed
        await record_audit(
            session, "ai.own_key_allowed_changed", actor_user_id=actor_id, institution_id=institution_id,
            target=f"institution:{institution_id}", detail={"previous": not allowed, "new": allowed},
        )
        await session.flush()
    return {"institution_id": institution_id, "allowed": allowed}


# --- Calls to the provider ---------------------------------------------------


async def _for_call(
    session: AsyncSession, institution_id: int | None, provider: str, api_key: str | None, model: str | None
) -> tuple[BatchedProvider, AiProviderKey | None]:
    _provider(provider)
    await _check_allowed(session, institution_id)
    row = await _row(session, institution_id, provider)
    if api_key and api_key.strip():
        key = _clean_key(api_key)
    elif row is not None:
        try:
            key = _open(row)
        except ProviderNotConfigured as exc:
            raise AuthError(str(exc), 503) from exc
    else:
        raise AuthError(NO_KEY, 422)
    # Listing models needs no model; the adapters want one, so pass a stand-in.
    return build_provider(provider, key, model or (row.model if row else "") or default_model(provider) or "none"), row


async def list_models(
    session: AsyncSession, *, institution_id: int | None, provider: str, api_key: str | None
) -> list[str]:
    built, _ = await _for_call(session, institution_id, provider, api_key, None)
    await session.commit()  # no database connection is held during the call
    try:
        return sorted(set(await built.list_models()))[:MAX_MODELS]
    except ProviderError as exc:
        raise AuthError(str(exc), 422) from exc


async def test_key(session: AsyncSession, *, actor_id: int, institution_id: int | None, provider: str) -> dict:
    """Send one tiny request with the saved key to each model it is used with."""
    built, row = await _for_call(session, institution_id, provider, None, None)
    row_id, sealed, model, chat_model = row.id, row.encrypted_key, row.model, row.chat_model
    scan_model = row.scan_model
    chat = await chat_switch.available(session, institution_id)
    await session.commit()
    message = None
    try:
        await built.check()
        if chat_model and chat_model != model and chat:
            built.model = chat_model
            await built.check()
        if scan_model:
            built.model = scan_model
            await built.check(scans.test_picture())
    except ProviderError as exc:
        message = str(exc)
    now = datetime.now(timezone.utc)
    # Only if the key and models are still the ones that were tested.
    await session.execute(
        update(AiProviderKey)
        .where(AiProviderKey.id == row_id, AiProviderKey.encrypted_key == sealed, AiProviderKey.model == model,
               AiProviderKey.chat_model.is_not_distinct_from(chat_model),
               AiProviderKey.scan_model.is_not_distinct_from(scan_model))
        .values(tested_at=now, test_ok=message is None)
    )
    await record_audit(
        session, "ai.provider_key_tested", actor_user_id=actor_id, institution_id=institution_id,
        target=f"ai_provider:{provider}", detail={"provider": provider, "model": model, "ok": message is None},
    )
    await session.flush()
    return {"ok": message is None, "message": message, "tested_at": now}
