"""Persistent Cirvanna commerce API.

Catalog is canonical in catalog-service. This service owns account-scoped saves,
persistent carts, merchant offers/variants, inventory reservations, orders, and
Stripe-hosted checkout. Only a verified provider webhook can mark an order paid.
"""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, wait
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Iterator, Literal
from threading import BoundedSemaphore

import httpx
import jwt as pyjwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWTError
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from urllib.parse import urlsplit
from babel.numbers import get_currency_precision

from app.observability import install_observability
from app.market_provider_adapters import (
    adapter_configured,
    adapter_ready,
    provider_verification_required,
    verify_fulfillment_market,
    verify_fulfillment_quote,
    fulfillment_distance_has_centikilometre_precision,
    verify_fx_quote,
    verify_merchant_approval,
    verify_payment_capability,
    verify_tax_market_capability,
    verify_tax_quote,
)

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint,
    and_, create_engine, func, inspect, or_, select, text, update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


SERVICE = "cirvanna-commerce-service"
EXPECTED_SCHEMA_REVISION = "20261217_0018"
READINESS_PROBE_CAPACITY = 6
_READINESS_PROBE_EXECUTOR = ThreadPoolExecutor(max_workers=READINESS_PROBE_CAPACITY, thread_name_prefix="commerce-readiness")
_READINESS_PROBE_SLOTS = BoundedSemaphore(READINESS_PROBE_CAPACITY)
MAX_QTY = 50
RESERVATION_MINUTES = 60
SKU_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,79}$")
CODE3_RE = re.compile(r"^[A-Z]{3}$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def now() -> datetime:
    return datetime.now(timezone.utc)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def offer_max_age_seconds() -> int:
    try:
        configured = int(os.getenv("COMMERCE_OFFER_MAX_AGE_SECONDS", "3600"))
    except ValueError:
        configured = 3600
    return max(60, min(configured, 604800))


def offer_is_fresh(observed_at: datetime | None) -> bool:
    if observed_at is None:
        return False
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    current = now()
    return current - timedelta(seconds=offer_max_age_seconds()) <= observed_at <= current + timedelta(minutes=5)


def make_engine(url: str):
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


engine = make_engine(os.getenv("COMMERCE_DATABASE_URL", "sqlite:///./commerce.db"))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Merchant(Base):
    __tablename__ = "commerce_merchants"
    __table_args__ = (UniqueConstraint("owner_user_id", name="uq_commerce_merchant_owner"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(180), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)  # legacy legal-country alias
    brand_home_country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    legal_country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    contact_email: Mapped[str] = mapped_column(String(254), nullable=False)
    brand_home_country_code: Mapped[str | None] = mapped_column(String(2))
    legal_country_code: Mapped[str | None] = mapped_column(String(2))
    verification_reference: Mapped[str | None] = mapped_column(String(180))
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    commission_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    decision_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class BusinessOrganization(Base):
    __tablename__ = "commerce_business_organizations"
    __table_args__ = (
        CheckConstraint("organization_type IN ('brand','distributor','merchant')", name="ck_business_org_type"),
        CheckConstraint("verification_status IN ('pending','verified','rejected','suspended')", name="ck_business_org_verification"),
        CheckConstraint("lifecycle_state IN ('pending','active','suspended','closed')", name="ck_business_org_lifecycle"),
        CheckConstraint("length(jurisdiction_code) = 2 AND jurisdiction_code = upper(jurisdiction_code)", name="ck_business_org_jurisdiction"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    organization_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    legal_name: Mapped[str] = mapped_column(String(180), nullable=False)
    jurisdiction_code: Mapped[str] = mapped_column(String(2), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    lifecycle_state: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class BusinessMembership(Base):
    __tablename__ = "commerce_business_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "subject_user_id", name="uq_business_membership_subject"),
        CheckConstraint("role IN ('owner','admin','operator','finance','viewer')", name="ck_business_membership_role"),
        CheckConstraint("status IN ('invited','active','revoked')", name="ck_business_membership_status"),
        CheckConstraint("(status <> 'active' OR granted_at IS NOT NULL) AND (status <> 'revoked' OR revoked_at IS NOT NULL) AND (status = 'revoked' OR revoked_at IS NULL)", name="ck_business_membership_timestamps"),
        Index("ix_business_membership_subject_status", "subject_user_id", "status"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="invited", index=True)
    invited_by_user_id: Mapped[str | None] = mapped_column(String(128))
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class BrandAccount(Base):
    __tablename__ = "commerce_brand_accounts"
    __table_args__ = (
        CheckConstraint("length(home_country_code) = 2 AND home_country_code = upper(home_country_code)", name="ck_brand_account_home_country"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), primary_key=True)
    brand_name: Mapped[str] = mapped_column(String(120), nullable=False)
    home_country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    ownership_evidence_digest: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class DistributorAccount(Base):
    __tablename__ = "commerce_distributor_accounts"
    organization_id: Mapped[str] = mapped_column(ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), primary_key=True)
    operating_name: Mapped[str] = mapped_column(String(120), nullable=False)
    service_profile: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class BrandDistributionAuthorization(Base):
    __tablename__ = "commerce_brand_distribution_authorizations"
    __table_args__ = (
        UniqueConstraint("brand_organization_id", "distributor_organization_id", "territory_country_code", "channel", name="uq_brand_distributor_scope"),
        CheckConstraint("status IN ('pending','active','suspended','expired','revoked')", name="ck_brand_distribution_status"),
        CheckConstraint("expires_at > effective_at", name="ck_brand_distribution_window"),
        CheckConstraint("length(territory_country_code) = 2 AND territory_country_code = upper(territory_country_code)", name="ck_brand_distribution_territory"),
        CheckConstraint("length(contract_reference_digest) = 64", name="ck_brand_distribution_contract_digest"),
        CheckConstraint("status <> 'active' OR approved_by_user_id IS NOT NULL", name="ck_brand_distribution_approval"),
        Index("ix_brand_dist_auth_brand", "brand_organization_id"),
        Index("ix_brand_dist_auth_dist", "distributor_organization_id"),
        Index("ix_brand_dist_auth_status", "status"),
        Index("ix_brand_distribution_active_scope", "brand_organization_id", "territory_country_code", "status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    brand_organization_id: Mapped[str] = mapped_column(ForeignKey("commerce_brand_accounts.organization_id", ondelete="RESTRICT"), nullable=False)
    distributor_organization_id: Mapped[str] = mapped_column(ForeignKey("commerce_distributor_accounts.organization_id", ondelete="RESTRICT"), nullable=False)
    territory_country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    channel: Mapped[str] = mapped_column(String(40), nullable=False)
    product_scope: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    sku_scope: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    contract_reference_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    approved_by_user_id: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class BusinessAuditEvent(Base):
    __tablename__ = "commerce_business_audit_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('organization_created','membership_invited','membership_granted','membership_revoked','verification_decided','distribution_authorized','distribution_revoked','legacy_merchant_backfill')", name="ck_business_audit_event_type"),
        Index("ix_business_audit_org_created", "organization_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), nullable=False, index=True)
    actor_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_reference: Mapped[str | None] = mapped_column(String(128))
    evidence_digest: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class Listing(Base):
    __tablename__ = "commerce_listings"
    __table_args__ = (
        UniqueConstraint("merchant_id", "catalog_product_id", name="uq_commerce_listing_merchant_product"),
        Index("ix_commerce_listing_state_category", "state", "category"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("commerce_merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    catalog_product_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    image_urls: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class Variant(Base):
    __tablename__ = "commerce_variants"
    __table_args__ = (
        UniqueConstraint("listing_id", "sku", name="uq_commerce_variant_sku"),
        Index("ix_commerce_variant_listing_state", "listing_id", "state"),
        Index("ix_commerce_variant_canonical_observed", "canonical_variant_id", "observed_at"),
        CheckConstraint("price_minor >= 0", name="ck_commerce_variant_price_nonnegative"),
        CheckConstraint("on_hand >= 0", name="ck_commerce_variant_on_hand_nonnegative"),
        CheckConstraint("reserved_qty >= 0 AND reserved_qty <= on_hand", name="ck_commerce_variant_reservation_bounds"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("commerce_listings.id", ondelete="CASCADE"), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    price_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    source_price_minor: Mapped[int | None] = mapped_column(Integer)
    source_currency: Mapped[str | None] = mapped_column(String(3))
    on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    canonical_variant_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    source_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)


class InventoryMovement(Base):
    __tablename__ = "commerce_inventory_movements"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("commerce_variants.id"), nullable=False, index=True)
    actor_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class MerchantOperatingMarket(Base):
    __tablename__ = "commerce_merchant_operating_markets"
    __table_args__ = (
        UniqueConstraint("merchant_id", "market_country_code", name="uq_commerce_merchant_market"),
        CheckConstraint("state IN ('pending','active','blocked')", name="ck_commerce_market_state"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("commerce_merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    market_country_code: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    display_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    locale: Mapped[str | None] = mapped_column(String(35), nullable=True)
    activated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tax_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tax_provider_reference: Mapped[str | None] = mapped_column(String(180), nullable=True)
    tax_capability_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tax_capability_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fulfillment_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fulfillment_provider_reference: Mapped[str | None] = mapped_column(String(180), nullable=True)
    fulfillment_capability_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fulfillment_capability_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class OfferFXQuote(Base):
    __tablename__ = "commerce_offer_fx_quotes"
    __table_args__ = (
        UniqueConstraint("variant_id", "provider", "provider_quote_id", name="uq_commerce_fx_provider_quote"),
        Index("ix_commerce_fx_pair_expiry", "variant_id", "base_currency", "quote_currency", "expires_at"),
        CheckConstraint("rate > 0", name="ck_commerce_fx_rate_positive"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("commerce_variants.id", ondelete="CASCADE"), nullable=False, index=True)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(24, 12), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_quote_id: Mapped[str] = mapped_column(String(180), nullable=False)
    rounding_rule: Mapped[str] = mapped_column(String(40), nullable=False, default="HALF_UP")
    spread_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class OfferFulfillmentQuote(Base):
    __tablename__ = "commerce_offer_fulfillment_quotes"
    __table_args__ = (
        UniqueConstraint("variant_id", "provider", "provider_quote_id", name="uq_commerce_fulfillment_provider_quote"),
        Index("ix_commerce_fulfillment_lookup", "variant_id", "destination_country_code", "destination_key", "fulfillment_mode", "expires_at"),
        CheckConstraint("status IN ('estimate','confirmed','unavailable')", name="ck_commerce_fulfillment_status"),
        CheckConstraint("charge_basis IN ('per_unit','per_quote')", name="ck_commerce_fulfillment_charge_basis"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("commerce_variants.id", ondelete="CASCADE"), nullable=False, index=True)
    destination_country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    destination_key: Mapped[str] = mapped_column(String(180), nullable=False)
    fulfillment_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    charge_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="per_unit")
    amount_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    # Null means this quote predates the exact-precision ingestion gate; it must
    # never participate in radius filtering because the original value is lost.
    distance_precision_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_quote_id: Mapped[str] = mapped_column(String(180), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OfferTaxQuote(Base):
    __tablename__ = "commerce_offer_tax_quotes"
    __table_args__ = (
        UniqueConstraint("variant_id", "provider", "provider_quote_id", name="uq_commerce_tax_provider_quote"),
        Index("ix_commerce_tax_lookup", "variant_id", "destination_country_code", "destination_key", "jurisdiction", "expires_at"),
        CheckConstraint("basis IN ('inclusive','exclusive')", name="ck_commerce_tax_basis"),
        CheckConstraint("status IN ('estimate','confirmed','unavailable')", name="ck_commerce_tax_status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("commerce_variants.id", ondelete="CASCADE"), nullable=False, index=True)
    destination_country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    # Null legacy quotes are deliberately ineligible for exact-zone comparison/checkout.
    destination_key: Mapped[str | None] = mapped_column(String(180), nullable=True)
    jurisdiction: Mapped[str] = mapped_column(String(100), nullable=False)
    tax_category: Mapped[str] = mapped_column(String(80), nullable=False)
    basis: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    authoritative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_quote_id: Mapped[str] = mapped_column(String(180), nullable=False)
    rule_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MarketPaymentCapability(Base):
    __tablename__ = "commerce_market_payment_capabilities"
    __table_args__ = (
        UniqueConstraint("merchant_id", "market_country_code", "provider", name="uq_commerce_market_payment_provider"),
        CheckConstraint("state IN ('pending','active','blocked')", name="ck_commerce_market_payment_state"),
        Index("ix_commerce_payment_capability_market", "merchant_id", "market_country_code", "state"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("commerce_merchants.id", ondelete="CASCADE"), nullable=False, index=True)
    market_country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    transaction_currencies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    settlement_currencies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    payment_methods: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    provider_reference: Mapped[str | None] = mapped_column(String(180), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SavedProduct(Base):
    __tablename__ = "commerce_saved_products"
    __table_args__ = (UniqueConstraint("user_id", "catalog_product_id", name="uq_commerce_saved_product"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    catalog_product_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class Cart(Base):
    __tablename__ = "commerce_carts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class CartItem(Base):
    __tablename__ = "commerce_cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "variant_id", name="uq_commerce_cart_item"), CheckConstraint("quantity > 0", name="ck_commerce_cart_quantity_positive"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    cart_id: Mapped[str] = mapped_column(ForeignKey("commerce_carts.id", ondelete="CASCADE"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("commerce_variants.id"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)


class CommerceOrder(Base):
    __tablename__ = "commerce_orders"
    __table_args__ = (
        UniqueConstraint("buyer_user_id", "idempotency_key", name="uq_commerce_order_idempotency"),
        Index("ix_commerce_order_buyer_created", "buyer_user_id", "created_at"),
        Index("uq_commerce_order_payment_intent", "payment_intent_id", unique=True),
        CheckConstraint("subtotal_minor >= 0", name="ck_commerce_order_subtotal_nonnegative"),
        CheckConstraint("amount_refunded_minor >= 0 AND amount_refunded_minor <= COALESCE(total_minor, subtotal_minor)", name="ck_commerce_order_refunded_nonnegative"),
        CheckConstraint("refund_state IN ('none', 'partial_refund', 'refunded')", name="ck_commerce_order_refund_state"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_number: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    buyer_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_payment", index=True)
    payment_state: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    fulfillment_state: Mapped[str] = mapped_column(String(32), nullable=False, default="ready")
    refund_state: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    amount_refunded_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payment_intent_id: Mapped[str | None] = mapped_column(String(180))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    fulfillment_total_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tax_total_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    destination_country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    destination_key: Mapped[str | None] = mapped_column(String(180), nullable=True)
    fulfillment_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    checkout_context_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tal_consent_receipt_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    market_quote_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    commission_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    payment_session_id: Mapped[str | None] = mapped_column(String(180), unique=True)
    checkout_url: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class OrderItem(Base):
    __tablename__ = "commerce_order_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("commerce_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("commerce_merchants.id"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    catalog_product_id: Mapped[str] = mapped_column(String(36), nullable=False)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    source_unit_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    fx_quote_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    commission_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    commission_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_commerce_order_item_quantity_positive"), CheckConstraint("unit_price_minor >= 0 AND line_total_minor >= 0", name="ck_commerce_order_item_price_nonnegative"))




class CALPurchaseAudit(Base):
    """Immutable record of a signed candidate/offer/action-bound CAL purchase decision."""
    __tablename__ = "commerce_cal_purchase_audits"
    __table_args__ = (
        Index("ix_commerce_cal_purchase_order", "order_id", "decision", "action"),
        Index("ix_commerce_cal_purchase_buyer_created", "buyer_user_id", "created_at"),
        Index("ix_commerce_cal_purchase_candidate_created", "candidate_id", "created_at"),
        CheckConstraint("decision IN ('SHOW','BLOCK','REVIEW')", name="ck_commerce_cal_purchase_decision"),
        CheckConstraint("action IN ('cart_view','cart_add','cart_update','checkout')", name="ck_commerce_cal_purchase_action"),
        CheckConstraint("quantity > 0", name="ck_commerce_cal_purchase_quantity"),
        CheckConstraint("unit_price_minor >= 0", name="ck_commerce_cal_purchase_price"),
    )
    audit_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str | None] = mapped_column(ForeignKey("commerce_orders.id", ondelete="SET NULL"), nullable=True)
    cart_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    cart_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    buyer_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    catalog_product_id: Mapped[str] = mapped_column(String(36), nullable=False)
    candidate_id: Mapped[str] = mapped_column(String(36), nullable=False)
    variant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    listing_id: Mapped[str] = mapped_column(String(36), nullable=False)
    merchant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    offer_snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    market_country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    destination_key_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fulfillment_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    display_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    catalog_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(100), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(180), nullable=True)
    receipt: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)



class OrderCharge(Base):
    __tablename__ = "commerce_order_charges"
    __table_args__ = (
        CheckConstraint("amount_minor >= 0", name="ck_commerce_order_charge_amount_nonnegative"),
        CheckConstraint("charge_type IN ('fulfilment','tax')", name="ck_commerce_order_charge_type"),
        CheckConstraint("charge_basis IN ('per_unit','per_quote')", name="ck_commerce_order_charge_basis"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("commerce_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("commerce_merchants.id"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    charge_type: Mapped[str] = mapped_column(String(16), nullable=False)
    charge_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="per_unit")
    description: Mapped[str] = mapped_column(String(180), nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    source_amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    source_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    fx_quote_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_quote_id: Mapped[str] = mapped_column(String(180), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StockReservation(Base):
    __tablename__ = "commerce_stock_reservations"
    __table_args__ = (UniqueConstraint("order_id", "variant_id", name="uq_commerce_reservation"), CheckConstraint("quantity > 0", name="ck_commerce_reservation_quantity_positive"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("commerce_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("commerce_variants.id"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="reserved", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class CommerceOutboxEvent(Base):
    """Durable domain event; consumers must deduplicate by event_id."""
    __tablename__ = "commerce_outbox_events"
    __table_args__ = (
        UniqueConstraint("aggregate_type", "aggregate_id", "event_type", name="uq_commerce_outbox_aggregate_event"),
        Index("ix_commerce_outbox_pending", "delivered_at", "dead_letter_at", "next_attempt_at"),
        Index("ix_commerce_outbox_event_type_created", "event_type", "created_at"),
    )
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    aggregate_type: Mapped[str] = mapped_column(String(48), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(96), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(128))
    dead_letter_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(500))


class CommerceManualReviewAcknowledgement(Base):
    """Append-only human acknowledgment, separate from webhook delivery state."""
    __tablename__ = "commerce_manual_review_acknowledgements"
    __table_args__ = (
        CheckConstraint(
            "action IN ('acknowledged','escalated')",
            name="ck_commerce_manual_review_ack_action",
        ),
        Index("ix_commerce_manual_review_ack_created", "acknowledged_at"),
    )
    event_id: Mapped[str] = mapped_column(
        ForeignKey("commerce_outbox_events.event_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    operator_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    operator_note: Mapped[str | None] = mapped_column(String(500))
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class OutboxClaimIn(BaseModel):
    worker_id: str = Field(min_length=3, max_length=128)
    limit: int = Field(default=20, ge=1, le=100)


class OutboxLeaseIn(BaseModel):
    worker_id: str = Field(min_length=3, max_length=128)


class OutboxFailureIn(BaseModel):
    worker_id: str = Field(min_length=3, max_length=128)
    error_code: str = Field(min_length=1, max_length=120)


class ManualReviewAckIn(BaseModel):
    action: Literal["acknowledged", "escalated"]
    operator_note: str | None = Field(default=None, max_length=500)

    @field_validator("operator_note")
    @classmethod
    def normalize_operator_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


def require_sync_token(token: Annotated[str | None, Header(alias="X-Commerce-Sync-Token")] = None) -> None:
    expected = os.getenv("COMMERCE_SYNC_TOKEN", "")
    if len(expected.encode()) < 32:
        raise HTTPException(503, detail={"code": "COMMERCE_SYNC_TOKEN_NOT_CONFIGURED"})
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, detail={"code": "COMMERCE_SYNC_AUTH_FAILED"})


def require_marketplace_read_token(
    token: Annotated[str | None, Header(alias="X-Commerce-Marketplace-Read-Token")] = None,
) -> None:
    """Allow only the Decision Gateway to retrieve raw marketplace offer candidates."""
    expected = os.getenv("COMMERCE_MARKETPLACE_READ_TOKEN", "")
    if len(expected.encode("utf-8")) < 32:
        raise HTTPException(503, detail={"code": "COMMERCE_MARKETPLACE_READ_AUTH_NOT_CONFIGURED"})
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, detail={"code": "COMMERCE_MARKETPLACE_READ_AUTH_FAILED"})


class PaymentWebhookEvent(Base):
    __tablename__ = "commerce_payment_webhook_events"
    event_id: Mapped[str] = mapped_column(String(180), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)


class StripeRefundAttempt(Base):
    """Durable, single-attempt record for a compensation refund against Stripe."""
    __tablename__ = "commerce_stripe_refund_attempts"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_commerce_stripe_refund_order"),
        UniqueConstraint("idempotency_key", name="uq_commerce_stripe_refund_idempotency"),
        UniqueConstraint("provider_refund_id", name="uq_commerce_stripe_refund_provider_id"),
        Index("ix_commerce_stripe_refund_state_lease", "state", "lease_until"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("commerce_orders.id", ondelete="CASCADE"), nullable=False)
    payment_intent_id: Mapped[str] = mapped_column(String(180), nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(180), nullable=False)
    provider_refund_id: Mapped[str | None] = mapped_column(String(180))
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="prepared")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now, onupdate=now)


class Actor(BaseModel):
    user_id: str
    role: Literal["customer", "merchant", "admin"]
    email: str | None = None


bearer = HTTPBearer(auto_error=False)


def _commerce_auth_mode() -> str:
    return os.getenv("COMMERCE_AUTH_MODE", "hs256").strip().lower()


def _production_environment() -> bool:
    return os.getenv("COMMERCE_ENVIRONMENT", "development").strip().lower() == "production"


def _oidc_jwks_url() -> str:
    raw = os.getenv("COMMERCE_JWT_JWKS_URL", "").strip()
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    local = host in {"localhost", "127.0.0.1", "::1"}
    if (not raw or not host or parts.username is not None or parts.password is not None
            or parts.query or parts.fragment
            or (parts.scheme != "https" and not (parts.scheme == "http" and local))):
        raise ValueError("A trusted HTTPS JWKS URL is required.")
    return raw


def _authentication_configured() -> bool:
    mode = _commerce_auth_mode()
    production = _production_environment()
    if mode == "hs256":
        return not production and len(os.getenv("COMMERCE_JWT_SECRET", "").encode()) >= 32
    if mode != "oidc_jwks":
        return False
    issuer = os.getenv("COMMERCE_JWT_ISSUER", "").strip()
    audience = os.getenv("COMMERCE_JWT_AUDIENCE", "").strip()
    try:
        _oidc_jwks_url()
    except ValueError:
        return False
    return bool(issuer and audience)


@lru_cache(maxsize=4)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True, cache_jwk_set=True, lifespan=300, timeout=4)


def _actor_from_claims(claims: dict[str, Any], role_claim: str = "role") -> Actor:
    sub, role = claims.get("sub"), claims.get(role_claim)
    if not isinstance(sub, str) or not sub.strip() or role not in {"customer", "merchant", "admin"}:
        raise ValueError("Required subject or trusted application role claim is invalid.")
    email = claims.get("email")
    if email is not None and (not isinstance(email, str) or len(email) > 254 or not EMAIL_RE.fullmatch(email)):
        raise ValueError("Email claim is invalid.")
    return Actor(user_id=sub, role=role, email=email)


def _decode_oidc_actor(token: str) -> Actor:
    if not _authentication_configured():
        raise HTTPException(503, detail={"code": "AUTH_NOT_CONFIGURED"})
    jwks_url = _oidc_jwks_url()
    issuer = os.getenv("COMMERCE_JWT_ISSUER", "").strip()
    audience = os.getenv("COMMERCE_JWT_AUDIENCE", "").strip()
    role_claim = os.getenv("COMMERCE_JWT_ROLE_CLAIM", "app_role").strip() or "app_role"
    try:
        signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
        claims = pyjwt.decode(
            token, signing_key.key, algorithms=["ES256", "RS256"], issuer=issuer, audience=audience,
            options={"require": ["exp", "iss", "aud", "sub"]}, leeway=30,
        )
        return _actor_from_claims(claims, role_claim=role_claim)
    except PyJWKClientConnectionError as exc:
        raise HTTPException(503, detail={"code": "IDENTITY_KEYS_UNAVAILABLE"}) from exc
    except (PyJWTError, TypeError, ValueError) as exc:
        raise HTTPException(401, detail="Invalid bearer token.", headers={"WWW-Authenticate": "Bearer"}) from exc


def decode_actor(token: str) -> Actor:
    mode = _commerce_auth_mode()
    if mode == "oidc_jwks":
        return _decode_oidc_actor(token)
    # Shared-secret HS256 is compatibility mode for local development and tests only.
    if mode != "hs256" or _production_environment():
        raise HTTPException(503, detail={"code": "AUTH_NOT_CONFIGURED"})
    secret = os.getenv("COMMERCE_JWT_SECRET", "")
    if len(secret.encode()) < 32:
        raise HTTPException(503, detail={"code": "AUTH_NOT_CONFIGURED"})
    try:
        p1, p2, p3 = token.split(".")
        header = json.loads(base64.urlsafe_b64decode(p1 + "=" * (-len(p1) % 4)))
        claims = json.loads(base64.urlsafe_b64decode(p2 + "=" * (-len(p2) % 4)))
        supplied = base64.urlsafe_b64decode(p3 + "=" * (-len(p3) % 4))
        if header.get("alg") != "HS256" or header.get("typ") not in (None, "JWT"):
            raise ValueError("unsupported algorithm")
        expected = hmac.new(secret.encode(), f"{p1}.{p2}".encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, supplied):
            raise ValueError("signature")
        ts = int(time.time())
        if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] <= ts:
            raise ValueError("expired")
        if "nbf" in claims and (not isinstance(claims["nbf"], (int, float)) or claims["nbf"] > ts):
            raise ValueError("not active")
        if claims.get("iss") != os.getenv("COMMERCE_JWT_ISSUER", "cirvanna-auth"):
            raise ValueError("issuer")
        aud = claims.get("aud")
        expected_aud = os.getenv("COMMERCE_JWT_AUDIENCE", "cirvanna-commerce")
        if aud != expected_aud and not (isinstance(aud, list) and expected_aud in aud):
            raise ValueError("audience")
        return _actor_from_claims(claims)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(401, detail="Invalid bearer token.", headers={"WWW-Authenticate": "Bearer"}) from exc


def require_actor(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Actor:
    if credentials is None:
        raise HTTPException(401, detail="Bearer authentication is required.", headers={"WWW-Authenticate": "Bearer"})
    return decode_actor(credentials.credentials)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class CatalogClient:
    def product(self, pid: str) -> dict[str, Any]:
        base, token = os.getenv("CATALOG_API_URL", "").rstrip("/"), os.getenv("CATALOG_API_TOKEN", "")
        if not base or not token:
            raise HTTPException(503, detail={"code": "CATALOG_INTEGRATION_NOT_CONFIGURED"})
        parsed = urlsplit(base)
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise HTTPException(503, detail={"code": "INVALID_CATALOG_API_URL"})
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname.lower() in local_hosts):
            raise HTTPException(503, detail={"code": "CATALOG_API_MUST_USE_HTTPS"})
        try:
            response = httpx.get(f"{base}/products/{pid}", headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=4.0)
        except httpx.HTTPError as exc:
            raise HTTPException(503, detail={"code": "CATALOG_UNAVAILABLE"}) from exc
        if response.status_code == 404:
            raise HTTPException(404, detail={"code": "CATALOG_PRODUCT_NOT_FOUND"})
        if response.status_code == 401:
            raise HTTPException(503, detail={"code": "CATALOG_AUTH_FAILED"})
        if response.status_code != 200:
            raise HTTPException(503, detail={"code": "CATALOG_LOOKUP_FAILED", "upstream_status": response.status_code})
        try:
            data = response.json()
        except ValueError as exc:
            raise HTTPException(502, detail={"code": "INVALID_CATALOG_RESPONSE"}) from exc
        if data.get("product_id") != pid or data.get("status") != "active":
            raise HTTPException(409, detail={"code": "CATALOG_PRODUCT_NOT_ACTIVE"})
        return data



    def variant(self, variant_id: str, expected_product_id: str) -> dict[str, Any]:
        base, token = os.getenv("CATALOG_API_URL", "").rstrip("/"), os.getenv("CATALOG_API_TOKEN", "")
        if not base or not token:
            raise HTTPException(503, detail={"code": "CATALOG_INTEGRATION_NOT_CONFIGURED"})
        parsed = urlsplit(base)
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise HTTPException(503, detail={"code": "INVALID_CATALOG_API_URL"})
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname.lower() in local_hosts):
            raise HTTPException(503, detail={"code": "CATALOG_API_MUST_USE_HTTPS"})
        try:
            response = httpx.get(
                f"{base}/variants/{variant_id}",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                timeout=4.0,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(503, detail={"code": "CATALOG_UNAVAILABLE"}) from exc
        if response.status_code == 404:
            raise HTTPException(409, detail={"code": "CANONICAL_VARIANT_NOT_FOUND"})
        if response.status_code == 401:
            raise HTTPException(503, detail={"code": "CATALOG_AUTH_FAILED"})
        if response.status_code != 200:
            raise HTTPException(503, detail={"code": "CATALOG_VARIANT_LOOKUP_FAILED", "upstream_status": response.status_code})
        try:
            data = response.json()
        except ValueError as exc:
            raise HTTPException(502, detail={"code": "INVALID_CATALOG_VARIANT_RESPONSE"}) from exc
        if data.get("variant_id") != variant_id or data.get("product_id") != expected_product_id or data.get("status") != "active":
            raise HTTPException(409, detail={"code": "CANONICAL_VARIANT_MISMATCH_OR_INACTIVE"})
        return data


class StripeGateway:
    provider = "stripe"

    def __init__(self):
        self.secret = os.getenv("STRIPE_SECRET_KEY", "")
        self.webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
        self.success_url = os.getenv("COMMERCE_CHECKOUT_SUCCESS_URL", "")
        self.cancel_url = os.getenv("COMMERCE_CHECKOUT_CANCEL_URL", "")
        self.countries = [x.strip().upper() for x in os.getenv("COMMERCE_SHIPPING_COUNTRIES", "").split(",") if x.strip()]

    @property
    def ready(self) -> bool:
        return bool(self.secret.startswith(("sk_test_", "sk_live_")) and self.webhook_secret
            and self.success_url.startswith("https://") and self.cancel_url.startswith("https://")
            and self.countries and all(COUNTRY_RE.fullmatch(x) for x in self.countries))

    def create_session(self, order: CommerceOrder, items: list[OrderItem], charges: list[OrderCharge], email: str | None, *, card_only: bool = False) -> dict[str, str]:
        if not self.ready:
            raise RuntimeError("Stripe not configured")
        params: dict[str, str] = {
            "mode": "payment", "success_url": self.success_url, "cancel_url": self.cancel_url,
            "client_reference_id": order.id, "expires_at": str(int(order.expires_at.timestamp())),
            "metadata[order_id]": order.id, "metadata[order_number]": order.order_number,
        }
        if card_only:
            # Shopify's provider-side stock hold expires with this checkout. Do not
            # offer delayed-settlement methods that can succeed after that hold expires.
            params["payment_method_types[0]"] = "card"
        if order.destination_country_code:
            # Market-aware destination is a provider-quoted zone key. Do not let
            # Stripe collect a second, potentially different address after the quote.
            params["metadata[destination_country_code]"] = order.destination_country_code
            params["metadata[destination_key]"] = (order.destination_key or "")[:180]
            params["metadata[fulfillment_mode]"] = order.fulfillment_mode or ""
            params["metadata[display_currency]"] = order.currency
        else:
            for i, country in enumerate(self.countries):
                params[f"shipping_address_collection[allowed_countries][{i}]"] = country
        if email:
            params["customer_email"] = email
        for i, item in enumerate(items):
            params[f"line_items[{i}][price_data][currency]"] = order.currency.lower()
            params[f"line_items[{i}][price_data][unit_amount]"] = str(item.unit_price_minor)
            params[f"line_items[{i}][price_data][product_data][name]"] = item.product_name[:120]
            params[f"line_items[{i}][quantity]"] = str(item.quantity)
        offset = len(items)
        for index, charge in enumerate(charges):
            if charge.amount_minor <= 0:
                continue
            i = offset + index
            params[f"line_items[{i}][price_data][currency]"] = order.currency.lower()
            params[f"line_items[{i}][price_data][unit_amount]"] = str(charge.amount_minor)
            params[f"line_items[{i}][price_data][product_data][name]"] = charge.description[:120]
            params[f"line_items[{i}][quantity]"] = "1"
        try:
            res = httpx.post("https://api.stripe.com/v1/checkout/sessions", data=params,
                auth=(self.secret, ""), headers={"Idempotency-Key": f"cirvanna-order-{order.id}"}, timeout=12.0)
            res.raise_for_status()
            data = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Ambiguous timeout must not release stock: retry same idempotency key.
            raise RuntimeError("Stripe session request failed or was ambiguous") from exc
        if not data.get("id") or not data.get("url") or data.get("status") != "open":
            raise RuntimeError("Incomplete Stripe session response")
        return {"id": data["id"], "url": data["url"]}

    def create_compensation_refund(self, attempt: StripeRefundAttempt) -> dict[str, Any]:
        if not self.secret.startswith(("sk_test_", "sk_live_")) or not attempt.payment_intent_id:
            raise RuntimeError("Stripe refund provider not configured")
        params = {
            "payment_intent": attempt.payment_intent_id,
            "amount": str(attempt.amount_minor),
            "metadata[commerce_order_id]": attempt.order_id,
            "metadata[compensation_key]": attempt.idempotency_key,
        }
        try:
            response = httpx.post(
                "https://api.stripe.com/v1/refunds", data=params,
                auth=(self.secret, ""),
                headers={"Idempotency-Key": attempt.idempotency_key}, timeout=12.0,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RuntimeError("Stripe refund request failed or outcome is ambiguous") from exc
        try:
            response_amount = int(payload.get("amount", -1)) if isinstance(payload, dict) else -1
        except (TypeError, ValueError):
            response_amount = -1
        if (not isinstance(payload, dict) or not payload.get("id")
            or payload.get("payment_intent") != attempt.payment_intent_id
            or response_amount != attempt.amount_minor
            or str(payload.get("currency", "")).upper() != attempt.currency):
            raise RuntimeError("Stripe refund response does not match the durable refund attempt")
        return payload

    def retrieve_compensation_refund(self, attempt: StripeRefundAttempt) -> dict[str, Any] | None:
        if not self.secret.startswith(("sk_test_", "sk_live_")) or not attempt.payment_intent_id:
            raise RuntimeError("Stripe refund provider not configured")
        params: dict[str, Any] = {"payment_intent": attempt.payment_intent_id, "limit": 100}
        matches: list[dict[str, Any]] = []
        for _ in range(10):
            try:
                response = httpx.get(
                    "https://api.stripe.com/v1/refunds", params=params,
                    auth=(self.secret, ""), timeout=12.0,
                )
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise RuntimeError("Stripe refund reconciliation failed") from exc
            rows = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                raise RuntimeError("Stripe refund reconciliation response is invalid")
            matches.extend(row for row in rows if isinstance(row, dict)
                and (row.get("metadata") or {}).get("compensation_key") == attempt.idempotency_key)
            if len(matches) > 1:
                raise RuntimeError("Multiple Stripe refunds match one compensation key")
            if not payload.get("has_more"):
                return matches[0] if matches else None
            if not rows or not isinstance(rows[-1], dict) or not rows[-1].get("id"):
                raise RuntimeError("Stripe refund pagination cursor is missing")
            params["starting_after"] = rows[-1]["id"]
        raise RuntimeError("Stripe refund reconciliation exceeded the bounded page limit")

    def expire_session(self, session_id: str) -> bool:
        if not self.ready:
            return False
        try:
            res = httpx.post(f"https://api.stripe.com/v1/checkout/sessions/{session_id}/expire",
                auth=(self.secret, ""), headers={"Idempotency-Key": f"cirvanna-expire-{session_id}"}, timeout=8.0)
            res.raise_for_status()
            return res.json().get("status") == "expired"
        except (httpx.HTTPError, ValueError):
            return False


class MerchantApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=2, max_length=120)
    legal_name: str = Field(min_length=2, max_length=180)
    # country_code remains the legacy legal-country alias for older clients.
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    brand_home_country_code: str | None = Field(default=None, min_length=2, max_length=2)
    legal_country_code: str | None = Field(default=None, min_length=2, max_length=2)
    operating_markets: list[str] = Field(default_factory=list, max_length=30)
    contact_email: str = Field(min_length=5, max_length=254)

    @field_validator("display_name", "legal_name", "contact_email", mode="before")
    @classmethod
    def trim(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("country_code", "brand_home_country_code", "legal_country_code")
    @classmethod
    def country(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip().upper()
        if not COUNTRY_RE.fullmatch(v):
            raise ValueError("country code must be two letters")
        return v

    @field_validator("operating_markets")
    @classmethod
    def countries(cls, values: list[str]) -> list[str]:
        output = [value.strip().upper() for value in values]
        if any(not COUNTRY_RE.fullmatch(value) for value in output):
            raise ValueError("operating markets must use two-letter country codes")
        if len(output) != len(set(output)):
            raise ValueError("operating markets must not contain duplicates")
        return output

    @field_validator("contact_email")
    @classmethod
    def email(cls, v: str) -> str:
        if not EMAIL_RE.fullmatch(v):
            raise ValueError("valid contact email required")
        return v.lower()

    @model_validator(mode="after")
    def legal_country_required(self):
        if self.legal_country_code is None and self.country_code is None:
            raise ValueError("legal_country_code is required (or legacy country_code)")
        return self


class MerchantDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject", "suspend"]
    commission_bps: int = Field(default=300, ge=0, le=3000)
    note: str | None = Field(default=None, max_length=500)
    # Only an authenticated admin may attach the external verification reference.
    verification_reference: str | None = Field(default=None, min_length=3, max_length=180)


class ListingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    catalog_product_id: str = Field(min_length=36, max_length=36)

    @field_validator("catalog_product_id")
    @classmethod
    def uuid_str(cls, v: str) -> str:
        return str(uuid.UUID(v))


class VariantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(min_length=1, max_length=80)
    options: dict[str, str] = Field(min_length=1, max_length=20)
    price_minor: int = Field(ge=0, le=2_000_000_000)
    currency: str = Field(min_length=3, max_length=3)
    initial_stock: int = Field(ge=0, le=1_000_000)
    canonical_variant_id: str | None = Field(default=None, min_length=36, max_length=36)
    source_price_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    source_currency: str | None = Field(default=None, min_length=3, max_length=3)

    @model_validator(mode="after")
    def source_price_pair(self):
        if (self.source_price_minor is None) != (self.source_currency is None):
            raise ValueError("source_price_minor and source_currency must be supplied together")
        if self.source_currency is not None:
            self.source_currency = self.source_currency.strip().upper()
            if not CODE3_RE.fullmatch(self.source_currency):
                raise ValueError("source_currency must be three letters")
        return self

    @field_validator("canonical_variant_id")
    @classmethod
    def valid_canonical_variant_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return str(uuid.UUID(value))

    @field_validator("sku")
    @classmethod
    def valid_sku(cls, v: str) -> str:
        v = v.strip().upper()
        if not SKU_RE.fullmatch(v):
            raise ValueError("invalid SKU")
        return v

    @field_validator("currency")
    @classmethod
    def valid_currency(cls, v: str) -> str:
        v = v.strip().upper()
        if not CODE3_RE.fullmatch(v):
            raise ValueError("currency must be three letters")
        return v

    @field_validator("options")
    @classmethod
    def valid_options(cls, v: dict[str, str]) -> dict[str, str]:
        out = {}
        for k, value in v.items():
            key, value = k.strip().lower(), value.strip()
            if not key or len(key) > 40 or not value or len(value) > 80:
                raise ValueError("option names and values must be non-empty and bounded")
            if key in out:
                raise ValueError("duplicate normalized option name")
            out[key] = value
        return out


MARKET_MODES = {"shipping", "courier_delivery", "merchant_delivery", "collection", "local_transport"}


def _valid_country(value: str) -> str:
    value = value.strip().upper()
    if not COUNTRY_RE.fullmatch(value):
        raise ValueError("country code must be two letters")
    return value


def _valid_currency(value: str) -> str:
    value = value.strip().upper()
    if not CODE3_RE.fullmatch(value):
        raise ValueError("currency must be three letters")
    return value


class MarketDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    market_country_code: str = Field(min_length=2, max_length=2)
    display_currency: str | None = Field(default=None, min_length=3, max_length=3)
    locale: str | None = Field(default=None, min_length=2, max_length=35)

    _country = field_validator("market_country_code")(_valid_country)
    _currency = field_validator("display_currency")(_valid_currency)


class MarketActivation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["active", "blocked", "pending"]
    display_currency: str | None = Field(default=None, min_length=3, max_length=3)
    locale: str | None = Field(default=None, min_length=2, max_length=35)
    tax_provider: str | None = Field(default=None, min_length=2, max_length=100)
    tax_provider_reference: str | None = Field(default=None, min_length=3, max_length=180)
    tax_capability_observed_at: datetime | None = None
    tax_capability_expires_at: datetime | None = None
    fulfillment_provider: str | None = Field(default=None, min_length=2, max_length=100)
    fulfillment_provider_reference: str | None = Field(default=None, min_length=3, max_length=180)
    fulfillment_capability_observed_at: datetime | None = None
    fulfillment_capability_expires_at: datetime | None = None

    _currency = field_validator("display_currency")(_valid_currency)

    @model_validator(mode="after")
    def provider_evidence_required_for_activation(self):
        if self.state == "active":
            required = (
                self.tax_provider, self.tax_provider_reference,
                self.tax_capability_observed_at, self.tax_capability_expires_at,
                self.fulfillment_provider, self.fulfillment_provider_reference,
                self.fulfillment_capability_observed_at, self.fulfillment_capability_expires_at,
            )
            if any(value is None for value in required):
                raise ValueError("fresh tax and fulfilment provider evidence is required before market activation")
            for observed, expires in (
                (self.tax_capability_observed_at, self.tax_capability_expires_at),
                (self.fulfillment_capability_observed_at, self.fulfillment_capability_expires_at),
            ):
                if observed.tzinfo is None or expires.tzinfo is None or expires <= observed:
                    raise ValueError("market capability evidence must use valid timezone-aware quote windows")
        return self


class FXQuoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=2, max_length=100)
    provider_quote_id: str = Field(min_length=3, max_length=180)
    base_currency: str = Field(min_length=3, max_length=3)
    quote_currency: str = Field(min_length=3, max_length=3)
    rate: Decimal = Field(gt=0, le=Decimal("1000000"))
    rounding_rule: Literal["HALF_UP"] = "HALF_UP"
    spread_bps: int = Field(default=0, ge=0, le=5000)
    observed_at: datetime
    expires_at: datetime

    _base = field_validator("base_currency")(_valid_currency)
    _quote = field_validator("quote_currency")(_valid_currency)

    @model_validator(mode="after")
    def quote_window(self):
        if self.base_currency == self.quote_currency:
            raise ValueError("FX quote currencies must differ")
        if self.observed_at.tzinfo is None or self.expires_at.tzinfo is None:
            raise ValueError("FX timestamps must include timezone")
        if self.expires_at <= self.observed_at:
            raise ValueError("FX quote expiry must follow observation")
        return self


class FulfillmentQuoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=2, max_length=100)
    provider_quote_id: str = Field(min_length=3, max_length=180)
    destination_country_code: str = Field(min_length=2, max_length=2)
    destination_key: str = Field(min_length=3, max_length=180)
    fulfillment_mode: Literal["shipping", "courier_delivery", "merchant_delivery", "collection", "local_transport"]
    charge_basis: Literal["per_unit", "per_quote"]
    amount_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    currency: str = Field(min_length=3, max_length=3)
    status: Literal["estimate", "confirmed", "unavailable"]
    distance_km: Decimal | None = Field(default=None, ge=0, le=Decimal("100000"))
    observed_at: datetime
    expires_at: datetime

    _country = field_validator("destination_country_code")(_valid_country)
    _currency = field_validator("currency")(_valid_currency)

    @model_validator(mode="after")
    def validate_fulfillment_quote(self):
        if self.status == "unavailable" and self.amount_minor is not None:
            raise ValueError("unavailable fulfilment quotes cannot include an amount")
        if self.status != "unavailable" and self.amount_minor is None:
            raise ValueError("estimated or confirmed fulfilment quotes require an amount")
        if self.observed_at.tzinfo is None or self.expires_at.tzinfo is None or self.expires_at <= self.observed_at:
            raise ValueError("fulfilment quote timestamps must be valid and ordered")
        if self.distance_km is not None and not fulfillment_distance_has_centikilometre_precision(self.distance_km):
            raise ValueError("fulfilment distance must not exceed the stored precision of 0.01 km")
        return self


class TaxQuoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=2, max_length=100)
    provider_quote_id: str = Field(min_length=3, max_length=180)
    destination_country_code: str = Field(min_length=2, max_length=2)
    destination_key: str = Field(min_length=3, max_length=180)
    jurisdiction: str = Field(min_length=2, max_length=100)
    tax_category: str = Field(min_length=2, max_length=80)
    basis: Literal["inclusive", "exclusive"]
    amount_minor: int | None = Field(default=None, ge=0, le=2_000_000_000)
    currency: str = Field(min_length=3, max_length=3)
    status: Literal["estimate", "confirmed", "unavailable"]
    authoritative: bool = False
    rule_version: str | None = Field(default=None, max_length=80)
    observed_at: datetime
    expires_at: datetime

    _country = field_validator("destination_country_code")(_valid_country)
    _currency = field_validator("currency")(_valid_currency)

    @field_validator("destination_key")
    @classmethod
    def normalize_destination_key(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("destination_key must not be empty")
        return value

    @model_validator(mode="after")
    def validate_tax_quote(self):
        if self.status == "unavailable" and self.amount_minor is not None:
            raise ValueError("unavailable tax quotes cannot include an amount")
        if self.status != "unavailable" and self.amount_minor is None:
            raise ValueError("tax amount required unless unavailable")
        if self.authoritative and (self.status != "confirmed" or not self.provider):
            raise ValueError("authoritative tax requires a confirmed provider quote")
        if self.observed_at.tzinfo is None or self.expires_at.tzinfo is None or self.expires_at <= self.observed_at:
            raise ValueError("tax quote timestamps must be valid and ordered")
        return self


class PaymentCapabilityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    market_country_code: str = Field(min_length=2, max_length=2)
    provider: str = Field(min_length=2, max_length=100)
    state: Literal["pending", "active", "blocked"]
    transaction_currencies: list[str] = Field(min_length=1, max_length=20)
    settlement_currencies: list[str] = Field(min_length=1, max_length=20)
    payment_methods: list[str] = Field(min_length=1, max_length=30)
    provider_reference: str | None = Field(default=None, max_length=180)
    observed_at: datetime
    expires_at: datetime

    _country = field_validator("market_country_code")(_valid_country)

    @field_validator("transaction_currencies", "settlement_currencies")
    @classmethod
    def currency_list(cls, values: list[str]) -> list[str]:
        output = [_valid_currency(value) for value in values]
        if len(output) != len(set(output)):
            raise ValueError("payment currencies must be unique")
        return output

    @model_validator(mode="after")
    def valid_window(self):
        if self.observed_at.tzinfo is None or self.expires_at.tzinfo is None or self.expires_at <= self.observed_at:
            raise ValueError("payment capability timestamps must be valid and ordered")
        return self


class OfferComparisonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variant_ids: list[str] = Field(min_length=2, max_length=2)
    destination_country_code: str = Field(min_length=2, max_length=2)
    destination_key: str = Field(min_length=3, max_length=180)
    fulfillment_mode: Literal["shipping", "courier_delivery", "merchant_delivery", "collection", "local_transport"]
    display_currency: str = Field(min_length=3, max_length=3)
    payment_method: str | None = Field(default=None, min_length=2, max_length=50)
    radius_km: Decimal = Field(default=Decimal("30"), ge=Decimal("1"), le=Decimal("500"))

    @field_validator("variant_ids")
    @classmethod
    def uuids(cls, values: list[str]) -> list[str]:
        output = [str(uuid.UUID(value)) for value in values]
        if len(set(output)) != 2:
            raise ValueError("two distinct variant IDs are required")
        return output

    _country = field_validator("destination_country_code")(_valid_country)
    _currency = field_validator("display_currency")(_valid_currency)



class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination_country_code: str | None = Field(default=None, min_length=2, max_length=2)
    destination_key: str | None = Field(default=None, min_length=3, max_length=180)
    fulfillment_mode: Literal["shipping", "courier_delivery", "merchant_delivery", "collection", "local_transport"] | None = None
    display_currency: str | None = Field(default=None, min_length=3, max_length=3)
    payment_method: Literal["card"] = "card"
    personalization_consent_id: str | None = Field(default=None, min_length=8, max_length=128)
    personalization_consent_version: str | None = Field(default=None, min_length=1, max_length=80)
    confirm: bool | None = None

    @field_validator("destination_country_code")
    @classmethod
    def valid_destination(cls, value: str | None) -> str | None:
        return _valid_country(value) if value is not None else None

    @field_validator("display_currency")
    @classmethod
    def valid_checkout_currency(cls, value: str | None) -> str | None:
        return _valid_currency(value) if value is not None else None

    @model_validator(mode="after")
    def complete_market_context(self):
        values = (self.destination_country_code, self.destination_key, self.fulfillment_mode, self.display_currency)
        if any(value is not None for value in values) and not all(value is not None for value in values):
            raise ValueError("destination, fulfilment mode and display currency must be supplied together")
        if self.destination_key is not None:
            self.destination_key = self.destination_key.strip()
        return self

    @property
    def market_aware(self) -> bool:
        return self.destination_country_code is not None


class CartItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variant_id: str = Field(min_length=36, max_length=36)
    quantity: int = Field(ge=1, le=MAX_QTY)

    @field_validator("variant_id")
    @classmethod
    def valid_variant_uuid(cls, v: str) -> str:
        return str(uuid.UUID(v))


class QuantityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=1, le=MAX_QTY)


class InventoryAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity_delta: int = Field(ge=-1_000_000, le=1_000_000)
    reason: str = Field(min_length=3, max_length=160)

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, v: str) -> str:
        return v.strip()


class Readiness(BaseModel):
    status: str
    service: str
    database_connected: bool
    schema_present: bool
    authentication_configured: bool
    authentication_mode: str
    catalog_configured: bool
    marketplace_read_auth_configured: bool
    payment_configured: bool
    cal_purchase_gateway_configured: bool
    cal_purchase_receipt_signer_configured: bool
    cal_gateway_ready: bool
    provider_verification_required: bool
    merchant_verification_provider_ready: bool
    fulfillment_provider_ready: bool
    fx_provider_ready: bool
    tax_provider_ready: bool
    payment_capability_provider_ready: bool
    migrations_required: bool
    migrations_applied: bool
    schema_revision: str | None
    ready: bool


def merchant_market_json(market: MerchantOperatingMarket, *, include_evidence: bool = False) -> dict[str, Any]:
    result = {
        "market_country_code": market.market_country_code,
        "state": market.state,
        "display_currency": market.display_currency,
        "locale": market.locale,
        "tax_provider": market.tax_provider,
        "tax_capability_ready": quote_is_current(market.tax_capability_observed_at, market.tax_capability_expires_at),
        "fulfillment_provider": market.fulfillment_provider,
        "fulfillment_capability_ready": quote_is_current(market.fulfillment_capability_observed_at, market.fulfillment_capability_expires_at),
        "activated_at": market.activated_at.isoformat() if market.activated_at else None,
    }
    if include_evidence:
        result.update({
            "tax_provider_reference": market.tax_provider_reference,
            "tax_capability_observed_at": market.tax_capability_observed_at.isoformat() if market.tax_capability_observed_at else None,
            "tax_capability_expires_at": market.tax_capability_expires_at.isoformat() if market.tax_capability_expires_at else None,
            "fulfillment_provider_reference": market.fulfillment_provider_reference,
            "fulfillment_capability_observed_at": market.fulfillment_capability_observed_at.isoformat() if market.fulfillment_capability_observed_at else None,
            "fulfillment_capability_expires_at": market.fulfillment_capability_expires_at.isoformat() if market.fulfillment_capability_expires_at else None,
        })
    return result


def merchant_json(m: Merchant) -> dict[str, Any]:
    return {"merchant_id": m.id, "owner_user_id": m.owner_user_id, "display_name": m.display_name,
        "legal_name": m.legal_name, "country_code": m.country_code,
        "brand_home_country_code": m.brand_home_country_code,
        "legal_country_code": m.legal_country_code or m.country_code,
        "contact_email": m.contact_email,
        "verification_reference": m.verification_reference, "status": m.state, "commission_bps": m.commission_bps,
        "decision_note": m.decision_note, "created_at": m.created_at.isoformat() if m.created_at else None}



def quote_is_current(observed_at: datetime | None, expires_at: datetime | None) -> bool:
    if observed_at is None or expires_at is None:
        return False
    observed = observed_at if observed_at.tzinfo else observed_at.replace(tzinfo=timezone.utc)
    expiry = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
    current = now()
    return (
        current - timedelta(seconds=offer_max_age_seconds()) <= observed <= current + timedelta(minutes=5)
        and expiry > current
    )


def _require_market_context_token(token: str | None) -> None:
    expected = os.getenv("COMMERCE_MARKET_CONTEXT_TOKEN", "").strip()
    if len(expected.encode("utf-8")) < 32 or not token or not hmac.compare_digest(expected, token):
        raise HTTPException(401, detail={"code": "MARKET_CONTEXT_AUTH_REQUIRED"})


def _currency_minor_units(currency: str) -> int:
    try:
        return int(get_currency_precision(currency.upper()))
    except Exception as exc:
        raise ValueError("unsupported ISO currency") from exc


def _fresh_fx_quote(db: Session, variant_id: str, base_currency: str, quote_currency: str) -> OfferFXQuote | None:
    if base_currency == quote_currency:
        return None
    quote = db.scalar(select(OfferFXQuote).where(
        OfferFXQuote.variant_id == variant_id,
        OfferFXQuote.base_currency == base_currency,
        OfferFXQuote.quote_currency == quote_currency,
    ).order_by(OfferFXQuote.observed_at.desc(), OfferFXQuote.id.desc()).limit(1))
    if quote is None or not quote_is_current(quote.observed_at, quote.expires_at):
        return None
    return quote


def _convert_minor_amount(
    db: Session, *, variant_id: str, amount_minor: int, source_currency: str, target_currency: str
) -> tuple[int | None, dict[str, Any] | None]:
    source_currency = source_currency.upper()
    target_currency = target_currency.upper()
    try:
        source_exponent = _currency_minor_units(source_currency)
        target_exponent = _currency_minor_units(target_currency)
    except ValueError:
        return None, None
    amount_major = Decimal(amount_minor) / (Decimal(10) ** source_exponent)
    fx = None
    rate = Decimal("1")
    if source_currency != target_currency:
        fx = _fresh_fx_quote(db, variant_id, source_currency, target_currency)
        if fx is None:
            return None, None
        rate = Decimal(fx.rate)
    converted_minor = (amount_major * rate * (Decimal(10) ** target_exponent)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    fx_meta = None if fx is None else {
        "quote_id": fx.id,
        "provider": fx.provider,
        "provider_quote_id": fx.provider_quote_id,
        "base_currency": fx.base_currency,
        "quote_currency": fx.quote_currency,
        "rate": str(fx.rate),
        "observed_at": fx.observed_at.isoformat(),
        "expires_at": fx.expires_at.isoformat(),
        "rounding_rule": fx.rounding_rule,
        "spread_bps": fx.spread_bps,
    }
    return int(converted_minor), fx_meta


def _market_payment_capability(
    db: Session, merchant_id: str, market_country_code: str, transaction_currency: str,
    payment_method: str | None = None,
) -> MarketPaymentCapability | None:
    current = now()
    rows = list(db.scalars(select(MarketPaymentCapability).where(
        MarketPaymentCapability.merchant_id == merchant_id,
        MarketPaymentCapability.market_country_code == market_country_code,
        MarketPaymentCapability.state == "active",
    ).order_by(MarketPaymentCapability.observed_at.desc())).all())
    for row in rows:
        if not quote_is_current(row.observed_at, row.expires_at):
            continue
        if transaction_currency not in row.transaction_currencies:
            continue
        if payment_method and payment_method not in row.payment_methods:
            continue
        return row
    return None


def _submit_readiness_probe(futures: dict[str, Any], name: str, probe, *args) -> bool:
    """Submit only while a global slot is available; timed-out work retains its slot."""
    if not _READINESS_PROBE_SLOTS.acquire(blocking=False):
        return False
    try:
        future = _READINESS_PROBE_EXECUTOR.submit(probe, *args)
    except Exception:
        _READINESS_PROBE_SLOTS.release()
        raise
    future.add_done_callback(lambda _future: _READINESS_PROBE_SLOTS.release())
    futures[name] = future
    return True


def _market_is_active(db: Session, merchant_id: str, market_country_code: str) -> MerchantOperatingMarket | None:
    market = db.scalar(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant_id,
        MerchantOperatingMarket.market_country_code == market_country_code,
        MerchantOperatingMarket.state == "active",
    ))
    if market is None:
        return None
    if not market.tax_provider or not market.tax_provider_reference:
        return None
    if not market.fulfillment_provider or not market.fulfillment_provider_reference:
        return None
    if not quote_is_current(market.tax_capability_observed_at, market.tax_capability_expires_at):
        return None
    if not quote_is_current(market.fulfillment_capability_observed_at, market.fulfillment_capability_expires_at):
        return None
    if not market.display_currency or _market_payment_capability(
        db, merchant_id, market_country_code, market.display_currency, None,
    ) is None:
        return None
    return market



def approved_merchant(db: Session, actor: Actor, *, for_update: bool = False) -> Merchant:
    # Ownership alone is not an authorization boundary: the signed token must
    # also carry the merchant role issued by the trusted identity provider.
    if actor.role != "merchant":
        raise HTTPException(403, detail={"code": "MERCHANT_ROLE_REQUIRED"})
    statement = select(Merchant).where(Merchant.owner_user_id == actor.user_id)
    if for_update:
        statement = statement.with_for_update()
    merchant = db.scalar(statement)
    if merchant is None or merchant.state != "approved":
        raise HTTPException(403, detail={"code": "MERCHANT_NOT_APPROVED"})
    return merchant


def lock_merchant_by_id(db: Session, merchant_id: str) -> Merchant | None:
    """Acquire the same parent-row lock used by merchant market declarations."""
    return db.scalar(
        select(Merchant).where(Merchant.id == merchant_id).with_for_update()
    )


def ensure_cart(db: Session, user_id: str) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is not None:
        return cart
    cart = Cart(id=str(uuid.uuid4()), user_id=user_id, version=1)
    db.add(cart)
    try:
        db.commit()
        db.refresh(cart)
    except IntegrityError:
        db.rollback()
        cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
        if cart is None:
            raise
    return cart


def variant_triplet(db: Session, variant_id: str, *, for_update: bool = False):
    stmt = (select(Variant, Listing, Merchant)
        .join(Listing, Variant.listing_id == Listing.id)
        .join(Merchant, Listing.merchant_id == Merchant.id)
        .where(Variant.id == variant_id)
        .execution_options(populate_existing=True))
    if for_update:
        stmt = stmt.with_for_update()
    return db.execute(stmt).first()


def _cal_gateway_settings() -> tuple[str, str, str]:
    base = os.getenv("DECISION_GATEWAY_URL", "").strip().rstrip("/")
    token = os.getenv("DECISION_GATEWAY_TOKEN", "").strip()
    signing_key = os.getenv("CAL_PURCHASE_RECEIPT_HMAC_SECRET", "").strip()
    parsed = urlsplit(base)
    host = (parsed.hostname or "").lower()
    local = host in {"localhost", "127.0.0.1", "::1"}
    if (
        not host or parsed.username or parsed.password or parsed.query or parsed.fragment
        or (parsed.scheme != "https" and not (parsed.scheme == "http" and local))
        or len(token.encode("utf-8")) < 32
        or len(signing_key.encode("utf-8")) < 32
    ):
        raise HTTPException(503, detail={"code": "CAL_PURCHASE_GATEWAY_NOT_CONFIGURED_OR_UNTRUSTED"})
    return base, token, signing_key


def _cal_gateway_probe(base: str, token: str) -> bool:
    try:
        with httpx.Client(
            timeout=httpx.Timeout(3.0, connect=1.5),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = client.get(
                base + "/ready",
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
            )
        if response.status_code != 200:
            return False
        body = response.json()
        return isinstance(body, dict) and body.get("ready") is True
    except (httpx.HTTPError, ValueError):
        return False


def _sha256_json(value: dict[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _quote_receipt_snapshot(cost: dict[str, Any] | None) -> dict[str, Any] | None:
    if cost is None:
        return None
    def quote_fields(quote: Any, names: tuple[str, ...]) -> dict[str, Any] | None:
        if quote is None:
            return None
        return {name: getattr(quote, name, None).isoformat()
                if isinstance(getattr(quote, name, None), datetime)
                else getattr(quote, name, None) for name in names}
    return {
        "item_display_minor": cost.get("item_display_minor"),
        "item_fx": cost.get("item_fx"),
        "fulfillment_display_minor": cost.get("fulfillment_display_minor"),
        "fulfillment_fx": cost.get("fulfillment_fx"),
        "fulfillment": quote_fields(cost.get("fulfillment"), (
            "id", "charge_basis", "provider", "provider_quote_id", "amount_minor",
            "currency", "observed_at", "expires_at", "status",
        )),
        "payable_tax_minor": cost.get("payable_tax_minor"),
        "tax": quote_fields(cost.get("tax"), (
            "id", "provider", "provider_quote_id", "amount_minor", "currency",
            "basis", "authoritative", "jurisdiction", "tax_category", "rule_version",
            "observed_at", "expires_at", "status",
        )),
        "tax_fx": cost.get("tax_fx"),
        "payment_capability": quote_fields(cost.get("payment"), (
            "provider", "provider_reference", "observed_at", "expires_at",
        )),
    }


def _purchase_authorization_item(
    row: tuple[CartItem | None, Variant, Listing, Merchant],
    *,
    action: str,
    quantity: int,
    market_context: CheckoutRequest | None = None,
    cost: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _, variant, listing, merchant = row
    destination_hash = (
        hashlib.sha256(market_context.destination_key.encode("utf-8")).hexdigest()
        if market_context is not None and market_context.destination_key else None
    )
    market_country = market_context.destination_country_code if market_context else None
    fulfillment_mode = market_context.fulfillment_mode if market_context else None
    display_currency = market_context.display_currency if market_context else None
    unit_price = cost["item_display_minor"] if cost is not None else variant.price_minor
    currency = (market_context.display_currency or variant.currency).upper() if market_context else variant.currency.upper()
    snapshot = {
        "schema_version": 1,
        "action": action,
        "catalog_product_id": listing.catalog_product_id,
        "variant_id": variant.id,
        "listing_id": listing.id,
        "merchant_id": merchant.id,
        "variant_version": variant.version,
        "variant_state": variant.state,
        "listing_state": listing.state,
        "merchant_state": merchant.state,
        "sku": variant.sku,
        "options": variant.options,
        "source_price_minor": variant.price_minor,
        "source_currency": variant.currency,
        "authorized_unit_price_minor": unit_price,
        "authorized_currency": currency,
        "quantity": quantity,
        "available_stock": max(0, variant.on_hand - variant.reserved_qty),
        "market_country_code": market_country,
        "destination_key_sha256": destination_hash,
        "fulfillment_mode": fulfillment_mode,
        "display_currency": display_currency,
        "market_cost_quotes": _quote_receipt_snapshot(cost),
    }
    return {
        "catalog_product_id": listing.catalog_product_id,
        "variant_id": variant.id,
        "listing_id": listing.id,
        "merchant_id": merchant.id,
        "action": action,
        "offer_snapshot_sha256": _sha256_json(snapshot),
        "market_country_code": market_country,
        "destination_key_sha256": destination_hash,
        "fulfillment_mode": fulfillment_mode,
        "display_currency": display_currency,
        "quantity": quantity,
        "unit_price_minor": unit_price,
        "currency": currency,
    }


def _commerce_age_evidence_fields(request: Request, subject_id: str) -> dict[str, Any]:
    raw = request.headers.get("x-cirvanna-age-attestation")
    signature = request.headers.get("x-cirvanna-age-attestation-signature")
    request_id = request.headers.get("x-cirvanna-age-evidence-request-id")
    if raw is None and signature is None and request_id is None:
        return {}
    if not raw or len(raw) > 8192 or not signature or not 64 <= len(signature) <= 128 or not request_id:
        raise HTTPException(422, detail={"code": "AGE_EVIDENCE_HEADERS_INCOMPLETE"})
    try:
        attestation = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "AGE_EVIDENCE_HEADER_INVALID"}) from exc
    if (
        not isinstance(attestation, dict)
        or attestation.get("subject_id") != subject_id
        or attestation.get("request_id") != request_id
        or attestation.get("purpose") != "shopper_eligibility"
    ):
        raise HTTPException(403, detail={"code": "AGE_EVIDENCE_SUBJECT_OR_REQUEST_MISMATCH"})
    return {
        "request_id": request_id,
        "age_attestation": attestation,
        "age_attestation_signature": signature,
    }


def _request_cal_purchase_receipts(
    request: Request,
    subject_id: str,
    authorizations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not authorizations:
        return []
    age_fields = _commerce_age_evidence_fields(request, subject_id)
    if age_fields and len({item["catalog_product_id"] for item in authorizations}) > 25:
        raise HTTPException(422, detail={"code": "AGE_EVIDENCE_SINGLE_REQUEST_LIMIT_EXCEEDED"})
    base, service_token, signing_key = _cal_gateway_settings()
    scheme, _, user_token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not user_token.strip():
        raise HTTPException(401, detail={"code": "USER_BEARER_REQUIRED"})
    receipts: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    product_ids: set[str] = set()

    def send_batch(batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
        try:
            with httpx.Client(
                timeout=httpx.Timeout(8.0, connect=2.0),
                trust_env=False,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    base + "/v1/purchase-authorizations",
                    headers={
                        "Authorization": "Bearer " + service_token,
                        "X-End-User-Authorization": "Bearer " + user_token.strip(),
                        "Accept": "application/json",
                    },
                    json={"user_id": subject_id, "authorizations": batch, **age_fields},
                )
        except httpx.TimeoutException as exc:
            raise HTTPException(503, detail={"code": "CAL_PURCHASE_AUTHORIZATION_TIMEOUT"}) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(503, detail={"code": "CAL_PURCHASE_AUTHORIZATION_UNAVAILABLE"}) from exc
        if response.status_code != 200:
            raise HTTPException(503, detail={"code": "CAL_PURCHASE_AUTHORIZATION_UNAVAILABLE", "upstream_status": response.status_code})
        try:
            result = response.json()
        except ValueError as exc:
            raise HTTPException(502, detail={"code": "CAL_PURCHASE_AUTHORIZATION_RESPONSE_INVALID"}) from exc
        batch_receipts = result.get("receipts") if isinstance(result, dict) else None
        request_id = result.get("request_id") if isinstance(result, dict) else None
        if (
            not isinstance(result, dict)
            or result.get("subject_id") != subject_id
            or not isinstance(request_id, str) or not request_id.strip()
            or not isinstance(batch_receipts, list)
            or len(batch_receipts) != len(batch)
        ):
            raise HTTPException(502, detail={"code": "CAL_PURCHASE_AUTHORIZATION_RESPONSE_INVALID"})
        expected_by_key = {
            (item["catalog_product_id"], item["variant_id"], item["listing_id"], item["merchant_id"], item["action"]): item
            for item in batch
        }
        verified: list[dict[str, Any]] = []
        for receipt in batch_receipts:
            if not isinstance(receipt, dict):
                raise HTTPException(502, detail={"code": "CAL_PURCHASE_RECEIPT_INVALID"})
            key = (
                receipt.get("catalog_product_id"), receipt.get("variant_id"),
                receipt.get("listing_id"), receipt.get("merchant_id"), receipt.get("action"),
            )
            expected = expected_by_key.get(key)
            signature = receipt.get("signature")
            unsigned = {k: v for k, v in receipt.items() if k != "signature"}
            canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
            expected_signature = hmac.new(signing_key.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
            if (
                expected is None
                or not isinstance(signature, str)
                or not hmac.compare_digest(signature.lower(), expected_signature)
                or receipt.get("subject_id") != subject_id
                or receipt.get("request_id") != request_id
                or receipt.get("candidate_id") != expected["variant_id"]
                or any(receipt.get(field) != value for field, value in expected.items())
                or receipt.get("decision") not in {"SHOW", "BLOCK", "REVIEW"}
                or not isinstance(receipt.get("may_display"), bool)
                or not isinstance(receipt.get("catalog_version"), int)
                or isinstance(receipt.get("catalog_version"), bool)
                or not isinstance(receipt.get("policy_version"), str)
                or not receipt.get("policy_version", "").strip()
            ):
                raise HTTPException(502, detail={"code": "CAL_PURCHASE_RECEIPT_BINDING_OR_SIGNATURE_INVALID"})
            try:
                issued_at = datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00"))
                expires_at = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
                issued_at = _aware_utc(issued_at)
                expires_at = _aware_utc(expires_at)
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise HTTPException(502, detail={"code": "CAL_PURCHASE_RECEIPT_EXPIRY_INVALID"}) from exc
            current = now()
            if (
                issued_at > current + timedelta(seconds=5)
                or expires_at <= current
                or expires_at <= issued_at
                or expires_at - issued_at > timedelta(seconds=65)
            ):
                raise HTTPException(409, detail={"code": "CAL_PURCHASE_RECEIPT_EXPIRED_OR_INVALID"})
            verified.append(receipt)
        return verified

    # The deterministic Decision API accepts at most 25 unique Catalog products.
    for item in authorizations:
        product_id = item["catalog_product_id"]
        if pending and product_id not in product_ids and len(product_ids) >= 25:
            receipts.extend(send_batch(pending))
            pending, product_ids = [], set()
        pending.append(item)
        product_ids.add(product_id)
    if pending:
        receipts.extend(send_batch(pending))
    return receipts


def _cal_audit_from_receipt(
    receipt: dict[str, Any],
    *,
    order_id: str | None = None,
    cart_id: str | None = None,
    cart_version: int | None = None,
) -> CALPurchaseAudit:
    reasons = receipt.get("reason_codes")
    reason_code = None
    if isinstance(reasons, list):
        reason_code = next((str(item)[:180] for item in reasons if isinstance(item, str) and item), None)
    if reason_code is None and receipt.get("decision") != "SHOW":
        reason_code = "CAL_" + str(receipt.get("decision", "REVIEW"))
    issued = _aware_utc(datetime.fromisoformat(receipt["issued_at"].replace("Z", "+00:00")))
    expires = _aware_utc(datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00")))
    return CALPurchaseAudit(
        audit_id=str(uuid.uuid4()),
        order_id=order_id,
        cart_id=cart_id,
        cart_version=cart_version,
        buyer_user_id=receipt["subject_id"],
        action=receipt["action"],
        catalog_product_id=receipt["catalog_product_id"],
        candidate_id=receipt["candidate_id"],
        variant_id=receipt["variant_id"],
        listing_id=receipt["listing_id"],
        merchant_id=receipt["merchant_id"],
        offer_snapshot_sha256=receipt["offer_snapshot_sha256"],
        market_country_code=receipt.get("market_country_code"),
        destination_key_sha256=receipt.get("destination_key_sha256"),
        fulfillment_mode=receipt.get("fulfillment_mode"),
        display_currency=receipt.get("display_currency"),
        quantity=receipt["quantity"],
        unit_price_minor=receipt["unit_price_minor"],
        currency=receipt["currency"],
        catalog_version=receipt["catalog_version"],
        request_id=receipt["request_id"],
        policy_version=receipt["policy_version"],
        decision=receipt["decision"],
        reason_code=reason_code,
        receipt=receipt,
        issued_at=issued,
        expires_at=expires,
        created_at=now(),
    )


def _authorize_cart_rows(
    request: Request,
    db: Session,
    subject_id: str,
    cart: Cart,
    rows: list[tuple[CartItem, Variant, Listing, Merchant]],
    action: str,
) -> list[CALPurchaseAudit]:
    cart_version = cart.version
    inputs = [
        _purchase_authorization_item(row, action=action, quantity=row[0].quantity)
        for row in rows
    ]
    receipts = _request_cal_purchase_receipts(request, subject_id, inputs)
    audits = [
        _cal_audit_from_receipt(receipt, cart_id=cart.id, cart_version=cart_version)
        for receipt in receipts
    ]
    db.add_all(audits)
    db.commit()
    if any(item.decision != "SHOW" or item.receipt.get("may_display") is not True for item in audits):
        raise HTTPException(409, detail={"code": "CAL_CART_REAUTHORIZATION_DENIED"})
    # No product data is returned from a snapshot that changed while the
    # external Decision Gateway was evaluating it.
    locked_cart = db.scalar(
        select(Cart).where(Cart.id == cart.id).with_for_update().execution_options(populate_existing=True)
    )
    fresh_rows = db.execute(
        select(CartItem, Variant, Listing, Merchant)
        .join(Variant, CartItem.variant_id == Variant.id)
        .join(Listing, Variant.listing_id == Listing.id)
        .join(Merchant, Listing.merchant_id == Merchant.id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    expected = {item["variant_id"]: item["offer_snapshot_sha256"] for item in inputs}
    actual = {
        row[1].id: _purchase_authorization_item(row, action=action, quantity=row[0].quantity)["offer_snapshot_sha256"]
        for row in fresh_rows
    }
    if (
        locked_cart is None
        or locked_cart.version != cart_version
        or set(expected) != set(actual)
        or any(expected[key] != actual[key] for key in expected)
    ):
        for audit in audits:
            audit.reason_code = "OFFER_CHANGED_AFTER_CAL"
        db.add_all(audits)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_OFFER_CHANGED_REAUTHORIZE"})
    return audits


def cart_json(db: Session, cart: Cart) -> dict[str, Any]:
    rows = db.execute(select(CartItem, Variant, Listing, Merchant)
        .join(Variant, CartItem.variant_id == Variant.id).join(Listing, Variant.listing_id == Listing.id)
        .join(Merchant, Listing.merchant_id == Merchant.id).where(CartItem.cart_id == cart.id)).all()
    items, subtotals, currencies = [], {}, set()
    for ci, v, listing, merchant in rows:
        available = max(0, v.on_hand - v.reserved_qty)
        valid = v.state == "active" and listing.state == "active" and merchant.state == "approved"
        line = v.price_minor * ci.quantity
        items.append({"variant_id": v.id, "listing_id": listing.id, "catalog_product_id": listing.catalog_product_id,
            "product_name": listing.product_name, "merchant_name": merchant.display_name, "sku": v.sku,
            "options": v.options, "quantity": ci.quantity, "price_minor": v.price_minor, "currency": v.currency,
            "line_total_minor": line, "available_stock": available,
            "availability": "in_stock" if valid and available >= ci.quantity else "unavailable"})
        currencies.add(v.currency)
        subtotals[v.currency] = subtotals.get(v.currency, 0) + line
    return {"cart_id": cart.id, "version": cart.version, "items": items,
        "item_count": sum(x["quantity"] for x in items), "subtotal_by_currency": subtotals,
        "single_currency": len(currencies) <= 1, "updated_at": cart.updated_at}


def order_json(db: Session, order: CommerceOrder, include_url: bool = False) -> dict[str, Any]:
    lines = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all())
    charges = list(db.scalars(select(OrderCharge).where(OrderCharge.order_id == order.id)).all())
    result = {
        "order_id": order.id, "order_number": order.order_number, "status": order.state,
        "payment_status": order.payment_state, "refund_status": order.refund_state, "amount_refunded_minor": order.amount_refunded_minor,
        "fulfillment_state": order.fulfillment_state, "fulfillment_ready": order.fulfillment_state == "ready" and order.state == "paid" and order.refund_state == "none", "currency": order.currency,
        "subtotal_minor": order.subtotal_minor,
        "fulfillment_total_minor": order.fulfillment_total_minor or 0,
        "tax_total_minor": order.tax_total_minor or 0,
        "total_minor": order.total_minor if order.total_minor is not None else order.subtotal_minor,
        "destination_country_code": order.destination_country_code,
        "destination_key": order.destination_key, "fulfillment_mode": order.fulfillment_mode,
        "market_quote_snapshot": order.market_quote_snapshot,
        "commission_minor": order.commission_minor, "expires_at": order.expires_at, "paid_at": order.paid_at,
        "created_at": order.created_at,
        "items": [{
            "merchant_id": i.merchant_id, "variant_id": i.variant_id,
            "catalog_product_id": i.catalog_product_id, "product_name": i.product_name,
            "sku": i.sku, "options": i.options, "quantity": i.quantity,
            "unit_price_minor": i.unit_price_minor, "line_total_minor": i.line_total_minor,
            "source_unit_price_minor": i.source_unit_price_minor, "source_currency": i.source_currency,
            "fx_quote_id": i.fx_quote_id, "commission_bps": i.commission_bps,
            "commission_minor": i.commission_minor,
        } for i in lines],
        "charges": [{
            "charge_type": charge.charge_type, "charge_basis": charge.charge_basis, "description": charge.description,
            "amount_minor": charge.amount_minor, "currency": charge.currency,
            "source_amount_minor": charge.source_amount_minor, "source_currency": charge.source_currency,
            "fx_quote_id": charge.fx_quote_id, "provider": charge.provider,
            "provider_quote_id": charge.provider_quote_id,
            "observed_at": charge.observed_at, "expires_at": charge.expires_at,
        } for charge in charges],
    }
    if include_url and order.checkout_url and order.state == "pending_payment":
        result["checkout_url"] = order.checkout_url
    return result


def persist_stripe_session(db: Session, order_id: str, email: str | None, gateway: StripeGateway) -> dict[str, Any]:
    order = db.scalar(select(CommerceOrder).where(CommerceOrder.id == order_id))
    if order is None:
        raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND"})
    if order.checkout_url and order.state == "pending_payment":
        return {"order": order_json(db, order, True), "checkout_url": order.checkout_url, "duplicate": True}
    if order.state != "pending_payment":
        raise HTTPException(409, detail={"code": "ORDER_NOT_PAYABLE", "state": order.state})
    lines = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)).all())
    charges = list(db.scalars(select(OrderCharge).where(OrderCharge.order_id == order.id).order_by(OrderCharge.charge_type, OrderCharge.id)).all())
    from app.shopify import ShopifyInventoryReservation
    has_shopify_reservation = db.scalar(select(ShopifyInventoryReservation.id).where(
        ShopifyInventoryReservation.commerce_order_id == order.id
    ).limit(1)) is not None
    try:
        session = gateway.create_session(order, lines, charges, email, card_only=has_shopify_reservation)
    except RuntimeError as exc:
        # Network failure may occur after Stripe accepted the request. Keep the
        # reservation and recover via stable provider idempotency on retry.
        raise HTTPException(502, detail={"code": "PAYMENT_SESSION_PENDING_RECONCILIATION",
            "order_id": order.id, "detail": "Retry using the SAME Idempotency-Key; stock remains reserved."}) from exc
    order.payment_session_id, order.checkout_url, order.updated_at = session["id"], session["url"], now()
    db.commit()
    db.refresh(order)
    return {"order": order_json(db, order, True), "checkout_url": order.checkout_url, "duplicate": False}


def release_reservations(db: Session, order: CommerceOrder, final_state: str) -> None:
    rows = list(db.scalars(select(StockReservation).where(
        StockReservation.order_id == order.id, StockReservation.state == "reserved").with_for_update()).all())
    for reservation in rows:
        changed = db.execute(update(Variant).where(Variant.id == reservation.variant_id,
            Variant.reserved_qty >= reservation.quantity).values(
            reserved_qty=Variant.reserved_qty - reservation.quantity, version=Variant.version + 1, updated_at=now(), observed_at=now()))
        if changed.rowcount != 1:
            raise RuntimeError("Inventory reservation invariant failed")
        reservation.state = "released"
    order.state = final_state
    if final_state in {"checkout_failed", "payment_failed"}:
        order.payment_state = "failed"
    order.updated_at = now()


def settle_paid(
    db: Session, order: CommerceOrder, amount_total: int, currency: str,
    payment_intent_id: str | None = None,
) -> None:
    if payment_intent_id:
        if order.payment_intent_id and order.payment_intent_id != payment_intent_id:
            raise HTTPException(409, detail={"code": "PAYMENT_INTENT_MISMATCH"})
        order.payment_intent_id = payment_intent_id
    if order.state == "paid":
        return
    if order.state != "pending_payment":
        raise HTTPException(409, detail={"code": "PAYMENT_ORDER_NOT_PENDING", "state": order.state})
    expected_total = order.total_minor if order.total_minor is not None else order.subtotal_minor
    if amount_total != expected_total or currency.lower() != order.currency.lower():
        raise HTTPException(400, detail={"code": "PAYMENT_AMOUNT_MISMATCH"})
    reservations = list(db.scalars(select(StockReservation).where(
        StockReservation.order_id == order.id, StockReservation.state == "reserved").with_for_update()).all())
    if not reservations:
        raise HTTPException(409, detail={"code": "ACTIVE_RESERVATION_MISSING"})
    for r in reservations:
        changed = db.execute(update(Variant).where(Variant.id == r.variant_id,
            Variant.reserved_qty >= r.quantity, Variant.on_hand >= r.quantity).values(
            on_hand=Variant.on_hand - r.quantity, reserved_qty=Variant.reserved_qty - r.quantity,
            version=Variant.version + 1, updated_at=now(), observed_at=now()))
        if changed.rowcount != 1:
            raise HTTPException(409, detail={"code": "STOCK_SETTLEMENT_CONFLICT"})
        r.state = "consumed"
        db.add(InventoryMovement(id=str(uuid.uuid4()), variant_id=r.variant_id,
            actor_user_id="system:payment-webhook", delta=-r.quantity, reason=f"sale:{order.order_number}"))
    from app.shopify import ShopifyInventoryReservation
    has_shopify_reservations = db.scalar(select(ShopifyInventoryReservation.id).where(
        ShopifyInventoryReservation.commerce_order_id == order.id
    ).limit(1)) is not None
    order.state, order.payment_state, order.paid_at, order.updated_at = "paid", "paid", now(), now()
    # A prior provider uninstall/redaction/manual safety hold must survive payment.
    if order.fulfillment_state != "manual_review":
        order.fulfillment_state = "provider_pending" if has_shopify_reservations else "ready"
    # Insert the ownership-intent event in the SAME transaction as settlement.
    # A stable event ID and unique aggregate/type constraint make webhook replay safe.
    lines = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)).all())
    event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"cirvanna:order-paid:{order.id}"))
    db.add(CommerceOutboxEvent(
        event_id=event_id, aggregate_type="commerce_order", aggregate_id=order.id,
        event_type="commerce.order.paid", schema_version=1,
        payload={
            "event_id": event_id, "event_type": "commerce.order.paid", "schema_version": 1,
            "occurred_at": now().isoformat(), "order_id": order.id, "order_number": order.order_number,
            "buyer_user_id": order.buyer_user_id, "currency": order.currency,
            "paid_at": order.paid_at.isoformat() if order.paid_at else None,
            "total_minor": order.total_minor if order.total_minor is not None else order.subtotal_minor,
            "fulfillment_mode": order.fulfillment_mode,
            "payment_method_family": "card",
            "personalization_consent_receipt_id": order.tal_consent_receipt_id,
            "items": [{
                "order_item_id": item.id, "catalog_product_id": item.catalog_product_id,
                "merchant_id": item.merchant_id, "merchant_variant_id": item.variant_id,
                "sku": item.sku, "product_name": item.product_name, "options": item.options,
                "quantity": item.quantity, "unit_price_minor": item.unit_price_minor,
                "currency": order.currency,
            } for item in lines],
            "ownership_authority": "verified_payment",
            "fulfillment_ready": order.fulfillment_state == "ready",
            "fulfillment_state": order.fulfillment_state,
        },
    ))
    cart = db.scalar(select(Cart).where(Cart.user_id == order.buyer_user_id))
    if cart:
        ids = [r.variant_id for r in reservations]
        db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.variant_id.in_(ids)).delete(synchronize_session=False)
        cart.version, cart.updated_at = cart.version + 1, now()


def verify_stripe_signature(payload: bytes, signature: str, secret: str, tolerance: int = 300) -> None:
    if not secret:
        raise HTTPException(503, detail={"code": "PAYMENT_WEBHOOK_NOT_CONFIGURED"})
    fields: dict[str, list[str]] = {}
    for part in signature.split(","):
        key, sep, value = part.strip().partition("=")
        if sep:
            fields.setdefault(key, []).append(value)
    if not fields.get("t") or not fields.get("v1"):
        raise HTTPException(400, detail={"code": "INVALID_PAYMENT_SIGNATURE"})
    try:
        ts = int(fields["t"][0])
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "INVALID_PAYMENT_SIGNATURE"}) from exc
    if abs(int(time.time()) - ts) > tolerance:
        raise HTTPException(400, detail={"code": "STALE_PAYMENT_SIGNATURE"})
    expected = hmac.new(secret.encode(), str(ts).encode() + b"." + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, value) for value in fields["v1"]):
        raise HTTPException(400, detail={"code": "INVALID_PAYMENT_SIGNATURE"})


app = FastAPI(title="Cirvanna Commerce Service", version="0.1.0")
install_observability(app, SERVICE)
cors = [x.strip().rstrip("/") for x in os.getenv("COMMERCE_CORS_ORIGINS", "").split(",") if x.strip()]
if cors:
    app.add_middleware(CORSMiddleware, allow_origins=cors, allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Stripe-Signature", "X-Commerce-Cron-Token"],
        max_age=600)


def _ensure_local_fulfillment_precision_column(bind=engine) -> None:
    """Upgrade this additive field for existing local create_all databases."""
    table_name = "commerce_offer_fulfillment_quotes"
    with bind.begin() as connection:
        inspector = inspect(connection)
        if table_name not in set(inspector.get_table_names()):
            return
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if "distance_precision_verified_at" in columns:
            return
        column_type = DateTime(timezone=True).compile(dialect=connection.dialect)
        connection.execute(text(
            f"ALTER TABLE {table_name} ADD COLUMN distance_precision_verified_at {column_type}"
        ))


@app.on_event("startup")
def startup() -> None:
    if os.getenv("COMMERCE_AUTO_CREATE_SCHEMA", "true").lower() == "true":
        Base.metadata.create_all(bind=engine)
        _ensure_local_fulfillment_precision_column(engine)


@app.get("/me", tags=["identity"])
def get_current_actor(actor: Annotated[Actor, Depends(require_actor)]) -> dict[str, Any]:
    """Return the actor derived from a verified signed token, never caller-supplied IDs."""
    return {"user_id": actor.user_id, "role": actor.role, "email": actor.email}


@app.get("/business/organizations/me", tags=["business tenants"])
def my_business_organizations(
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """List only active business memberships belonging to the verified subject."""
    rows = db.execute(
        select(BusinessOrganization, BusinessMembership)
        .join(BusinessMembership, BusinessMembership.organization_id == BusinessOrganization.id)
        .where(
            BusinessMembership.subject_user_id == actor.user_id,
            BusinessMembership.status == "active",
            BusinessOrganization.lifecycle_state == "active",
        )
        .order_by(BusinessOrganization.organization_type, BusinessOrganization.legal_name, BusinessOrganization.id)
    ).all()
    return {"items": [{
        "organization_id": org.id,
        "organization_type": org.organization_type,
        "legal_name": org.legal_name,
        "jurisdiction_code": org.jurisdiction_code,
        "verification_status": org.verification_status,
        "membership_role": membership.role,
    } for org, membership in rows]}


@app.get("/business/organizations/{organization_id}", tags=["business tenants"])
def get_business_organization(
    organization_id: uuid.UUID,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Resolve an organization only through the caller's active membership."""
    row = db.execute(
        select(BusinessOrganization, BusinessMembership)
        .join(BusinessMembership, BusinessMembership.organization_id == BusinessOrganization.id)
        .where(
            BusinessOrganization.id == str(organization_id),
            BusinessMembership.subject_user_id == actor.user_id,
            BusinessMembership.status == "active",
            BusinessOrganization.lifecycle_state == "active",
        )
    ).first()
    if row is None:
        # Same response for absent and foreign tenants prevents enumeration.
        raise HTTPException(404, detail={"code": "BUSINESS_ORGANIZATION_NOT_FOUND"})
    org, membership = row
    return {
        "organization_id": org.id,
        "organization_type": org.organization_type,
        "legal_name": org.legal_name,
        "jurisdiction_code": org.jurisdiction_code,
        "verification_status": org.verification_status,
        "membership_role": membership.role,
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "alive", "service": SERVICE}


@app.get("/ready", response_model=Readiness)
def readiness(db: Annotated[Session, Depends(get_db)]) -> Readiness:
    """Require DB reachability, complete schema, current migration, and integrations."""
    migrations_required = os.getenv("COMMERCE_AUTO_CREATE_SCHEMA", "true").lower() != "true"
    connected = False
    schema_present = False
    schema_revision = None
    try:
        db.execute(text("SELECT 1"))
        connected = True
        table_names = set(inspect(db.get_bind()).get_table_names())
        schema_present = set(Base.metadata.tables).issubset(table_names)
        if "alembic_version" in table_names:
            schema_revision = db.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).scalar_one_or_none()
    except SQLAlchemyError:
        # A failed DB/schema probe must never be interpreted as ready.
        connected = False
        schema_present = False

    auth_ok = _authentication_configured()
    catalog_ok = bool(os.getenv("CATALOG_API_URL") and os.getenv("CATALOG_API_TOKEN"))
    marketplace_read_auth_configured = len(os.getenv("COMMERCE_MARKETPLACE_READ_TOKEN", "").encode("utf-8")) >= 32
    payment_ok = StripeGateway().ready
    try:
        cal_base, cal_token, cal_signing_key = _cal_gateway_settings()
        cal_gateway_configured = True
        cal_signer_configured = len(cal_signing_key.encode("utf-8")) >= 32
    except HTTPException:
        cal_base = cal_token = ""
        cal_gateway_configured = False
        cal_signer_configured = False

    migrations_applied = schema_revision == EXPECTED_SCHEMA_REVISION
    provider_required = provider_verification_required()
    adapter_prefixes = (
        "MERCHANT_VERIFICATION_ADAPTER", "FULFILLMENT_ADAPTER", "FX_ADAPTER",
        "TAX_ADAPTER", "PAYMENT_CAPABILITY_ADAPTER",
    )
    # One shared deadline bounds this request. A process-wide worker pool and
    # semaphore cap outstanding probes across requests: timed-out work keeps its
    # slot until it actually exits, so slow trickling endpoints cannot spawn an
    # unbounded number of threads or sockets.
    probe_futures: dict[str, Any] = {}
    probe_results: dict[str, bool] = {}
    if cal_gateway_configured and not _submit_readiness_probe(
        probe_futures, "cal", _cal_gateway_probe, cal_base, cal_token
    ):
        probe_results["cal"] = False
    if provider_required:
        for prefix in adapter_prefixes:
            if not _submit_readiness_probe(probe_futures, prefix, adapter_ready, prefix):
                probe_results[prefix] = False
    completed, _pending = wait(tuple(probe_futures.values()), timeout=3.5)
    for name, future in probe_futures.items():
        if future not in completed:
            probe_results[name] = False
            continue
        try:
            probe_results[name] = bool(future.result())
        except Exception:
            probe_results[name] = False
    cal_gateway_ready = probe_results.get("cal", False)
    merchant_provider_ready = probe_results.get("MERCHANT_VERIFICATION_ADAPTER", False)
    fulfillment_provider_ready = probe_results.get("FULFILLMENT_ADAPTER", False)
    fx_provider_ready = probe_results.get("FX_ADAPTER", False)
    tax_provider_ready = probe_results.get("TAX_ADAPTER", False)
    payment_capability_provider_ready = probe_results.get("PAYMENT_CAPABILITY_ADAPTER", False)
    provider_dependencies_ready = (
        not provider_required
        or all([
            merchant_provider_ready,
            fulfillment_provider_ready,
            fx_provider_ready,
            tax_provider_ready,
            payment_capability_provider_ready,
        ])
    )
    ready = (
        connected
        and schema_present
        and auth_ok
        and catalog_ok
        and marketplace_read_auth_configured
        and payment_ok
        and cal_gateway_configured
        and cal_signer_configured
        and cal_gateway_ready
        and provider_dependencies_ready
        and (not migrations_required or migrations_applied)
    )
    result = Readiness(status="ready" if ready else "not_ready", service=SERVICE,
        database_connected=connected, schema_present=schema_present,
        authentication_configured=auth_ok, authentication_mode=_commerce_auth_mode(),
        catalog_configured=catalog_ok, marketplace_read_auth_configured=marketplace_read_auth_configured,
        payment_configured=payment_ok,
        cal_purchase_gateway_configured=cal_gateway_configured,
        cal_purchase_receipt_signer_configured=cal_signer_configured,
        cal_gateway_ready=cal_gateway_ready,
        provider_verification_required=provider_required,
        merchant_verification_provider_ready=merchant_provider_ready,
        fulfillment_provider_ready=fulfillment_provider_ready,
        fx_provider_ready=fx_provider_ready,
        tax_provider_ready=tax_provider_ready,
        payment_capability_provider_ready=payment_capability_provider_ready,
        migrations_required=migrations_required,
        migrations_applied=migrations_applied, schema_revision=schema_revision, ready=ready)
    if not ready:
        raise HTTPException(503, detail=result.model_dump())
    return result

@app.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {"service": SERVICE, "persistent_carts": True, "saved_products": True,
        "merchant_onboarding": True, "variant_inventory": True, "transactional_reservations": True,
        "idempotent_orders": True, "stripe_hosted_checkout": StripeGateway().ready,
        "verified_payment_webhooks": bool(os.getenv("STRIPE_WEBHOOK_SECRET")),
        "verified_charge_refund_reconciliation": bool(os.getenv("STRIPE_WEBHOOK_SECRET")),
        "physical_return_reconciliation": False,
        "automated_seller_payouts": False, "shipping_tax_calculation": False,
        "multimarket_onboarding": True, "localized_offer_pricing": True,
        "marketplace_offer_read_requires_service_auth": True,
        "marketplace_offer_read_service_auth_configured": len(os.getenv("COMMERCE_MARKETPLACE_READ_TOKEN", "").encode("utf-8")) >= 32,
        "provider_quote_ingestion": bool(os.getenv("COMMERCE_MARKET_CONTEXT_TOKEN")),
        "provider_verification_required": provider_verification_required(),
        "merchant_verification_adapter_configured": adapter_configured("MERCHANT_VERIFICATION_ADAPTER"),
        "fulfillment_adapter_configured": adapter_configured("FULFILLMENT_ADAPTER"),
        "fx_adapter_configured": adapter_configured("FX_ADAPTER"),
        "tax_adapter_configured": adapter_configured("TAX_ADAPTER"),
        "payment_capability_adapter_configured": adapter_configured("PAYMENT_CAPABILITY_ADAPTER"),
        "fulfillment_booking_and_tracking": False,
        "seller_payouts": False,
        "landed_cost_comparison": True, "checkout_landed_cost_revalidation": False,
        "catacaci_eligibility": False, "candidate_bound_purchase_authorization_configured": bool(os.getenv("DECISION_GATEWAY_URL") and os.getenv("DECISION_GATEWAY_TOKEN") and os.getenv("CAL_PURCHASE_RECEIPT_HMAC_SECRET")), "click_it_reconstruction": False,
        "virtual_twin_generation": False, "virtual_try_on": False}


@app.post("/merchants/applications", status_code=201)
def apply_merchant(payload: MerchantApplication, actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    # Any authenticated user may apply; the trusted identity issuer must grant
    # the merchant role separately before approved seller operations are allowed.
    exists = db.scalar(select(Merchant).where(Merchant.owner_user_id == actor.user_id))
    if exists:
        raise HTTPException(409, detail={"code": "MERCHANT_APPLICATION_EXISTS", "merchant": merchant_json(exists)})
    legacy_country = payload.country_code or payload.legal_country_code
    legal_country = payload.legal_country_code or legacy_country
    merchant = Merchant(id=str(uuid.uuid4()), owner_user_id=actor.user_id,
        display_name=payload.display_name, legal_name=payload.legal_name, country_code=legacy_country,
        brand_home_country_code=payload.brand_home_country_code, legal_country_code=legal_country,
        contact_email=payload.contact_email, verification_reference=None, state="pending")
    created_at = now()
    db.add(merchant)
    db.add(BusinessOrganization(
        id=merchant.id, organization_type="merchant", legal_name=merchant.legal_name,
        jurisdiction_code=legal_country, verification_status="pending", lifecycle_state="pending",
        created_at=created_at, updated_at=created_at,
    ))
    db.add(BusinessMembership(
        id=f"merchant-owner:{merchant.id}", organization_id=merchant.id,
        subject_user_id=actor.user_id, role="owner", status="active", granted_at=created_at,
        created_at=created_at,
    ))
    db.add(BusinessAuditEvent(
        id=str(uuid.uuid4()), organization_id=merchant.id, actor_user_id=actor.user_id,
        event_type="organization_created", subject_reference=merchant.id,
        details={"source": "merchant_application", "organization_type": "merchant"},
        created_at=created_at,
    ))
    db.add(BusinessAuditEvent(
        id=str(uuid.uuid4()), organization_id=merchant.id, actor_user_id=actor.user_id,
        event_type="membership_granted", subject_reference=actor.user_id,
        details={"role": "owner", "source": "merchant_application"},
        created_at=created_at,
    ))
    for market_country in payload.operating_markets:
        db.add(MerchantOperatingMarket(
            id=str(uuid.uuid4()), merchant_id=merchant.id, market_country_code=market_country,
            state="pending", display_currency=None, locale=None,
        ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "MERCHANT_APPLICATION_EXISTS"}) from exc
    db.refresh(merchant)
    return merchant_json(merchant)


@app.get("/merchants/me")
def merchant_me(actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    merchant = db.scalar(select(Merchant).where(Merchant.owner_user_id == actor.user_id))
    if not merchant:
        raise HTTPException(404, detail={"code": "MERCHANT_APPLICATION_NOT_FOUND"})
    return merchant_json(merchant)



@app.get("/admin/merchants")
def list_merchants(
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
    state: Literal["pending", "approved", "rejected", "suspended"] | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    """Return a paginated merchant review queue to authenticated administrators."""
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    stmt = select(Merchant)
    count_stmt = select(func.count()).select_from(Merchant)
    if state is not None:
        stmt = stmt.where(Merchant.state == state)
        count_stmt = count_stmt.where(Merchant.state == state)
    total = int(db.scalar(count_stmt) or 0)
    rows = list(db.scalars(
        stmt.order_by(Merchant.created_at.desc(), Merchant.id).offset(offset).limit(limit)
    ).all())
    # Do not expose owner_user_id or internal verification references in the queue.
    return {
        "items": [{
            "merchant_id": merchant.id,
            "display_name": merchant.display_name,
            "legal_name": merchant.legal_name,
            "country_code": merchant.country_code,
            "brand_home_country_code": merchant.brand_home_country_code,
            "legal_country_code": merchant.legal_country_code or merchant.country_code,
            "contact_email": merchant.contact_email,
            "status": merchant.state,
            "commission_bps": merchant.commission_bps,
            "decision_note": merchant.decision_note,
            "created_at": merchant.created_at.isoformat() if merchant.created_at else None,
        } for merchant in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@app.post("/admin/merchants/{merchant_id}/decision")
def decide_merchant(merchant_id: uuid.UUID, payload: MerchantDecision,
    actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    merchant = db.get(Merchant, str(merchant_id))
    if not merchant:
        raise HTTPException(404, detail={"code": "MERCHANT_NOT_FOUND"})
    verified_reference = payload.verification_reference.strip() if payload.verification_reference else None
    verification_audit_note = None
    if payload.decision == "approve":
        if not verified_reference:
            raise HTTPException(409, detail={"code": "MERCHANT_VERIFICATION_REQUIRED",
                "detail": "A provider verification reference is required before merchant approval."})
        if provider_verification_required():
            operating_markets = list(db.scalars(select(MerchantOperatingMarket.market_country_code).where(
                MerchantOperatingMarket.merchant_id == merchant.id
            )).all())
            provider_evidence = verify_merchant_approval(
                merchant,
                verified_reference,
                operating_markets=operating_markets,
            )
            verified_reference = provider_evidence["verification_reference"]
            verification_audit_note = provider_evidence["audit_note"]
        merchant.verification_reference = verified_reference
    previous_state = merchant.state
    previous_commission_bps = merchant.commission_bps
    merchant.state = {"approve": "approved", "reject": "rejected", "suspend": "suspended"}[payload.decision]
    merchant.commission_bps = payload.commission_bps
    merchant.decision_note = payload.note.strip() if payload.note else None
    merchant.updated_at = now()
    audit_note = merchant.decision_note
    if verification_audit_note:
        audit_note = (audit_note + " | " if audit_note else "") + verification_audit_note
        audit_note = audit_note[:500]
    organization = db.get(BusinessOrganization, merchant.id)
    if organization is None:
        db.rollback()
        raise HTTPException(409, detail={"code": "BUSINESS_ORGANIZATION_MISSING"})
    previous_verification_status = organization.verification_status
    previous_lifecycle_state = organization.lifecycle_state
    organization.verification_status = {
        "approved": "verified", "rejected": "rejected", "suspended": "suspended",
    }[merchant.state]
    organization.lifecycle_state = {
        "approved": "active", "rejected": "closed", "suspended": "suspended",
    }[merchant.state]
    organization.updated_at = merchant.updated_at
    verification_digest = hashlib.sha256(verified_reference.encode()).hexdigest() if verified_reference else None
    db.add(BusinessAuditEvent(
        id=str(uuid.uuid4()), organization_id=organization.id, actor_user_id=actor.user_id,
        event_type="verification_decided", subject_reference=merchant.id,
        evidence_digest=verification_digest,
        details={
            "decision": payload.decision,
            "previous_verification_status": previous_verification_status,
            "verification_status": organization.verification_status,
            "previous_lifecycle_state": previous_lifecycle_state,
            "lifecycle_state": organization.lifecycle_state,
        },
        created_at=merchant.updated_at,
    ))
    db.add(MerchantDecisionAudit(
        id=str(uuid.uuid4()),
        merchant_id=merchant.id,
        actor_user_id=actor.user_id,
        decision=payload.decision,
        previous_state=previous_state,
        new_state=merchant.state,
        previous_commission_bps=previous_commission_bps,
        commission_bps=merchant.commission_bps,
        verification_reference=verified_reference,
        note=audit_note,
        occurred_at=merchant.updated_at,
    ))
    db.commit()
    db.refresh(merchant)
    return merchant_json(merchant)


def trusted_catalog_image_urls(_product: dict[str, Any]) -> list[str]:
    """Fail closed: URL syntax is not proof of masking or publication authorization.

    Raw Catalog URLs must not be copied into merchant listing records or returned
    to clients. A future ingestion flow may store a private asset only after an
    asset-digest-bound masking receipt is independently verified.
    """
    return []


@app.get("/merchant/markets")
def list_merchant_markets(
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    merchant = approved_merchant(db, actor)
    rows = list(db.scalars(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant.id
    ).order_by(MerchantOperatingMarket.market_country_code)).all())
    return {"items": [{
        "market_country_code": row.market_country_code,
        "state": row.state,
        "display_currency": row.display_currency,
        "locale": row.locale,
        "tax_provider": row.tax_provider,
        "tax_capability_ready": quote_is_current(row.tax_capability_observed_at, row.tax_capability_expires_at),
        "fulfillment_provider": row.fulfillment_provider,
        "fulfillment_capability_ready": quote_is_current(row.fulfillment_capability_observed_at, row.fulfillment_capability_expires_at),
        "activated_at": row.activated_at.isoformat() if row.activated_at else None,
    } for row in rows]}


@app.post("/merchant/markets", status_code=201)
def declare_merchant_market(
    payload: MarketDeclaration,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    # The parent merchant row is the serialization point shared with admin
    # activation. The lock is held until this declaration commits.
    merchant = approved_merchant(db, actor, for_update=True)
    row = db.scalar(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant.id,
        MerchantOperatingMarket.market_country_code == payload.market_country_code,
    ))
    if row is None:
        row = MerchantOperatingMarket(
            id=str(uuid.uuid4()), merchant_id=merchant.id,
            market_country_code=payload.market_country_code, state="pending",
            display_currency=payload.display_currency, locale=payload.locale,
        )
        db.add(row)
    else:
        row.display_currency = payload.display_currency
        row.locale = payload.locale
        # A merchant may not activate a market or reverse a block.
        if row.state == "active":
            row.state = "pending"
            row.activated_by = None
            row.activated_at = None
    db.commit()
    db.refresh(row)
    return {
        "market_country_code": row.market_country_code,
        "state": row.state,
        "display_currency": row.display_currency,
        "locale": row.locale,
        "activation_authority": "admin",
    }


@app.get("/merchants/me/markets")
def list_my_markets(actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    merchant = db.scalar(select(Merchant).where(Merchant.owner_user_id == actor.user_id))
    if merchant is None:
        raise HTTPException(404, detail={"code": "MERCHANT_APPLICATION_NOT_FOUND"})
    rows = list(db.scalars(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant.id,
    ).order_by(MerchantOperatingMarket.market_country_code)).all())
    return {"items": [merchant_market_json(row) for row in rows]}


@app.get("/admin/merchants/{merchant_id}/markets")
def list_merchant_markets(
    merchant_id: uuid.UUID,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    merchant = db.get(Merchant, str(merchant_id))
    if merchant is None:
        raise HTTPException(404, detail={"code": "MERCHANT_NOT_FOUND"})
    rows = list(db.scalars(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant.id,
    ).order_by(MerchantOperatingMarket.market_country_code)).all())
    return {"merchant_id": merchant.id, "items": [merchant_market_json(row, include_evidence=True) for row in rows]}


@app.put("/admin/merchants/{merchant_id}/markets/{market_country_code}")
def set_merchant_market_state(
    merchant_id: uuid.UUID,
    market_country_code: str,
    payload: MarketActivation,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    market_code = _valid_country(market_country_code)
    # Lock the same parent row as merchant market declarations before reading
    # the operating-market set used by the KYB verification request.
    merchant = lock_merchant_by_id(db, str(merchant_id))
    if merchant is None:
        raise HTTPException(404, detail={"code": "MERCHANT_NOT_FOUND"})
    market = db.scalar(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant.id,
        MerchantOperatingMarket.market_country_code == market_code,
    ))
    if market is None:
        raise HTTPException(404, detail={"code": "MERCHANT_MARKET_NOT_DECLARED"})
    if payload.state == "active":
        if merchant.state != "approved":
            raise HTTPException(409, detail={"code": "MERCHANT_NOT_APPROVED"})
        display_currency = payload.display_currency or market.display_currency
        if not display_currency:
            raise HTTPException(409, detail={"code": "MARKET_DISPLAY_CURRENCY_REQUIRED"})
        capable = list(db.scalars(select(MarketPaymentCapability).where(
            MarketPaymentCapability.merchant_id == merchant.id,
            MarketPaymentCapability.market_country_code == market_code,
            MarketPaymentCapability.state == "active",
        )).all())
        if not any(
            quote_is_current(item.observed_at, item.expires_at)
            and bool(item.transaction_currencies)
            and bool(item.settlement_currencies)
            and bool(item.payment_methods)
            for item in capable
        ):
            raise HTTPException(409, detail={"code": "MARKET_PAYMENT_CAPABILITY_NOT_READY"})
        if provider_verification_required():
            # Approval evidence is bound to the operating-market set at approval.
            # Re-verify that complete set at activation so a newly declared market
            # cannot inherit stale or out-of-scope KYB evidence.
            operating_markets = list(db.scalars(select(
                MerchantOperatingMarket.market_country_code
            ).where(MerchantOperatingMarket.merchant_id == merchant.id)).all())
            stored_reference = merchant.verification_reference or ""
            provider_reference = (
                stored_reference.split(":", 1)[1] if ":" in stored_reference else stored_reference
            )
            verify_merchant_approval(
                merchant, provider_reference, operating_markets=operating_markets,
            )
        if not quote_is_current(payload.tax_capability_observed_at, payload.tax_capability_expires_at):
            raise HTTPException(409, detail={"code": "MARKET_TAX_CAPABILITY_NOT_READY"})
        verify_tax_market_capability(
            merchant_id=merchant.id,
            market_country_code=market_code,
            provider=payload.tax_provider or "",
            provider_reference=payload.tax_provider_reference or "",
            observed_at=payload.tax_capability_observed_at,
            expires_at=payload.tax_capability_expires_at,
        )
        if not quote_is_current(payload.fulfillment_capability_observed_at, payload.fulfillment_capability_expires_at):
            raise HTTPException(409, detail={"code": "MARKET_FULFILLMENT_CAPABILITY_NOT_READY"})
        verify_fulfillment_market(
            merchant_id=merchant.id,
            market_country_code=market_code,
            provider=payload.fulfillment_provider or "",
            provider_reference=payload.fulfillment_provider_reference or "",
            observed_at=payload.fulfillment_capability_observed_at,
            expires_at=payload.fulfillment_capability_expires_at,
        )
        market.display_currency = display_currency
        market.locale = payload.locale or market.locale
        market.tax_provider = payload.tax_provider
        market.tax_provider_reference = payload.tax_provider_reference
        market.tax_capability_observed_at = payload.tax_capability_observed_at
        market.tax_capability_expires_at = payload.tax_capability_expires_at
        market.fulfillment_provider = payload.fulfillment_provider
        market.fulfillment_provider_reference = payload.fulfillment_provider_reference
        market.fulfillment_capability_observed_at = payload.fulfillment_capability_observed_at
        market.fulfillment_capability_expires_at = payload.fulfillment_capability_expires_at
        market.activated_by = actor.user_id
        market.activated_at = now()
    else:
        market.activated_by = None
        market.activated_at = None
    market.state = payload.state
    market.updated_at = now()
    db.commit()
    return {
        "merchant_id": merchant.id,
        "market_country_code": market.market_country_code,
        "state": market.state,
        "display_currency": market.display_currency,
        "locale": market.locale,
        "activated_at": market.activated_at.isoformat() if market.activated_at else None,
    }


def _validate_quote_variant(db: Session, variant_id: str) -> Variant:
    variant = db.get(Variant, variant_id)
    if variant is None or variant.state != "active":
        raise HTTPException(404, detail={"code": "ACTIVE_VARIANT_NOT_FOUND"})
    return variant


@app.post("/internal/market-context/variants/{variant_id}/fx-quotes", status_code=201)
def ingest_fx_quote(
    variant_id: uuid.UUID,
    payload: FXQuoteIn,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Header(alias="X-Commerce-Market-Context-Token")] = None,
):
    _require_market_context_token(token)
    variant = _validate_quote_variant(db, str(variant_id))
    if not quote_is_current(payload.observed_at, payload.expires_at):
        raise HTTPException(422, detail={"code": "FX_QUOTE_NOT_CURRENT"})
    verify_fx_quote(str(variant_id), payload.model_dump(mode="json"))
    existing = db.scalar(select(OfferFXQuote).where(
        OfferFXQuote.variant_id == variant.id,
        OfferFXQuote.provider == payload.provider,
        OfferFXQuote.provider_quote_id == payload.provider_quote_id,
    ))
    if existing:
        raise HTTPException(409, detail={"code": "FX_QUOTE_ALREADY_RECORDED"})
    row = OfferFXQuote(
        id=str(uuid.uuid4()), variant_id=variant.id,
        base_currency=payload.base_currency, quote_currency=payload.quote_currency,
        rate=payload.rate, provider=payload.provider, provider_quote_id=payload.provider_quote_id,
        rounding_rule=payload.rounding_rule, spread_bps=payload.spread_bps,
        observed_at=payload.observed_at, expires_at=payload.expires_at,
    )
    db.add(row)
    db.commit()
    return {
        "quote_id": row.id, "variant_id": variant.id,
        "base_currency": row.base_currency, "quote_currency": row.quote_currency,
        "rate": str(row.rate), "provider": row.provider,
        "provider_quote_id": row.provider_quote_id,
        "observed_at": row.observed_at.isoformat(), "expires_at": row.expires_at.isoformat(),
    }


@app.post("/internal/market-context/variants/{variant_id}/fulfillment-quotes", status_code=201)
def ingest_fulfillment_quote(
    variant_id: uuid.UUID,
    payload: FulfillmentQuoteIn,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Header(alias="X-Commerce-Market-Context-Token")] = None,
):
    _require_market_context_token(token)
    variant = _validate_quote_variant(db, str(variant_id))
    if not quote_is_current(payload.observed_at, payload.expires_at):
        raise HTTPException(422, detail={"code": "FULFILLMENT_QUOTE_NOT_CURRENT"})
    verify_fulfillment_quote(str(variant_id), payload.model_dump(mode="json"))
    existing = db.scalar(select(OfferFulfillmentQuote).where(
        OfferFulfillmentQuote.variant_id == variant.id,
        OfferFulfillmentQuote.provider == payload.provider,
        OfferFulfillmentQuote.provider_quote_id == payload.provider_quote_id,
    ))
    if existing:
        raise HTTPException(409, detail={"code": "FULFILLMENT_QUOTE_ALREADY_RECORDED"})
    row = OfferFulfillmentQuote(
        id=str(uuid.uuid4()), variant_id=variant.id,
        destination_country_code=payload.destination_country_code,
        destination_key=payload.destination_key.strip(), fulfillment_mode=payload.fulfillment_mode,
        amount_minor=payload.amount_minor, currency=payload.currency, status=payload.status,
        charge_basis=payload.charge_basis, distance_km=payload.distance_km, provider=payload.provider,
        provider_quote_id=payload.provider_quote_id, observed_at=payload.observed_at,
        expires_at=payload.expires_at,
        distance_precision_verified_at=now() if payload.distance_km is not None else None,
    )
    db.add(row)
    db.commit()
    return {"quote_id": row.id, "variant_id": variant.id, "destination_country_code": row.destination_country_code,
        "destination_key": row.destination_key, "fulfillment_mode": row.fulfillment_mode,
        "amount_minor": row.amount_minor, "currency": row.currency, "status": row.status,
        "charge_basis": row.charge_basis, "provider": row.provider, "observed_at": row.observed_at.isoformat(), "expires_at": row.expires_at.isoformat()}


@app.post("/internal/market-context/variants/{variant_id}/tax-quotes", status_code=201)
def ingest_tax_quote(
    variant_id: uuid.UUID,
    payload: TaxQuoteIn,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Header(alias="X-Commerce-Market-Context-Token")] = None,
):
    _require_market_context_token(token)
    variant = _validate_quote_variant(db, str(variant_id))
    if not quote_is_current(payload.observed_at, payload.expires_at):
        raise HTTPException(422, detail={"code": "TAX_QUOTE_NOT_CURRENT"})
    verify_tax_quote(str(variant_id), payload.model_dump(mode="json"))
    existing = db.scalar(select(OfferTaxQuote).where(
        OfferTaxQuote.variant_id == variant.id,
        OfferTaxQuote.provider == payload.provider,
        OfferTaxQuote.provider_quote_id == payload.provider_quote_id,
    ))
    if existing:
        raise HTTPException(409, detail={"code": "TAX_QUOTE_ALREADY_RECORDED"})
    row = OfferTaxQuote(
        id=str(uuid.uuid4()), variant_id=variant.id,
        destination_country_code=payload.destination_country_code,
        destination_key=payload.destination_key,
        jurisdiction=payload.jurisdiction.strip(), tax_category=payload.tax_category.strip(),
        basis=payload.basis, amount_minor=payload.amount_minor, currency=payload.currency,
        status=payload.status, authoritative=payload.authoritative, provider=payload.provider,
        provider_quote_id=payload.provider_quote_id, rule_version=payload.rule_version,
        observed_at=payload.observed_at, expires_at=payload.expires_at,
    )
    db.add(row)
    db.commit()
    return {"quote_id": row.id, "variant_id": variant.id, "destination_country_code": row.destination_country_code,
        "destination_key": row.destination_key, "jurisdiction": row.jurisdiction, "tax_category": row.tax_category, "basis": row.basis,
        "amount_minor": row.amount_minor, "currency": row.currency, "status": row.status,
        "authoritative": row.authoritative, "provider": row.provider,
        "observed_at": row.observed_at.isoformat(), "expires_at": row.expires_at.isoformat()}


@app.put("/internal/market-context/merchants/{merchant_id}/payment-capabilities")
def upsert_market_payment_capability(
    merchant_id: uuid.UUID,
    payload: PaymentCapabilityIn,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Header(alias="X-Commerce-Market-Context-Token")] = None,
):
    _require_market_context_token(token)
    merchant = db.get(Merchant, str(merchant_id))
    if merchant is None:
        raise HTTPException(404, detail={"code": "MERCHANT_NOT_FOUND"})
    market = db.scalar(select(MerchantOperatingMarket).where(
        MerchantOperatingMarket.merchant_id == merchant.id,
        MerchantOperatingMarket.market_country_code == payload.market_country_code,
    ))
    if market is None:
        raise HTTPException(404, detail={"code": "MERCHANT_MARKET_NOT_DECLARED"})
    if not quote_is_current(payload.observed_at, payload.expires_at):
        raise HTTPException(422, detail={"code": "PAYMENT_CAPABILITY_NOT_CURRENT"})
    verify_payment_capability(
        str(merchant_id),
        payload.market_country_code,
        payload.model_dump(mode="json"),
    )
    row = db.scalar(select(MarketPaymentCapability).where(
        MarketPaymentCapability.merchant_id == merchant.id,
        MarketPaymentCapability.market_country_code == payload.market_country_code,
        MarketPaymentCapability.provider == payload.provider,
    ))
    if row is None:
        row = MarketPaymentCapability(
            id=str(uuid.uuid4()), merchant_id=merchant.id,
            market_country_code=payload.market_country_code, provider=payload.provider,
            state=payload.state,
        )
        db.add(row)
    row.state = payload.state
    row.transaction_currencies = payload.transaction_currencies
    row.settlement_currencies = payload.settlement_currencies
    row.payment_methods = payload.payment_methods
    row.provider_reference = payload.provider_reference
    row.observed_at = payload.observed_at
    row.expires_at = payload.expires_at
    db.commit()
    return {"capability_id": row.id, "merchant_id": merchant.id, "market_country_code": row.market_country_code,
        "provider": row.provider, "state": row.state, "transaction_currencies": row.transaction_currencies,
        "settlement_currencies": row.settlement_currencies, "payment_methods": row.payment_methods,
        "observed_at": row.observed_at.isoformat(), "expires_at": row.expires_at.isoformat()}



@app.post("/merchant/listings", status_code=201)
def create_listing(payload: ListingIn, actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    merchant = approved_merchant(db, actor)
    product = CatalogClient().product(payload.catalog_product_id)
    if db.scalar(select(Listing).where(Listing.merchant_id == merchant.id, Listing.catalog_product_id == product["product_id"])):
        raise HTTPException(409, detail={"code": "LISTING_ALREADY_EXISTS"})
    listing = Listing(id=str(uuid.uuid4()), merchant_id=merchant.id, catalog_product_id=product["product_id"],
        product_name=str(product["name"])[:180], category=str(product.get("category") or "uncategorized")[:80],
        image_urls=trusted_catalog_image_urls(product), state="active")
    db.add(listing)
    db.commit()
    return {"listing_id": listing.id, "merchant_id": listing.merchant_id, "catalog_product_id": listing.catalog_product_id,
        "product_name": listing.product_name, "category": listing.category, "image_urls": [],  # public media remains withheld until privacy publication evidence is verified
        "status": listing.state}


@app.post("/merchant/listings/{listing_id}/variants", status_code=201)
def create_variant(listing_id: uuid.UUID, payload: VariantIn,
    actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    merchant = approved_merchant(db, actor)
    listing = db.get(Listing, str(listing_id))
    if not listing or listing.merchant_id != merchant.id:
        raise HTTPException(404, detail={"code": "LISTING_NOT_FOUND"})
    if listing.state != "active":
        raise HTTPException(409, detail={"code": "LISTING_NOT_ACTIVE"})
    require_canonical = (
        os.getenv("COMMERCE_ENVIRONMENT", "").strip().lower() == "production"
        or os.getenv("COMMERCE_REQUIRE_CANONICAL_VARIANT_ID", "false").strip().lower() == "true"
    )
    if require_canonical and not payload.canonical_variant_id:
        raise HTTPException(422, detail={"code": "CANONICAL_VARIANT_ID_REQUIRED"})
    if payload.canonical_variant_id:
        CatalogClient().variant(payload.canonical_variant_id, listing.catalog_product_id)
    observed_at = now()
    variant = Variant(id=str(uuid.uuid4()), listing_id=listing.id, sku=payload.sku, options=payload.options,
        price_minor=payload.price_minor, currency=payload.currency, on_hand=payload.initial_stock,
        reserved_qty=0, state="active", version=1, canonical_variant_id=payload.canonical_variant_id,
        updated_at=observed_at, observed_at=observed_at,
        source_price_minor=payload.source_price_minor, source_currency=payload.source_currency)
    db.add(variant)
    if payload.initial_stock:
        db.add(InventoryMovement(id=str(uuid.uuid4()), variant_id=variant.id,
            actor_user_id=actor.user_id, delta=payload.initial_stock, reason="initial_stock"))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "VARIANT_SKU_CONFLICT"}) from exc
    return {"variant_id": variant.id, "listing_id": listing.id, "sku": variant.sku, "options": variant.options,
        "price_minor": variant.price_minor, "currency": variant.currency,
        "source_price_minor": variant.source_price_minor, "source_currency": variant.source_currency,
        "on_hand": variant.on_hand, "reserved_qty": variant.reserved_qty,
        "available_stock": variant.on_hand - variant.reserved_qty,
        "canonical_variant_id": variant.canonical_variant_id, "observed_at": variant.observed_at.isoformat(),
        "version": variant.version}


@app.post("/merchant/variants/{variant_id}/inventory-adjustments")
def adjust_inventory(variant_id: uuid.UUID, payload: InventoryAdjustment,
    actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    if payload.quantity_delta == 0 or not payload.reason.strip():
        raise HTTPException(422, detail={"code": "INVALID_ADJUSTMENT"})
    merchant = approved_merchant(db, actor)
    variant = db.get(Variant, str(variant_id))
    listing = db.get(Listing, variant.listing_id) if variant else None
    if not variant or not listing or listing.merchant_id != merchant.id:
        raise HTTPException(404, detail={"code": "VARIANT_NOT_FOUND"})
    result = db.execute(update(Variant).where(Variant.id == variant.id,
        Variant.on_hand + payload.quantity_delta >= Variant.reserved_qty,
        Variant.on_hand + payload.quantity_delta >= 0).values(
        on_hand=Variant.on_hand + payload.quantity_delta, version=Variant.version + 1, updated_at=now(), observed_at=now()))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, detail={"code": "INVENTORY_BELOW_RESERVED_OR_NEGATIVE"})
    db.add(InventoryMovement(id=str(uuid.uuid4()), variant_id=variant.id, actor_user_id=actor.user_id,
        delta=payload.quantity_delta, reason=payload.reason.strip()))
    db.commit()
    db.refresh(variant)
    return {"variant_id": variant.id, "on_hand": variant.on_hand, "reserved_qty": variant.reserved_qty,
        "available_stock": variant.on_hand - variant.reserved_qty, "canonical_variant_id": variant.canonical_variant_id,
        "observed_at": variant.observed_at.isoformat() if variant.observed_at else None, "version": variant.version}



def _comparison_unavailable(code: str, **context: Any) -> dict[str, Any]:
    return {"status": "unavailable", "reason_code": code, "context": context, "comparison": None}


@app.post("/marketplace/compare", dependencies=[Depends(require_marketplace_read_token)])
def compare_offers(
    payload: OfferComparisonIn,
    db: Annotated[Session, Depends(get_db)],
):
    """Compare only exact same-variant offers with complete, fresh destination costs."""
    selected: list[dict[str, Any]] = []
    for variant_id in payload.variant_ids:
        joined = variant_triplet(db, variant_id)
        if not joined:
            return _comparison_unavailable("OFFER_NOT_FOUND", variant_id=variant_id)
        variant, listing, merchant = joined
        if variant.state != "active" or listing.state != "active" or merchant.state != "approved":
            return _comparison_unavailable("OFFER_NOT_ACTIVE", variant_id=variant.id)
        available = variant.on_hand - variant.reserved_qty
        if available <= 0:
            return _comparison_unavailable("OFFER_OUT_OF_STOCK", variant_id=variant.id)
        if not variant.canonical_variant_id:
            return _comparison_unavailable("CANONICAL_VARIANT_ID_MISSING", variant_id=variant.id)
        if not offer_is_fresh(variant.observed_at):
            return _comparison_unavailable("OFFER_OBSERVATION_STALE", variant_id=variant.id)
        market = _market_is_active(db, merchant.id, payload.destination_country_code)
        if market is None:
            return _comparison_unavailable("MERCHANT_NOT_ACTIVE_IN_DESTINATION_MARKET", variant_id=variant.id)

        fulfillment_rows = list(db.scalars(select(OfferFulfillmentQuote).where(
            OfferFulfillmentQuote.variant_id == variant.id,
            OfferFulfillmentQuote.destination_country_code == payload.destination_country_code,
            OfferFulfillmentQuote.destination_key == payload.destination_key,
            OfferFulfillmentQuote.fulfillment_mode == payload.fulfillment_mode,
            OfferFulfillmentQuote.distance_precision_verified_at.is_not(None),
        ).order_by(OfferFulfillmentQuote.observed_at.desc(), OfferFulfillmentQuote.id.desc()).limit(10)).all())
        fulfillment = next((q for q in fulfillment_rows if quote_is_current(q.observed_at, q.expires_at)), None)
        if fulfillment is None:
            return _comparison_unavailable("FULFILLMENT_QUOTE_MISSING_OR_STALE", variant_id=variant.id)
        if fulfillment.status != "confirmed" or fulfillment.amount_minor is None:
            return _comparison_unavailable("FULFILLMENT_QUOTE_NOT_CONFIRMED", variant_id=variant.id)
        if fulfillment.distance_km is None:
            return _comparison_unavailable("FULFILLMENT_DISTANCE_MISSING", variant_id=variant.id)
        if fulfillment.distance_km > payload.radius_km:
            return _comparison_unavailable("FULFILLMENT_QUOTE_OUTSIDE_RADIUS", variant_id=variant.id)

        tax_rows = list(db.scalars(select(OfferTaxQuote).where(
            OfferTaxQuote.variant_id == variant.id,
            OfferTaxQuote.destination_country_code == payload.destination_country_code,
            OfferTaxQuote.destination_key == payload.destination_key,
        ).order_by(OfferTaxQuote.observed_at.desc(), OfferTaxQuote.id.desc()).limit(10)).all())
        tax = next((q for q in tax_rows if quote_is_current(q.observed_at, q.expires_at)), None)
        if tax is None:
            return _comparison_unavailable("TAX_QUOTE_MISSING_OR_STALE", variant_id=variant.id)
        if tax.status != "confirmed" or not tax.authoritative or tax.amount_minor is None:
            return _comparison_unavailable("TAX_QUOTE_NOT_AUTHORITATIVE", variant_id=variant.id)

        payment = _market_payment_capability(
            db, merchant.id, payload.destination_country_code, payload.display_currency, payload.payment_method
        )
        if payment is None:
            return _comparison_unavailable("PAYMENT_PROVIDER_NOT_SUPPORTED_FOR_MARKET_OR_CURRENCY", variant_id=variant.id)

        item_display_minor, item_fx = _convert_minor_amount(
            db, variant_id=variant.id, amount_minor=variant.price_minor,
            source_currency=variant.currency, target_currency=payload.display_currency,
        )
        if item_display_minor is None:
            return _comparison_unavailable("ITEM_PRICE_FX_QUOTE_MISSING_OR_STALE", variant_id=variant.id)
        fulfillment_display_minor, fulfillment_fx = _convert_minor_amount(
            db, variant_id=variant.id, amount_minor=fulfillment.amount_minor,
            source_currency=fulfillment.currency, target_currency=payload.display_currency,
        )
        if fulfillment_display_minor is None:
            return _comparison_unavailable("FULFILLMENT_FX_QUOTE_MISSING_OR_STALE", variant_id=variant.id)
        tax_display_minor, tax_fx = _convert_minor_amount(
            db, variant_id=variant.id, amount_minor=tax.amount_minor,
            source_currency=tax.currency, target_currency=payload.display_currency,
        )
        if tax_display_minor is None:
            return _comparison_unavailable("TAX_FX_QUOTE_MISSING_OR_STALE", variant_id=variant.id)

        # Inclusive tax is already in the offer price; adding it again would double count.
        payable_tax_minor = 0 if tax.basis == "inclusive" else tax_display_minor
        total_minor = item_display_minor + fulfillment_display_minor + payable_tax_minor
        selected.append({
            "variant": variant,
            "listing": listing,
            "merchant": merchant,
            "available_stock": available,
            "market": market,
            "fulfillment": fulfillment,
            "tax": tax,
            "payment": payment,
            "item_display_minor": item_display_minor,
            "item_fx": item_fx,
            "fulfillment_display_minor": fulfillment_display_minor,
            "fulfillment_fx": fulfillment_fx,
            "tax_display_minor": tax_display_minor,
            "tax_fx": tax_fx,
            "payable_tax_minor": payable_tax_minor,
            "total_minor": total_minor,
        })

    if selected[0]["listing"].catalog_product_id != selected[1]["listing"].catalog_product_id:
        return _comparison_unavailable("CANONICAL_PRODUCT_MISMATCH")
    if selected[0]["variant"].canonical_variant_id != selected[1]["variant"].canonical_variant_id:
        return _comparison_unavailable("CANONICAL_VARIANT_MISMATCH")
    if selected[0]["tax"].basis != selected[1]["tax"].basis:
        return _comparison_unavailable("TAX_BASIS_MISMATCH")
    if selected[0]["tax"].tax_category != selected[1]["tax"].tax_category:
        return _comparison_unavailable("TAX_CATEGORY_MISMATCH")
    if selected[0]["tax"].jurisdiction != selected[1]["tax"].jurisdiction:
        return _comparison_unavailable("TAX_JURISDICTION_MISMATCH")
    if any(item["market"].market_country_code != payload.destination_country_code for item in selected):
        return _comparison_unavailable("DESTINATION_MARKET_MISMATCH")

    lines = []
    for item in selected:
        variant = item["variant"]
        listing = item["listing"]
        merchant = item["merchant"]
        lines.append({
            "variant_id": variant.id,
            "merchant_id": merchant.id,
            "merchant_name": merchant.display_name,
            "merchant_local_sku": variant.sku,
            "canonical_product_id": listing.catalog_product_id,
            "canonical_variant_id": variant.canonical_variant_id,
            "brand_home_country_code": merchant.brand_home_country_code,
            "legal_country_code": merchant.legal_country_code or merchant.country_code,
            "offer_price_minor": variant.price_minor,
            "offer_currency": variant.currency,
            "source_price_minor": variant.source_price_minor,
            "source_currency": variant.source_currency,
            "available_stock": item["available_stock"],
            "offer_observed_at": variant.observed_at.isoformat(),
            "item_display_price_minor": item["item_display_minor"],
            "fulfillment_mode": item["fulfillment"].fulfillment_mode,
            "fulfillment_charge_basis": item["fulfillment"].charge_basis,
            "fulfillment_charge_minor": item["fulfillment_display_minor"],
            "fulfillment_quote": {
                "quote_id": item["fulfillment"].id,
                "provider": item["fulfillment"].provider,
                "provider_quote_id": item["fulfillment"].provider_quote_id,
                "observed_at": item["fulfillment"].observed_at.isoformat(),
                "expires_at": item["fulfillment"].expires_at.isoformat(),
                "status": item["fulfillment"].status,
            },
            "tax": {
                "tax_category": item["tax"].tax_category,
                "basis": item["tax"].basis,
                "jurisdiction": item["tax"].jurisdiction,
                "destination_key": item["tax"].destination_key,
                "amount_minor": item["tax_display_minor"],
                "added_to_total_minor": item["payable_tax_minor"],
                "included_in_item_price": item["tax"].basis == "inclusive",
                "authoritative": item["tax"].authoritative,
                "provider": item["tax"].provider,
                "rule_version": item["tax"].rule_version,
                "observed_at": item["tax"].observed_at.isoformat(),
                "expires_at": item["tax"].expires_at.isoformat(),
            },
            "payment_provider": item["payment"].provider,
            "payment_methods": item["payment"].payment_methods,
            "fx_quotes": {
                "item": item["item_fx"],
                "fulfillment": item["fulfillment_fx"],
                "tax": item["tax_fx"],
            },
            "landed_total_minor": item["total_minor"],
        })
    ranked = sorted(lines, key=lambda item: (item["landed_total_minor"], item["merchant_id"], item["variant_id"]))
    cheapest = ranked[0]
    return {
        "status": "comparable",
        "display_currency": payload.display_currency,
        "currency_minor_units": _currency_minor_units(payload.display_currency),
        "destination_country_code": payload.destination_country_code,
        "destination_key": payload.destination_key,
        "fulfillment_mode": payload.fulfillment_mode,
        "radius_km": str(payload.radius_km),
        "canonical_variant_id": selected[0]["variant"].canonical_variant_id,
        "tax_basis": selected[0]["tax"].basis,
        "tax_category": selected[0]["tax"].tax_category,
        "cheapest_variant_id": cheapest["variant_id"],
        "comparison_semantics": "confirmed item price + selected destination fulfilment charge + authoritative tax where exclusive; inclusive tax is not double counted",
        "offers": ranked,
        "comparison_observed_at": now().isoformat(),
    }


@app.get("/marketplace/offers", dependencies=[Depends(require_marketplace_read_token)])
def list_offers(
    db: Annotated[Session, Depends(get_db)],
    q: str | None = Query(None, max_length=160),
    category: str | None = Query(None, max_length=80),
    currency: str | None = Query(None, min_length=3, max_length=3),
    market_country_code: str | None = Query(None, min_length=2, max_length=2),
    display_currency: str | None = Query(None, min_length=3, max_length=3),
    destination_key: str | None = Query(None, min_length=3, max_length=180),
    fulfillment_mode: Literal["shipping", "courier_delivery", "merchant_delivery", "collection", "local_transport"] | None = Query(None),
    radius_km: Decimal = Query(Decimal("30"), ge=Decimal("1"), le=Decimal("500")),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
):
    stmt = select(Variant, Listing, Merchant).join(Listing, Variant.listing_id == Listing.id).join(Merchant, Listing.merchant_id == Merchant.id).where(
        Variant.state == "active", Listing.state == "active", Merchant.state == "approved",
        Variant.on_hand > Variant.reserved_qty,
    )
    market_code = _valid_country(market_country_code) if market_country_code else None
    requested_display_currency = _valid_currency(display_currency) if display_currency else None
    if requested_display_currency and not market_code:
        raise HTTPException(422, detail={"code": "DISPLAY_CURRENCY_REQUIRES_MARKET"})
    if (destination_key is None) != (fulfillment_mode is None):
        raise HTTPException(422, detail={"code": "DESTINATION_AND_FULFILLMENT_MODE_REQUIRED_TOGETHER"})
    if destination_key is not None and not market_code:
        raise HTTPException(422, detail={"code": "DESTINATION_REQUIRES_MARKET"})
    if destination_key is not None:
        destination_key = destination_key.strip()
        current = now()
        stmt = stmt.where(select(OfferFulfillmentQuote.id).where(
            OfferFulfillmentQuote.variant_id == Variant.id,
            OfferFulfillmentQuote.destination_country_code == market_code,
            OfferFulfillmentQuote.destination_key == destination_key,
            OfferFulfillmentQuote.fulfillment_mode == fulfillment_mode,
            OfferFulfillmentQuote.status == "confirmed",
            OfferFulfillmentQuote.amount_minor.is_not(None),
            OfferFulfillmentQuote.distance_km.is_not(None),
            OfferFulfillmentQuote.distance_precision_verified_at.is_not(None),
            OfferFulfillmentQuote.distance_km <= radius_km,
            OfferFulfillmentQuote.observed_at >= current - timedelta(seconds=offer_max_age_seconds()),
            OfferFulfillmentQuote.observed_at <= current + timedelta(minutes=5),
            OfferFulfillmentQuote.expires_at > current,
        ).exists())
    if market_code:
        market_now = now()
        stmt = stmt.join(MerchantOperatingMarket, MerchantOperatingMarket.merchant_id == Merchant.id).where(
            MerchantOperatingMarket.market_country_code == market_code,
            MerchantOperatingMarket.state == "active",
            MerchantOperatingMarket.tax_provider.is_not(None),
            MerchantOperatingMarket.tax_provider_reference.is_not(None),
            MerchantOperatingMarket.fulfillment_provider.is_not(None),
            MerchantOperatingMarket.fulfillment_provider_reference.is_not(None),
            MerchantOperatingMarket.tax_capability_observed_at >= market_now - timedelta(seconds=offer_max_age_seconds()),
            MerchantOperatingMarket.tax_capability_observed_at <= market_now + timedelta(minutes=5),
            MerchantOperatingMarket.tax_capability_expires_at > market_now,
            MerchantOperatingMarket.fulfillment_capability_observed_at >= market_now - timedelta(seconds=offer_max_age_seconds()),
            MerchantOperatingMarket.fulfillment_capability_observed_at <= market_now + timedelta(minutes=5),
            MerchantOperatingMarket.fulfillment_capability_expires_at > market_now,
        ).where(select(MarketPaymentCapability.id).where(
            MarketPaymentCapability.merchant_id == Merchant.id,
            MarketPaymentCapability.market_country_code == market_code,
            MarketPaymentCapability.state == "active",
            MarketPaymentCapability.observed_at >= market_now - timedelta(seconds=offer_max_age_seconds()),
            MarketPaymentCapability.observed_at <= market_now + timedelta(minutes=5),
            MarketPaymentCapability.expires_at > market_now,
        ).exists())
    if q and q.strip():
        stmt = stmt.where(func.lower(Listing.product_name).like(f"%{q.strip().lower()}%"))
    if category:
        stmt = stmt.where(func.lower(Listing.category) == category.strip().lower())
    if currency:
        curr = _valid_currency(currency)
        stmt = stmt.where(Variant.currency == curr)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.execute(stmt.order_by(Listing.created_at.desc(), Variant.id).offset(offset).limit(limit)).all()
    items = []
    for variant, listing, merchant in rows:
        market = None
        if market_code:
            market = _market_is_active(db, merchant.id, market_code)
            if market is None:
                continue
        target_currency = requested_display_currency or (market.display_currency if market else None)
        fulfillment_quote = None
        if destination_key is not None:
            quote_rows = list(db.scalars(select(OfferFulfillmentQuote).where(
                OfferFulfillmentQuote.variant_id == variant.id,
                OfferFulfillmentQuote.destination_country_code == market_code,
                OfferFulfillmentQuote.destination_key == destination_key,
                OfferFulfillmentQuote.fulfillment_mode == fulfillment_mode,
                OfferFulfillmentQuote.status == "confirmed",
                OfferFulfillmentQuote.amount_minor.is_not(None),
                OfferFulfillmentQuote.distance_km.is_not(None),
                OfferFulfillmentQuote.distance_precision_verified_at.is_not(None),
                OfferFulfillmentQuote.distance_km <= radius_km,
            ).order_by(OfferFulfillmentQuote.observed_at.desc(), OfferFulfillmentQuote.id.desc()).limit(10)).all())
            fulfillment_quote = next((quote for quote in quote_rows if quote_is_current(quote.observed_at, quote.expires_at)), None)
            if fulfillment_quote is None:
                continue
        localized_minor = None
        localization_status = "not_requested"
        localization_fx = None
        transport_display_minor = None
        transport_fx = None
        transport_display_status = "not_requested"
        locale = None
        if fulfillment_quote is not None:
            transport_display_minor, transport_fx = _convert_minor_amount(
                db, variant_id=variant.id, amount_minor=fulfillment_quote.amount_minor,
                source_currency=fulfillment_quote.currency,
                target_currency=target_currency or fulfillment_quote.currency,
            )
            transport_display_status = "localized" if transport_display_minor is not None else "conversion_unavailable"
        if target_currency:
            locale = market.locale if market else None
            localized_minor, localization_fx = _convert_minor_amount(
                db, variant_id=variant.id, amount_minor=variant.price_minor,
                source_currency=variant.currency, target_currency=target_currency,
            )
            localization_status = "localized" if localized_minor is not None else "conversion_unavailable"
        items.append({
            "variant_id": variant.id,
            "listing_id": listing.id,
            "merchant_id": merchant.id,
            "merchant_name": merchant.display_name,
            "brand_home_country_code": merchant.brand_home_country_code,
            "legal_country_code": merchant.legal_country_code or merchant.country_code,
            "catalog_product_id": listing.catalog_product_id,
            "product_name": listing.product_name,
            "category": listing.category,
            "image_urls": listing.image_urls,
            "sku": variant.sku,
            "options": variant.options,
            "price_minor": variant.price_minor,
            "currency": variant.currency,
            "source_price_minor": variant.source_price_minor,
            "source_currency": variant.source_currency,
            "display_price_minor": localized_minor,
            "display_currency": target_currency,
            "display_locale": locale,
            "display_price_status": localization_status,
            "display_fx_quote": localization_fx,
            "market_country_code": market_code,
            "destination_key": destination_key,
            "fulfillment_mode": fulfillment_mode,
            "radius_km": str(radius_km) if destination_key is not None else None,
            "fulfillment_quote": ({
                "quote_id": fulfillment_quote.id,
                "provider": fulfillment_quote.provider,
                "provider_quote_id": fulfillment_quote.provider_quote_id,
                "amount_minor": fulfillment_quote.amount_minor,
                "currency": fulfillment_quote.currency,
                "charge_basis": fulfillment_quote.charge_basis,
                "display_amount_minor": transport_display_minor,
                "display_currency": target_currency or fulfillment_quote.currency,
                "display_conversion_status": transport_display_status,
                "display_fx_quote": transport_fx,
                "distance_km": str(fulfillment_quote.distance_km),
                "observed_at": fulfillment_quote.observed_at.isoformat(),
                "expires_at": fulfillment_quote.expires_at.isoformat(),
            } if fulfillment_quote else None),
            "available_stock": variant.on_hand - variant.reserved_qty,
            "canonical_variant_id": variant.canonical_variant_id,
            "observed_at": variant.observed_at.isoformat() if variant.observed_at else None,
            "is_fresh": offer_is_fresh(variant.observed_at),
            "comparison_eligible": bool(variant.canonical_variant_id and offer_is_fresh(variant.observed_at)),
        })
    return {
        "items": items, "total": total, "offset": offset, "limit": limit,
        "offer_max_age_seconds": offer_max_age_seconds(),
    }



@app.put("/saved-products/{catalog_product_id}", status_code=201)
def save_product(catalog_product_id: uuid.UUID, actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    pid = str(catalog_product_id)
    product = CatalogClient().product(pid)
    saved = db.scalar(select(SavedProduct).where(SavedProduct.user_id == actor.user_id, SavedProduct.catalog_product_id == pid))
    if saved is None:
        db.add(SavedProduct(id=str(uuid.uuid4()), user_id=actor.user_id, catalog_product_id=pid))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    # Saving a reference is not a CAL display authorization. Keep the
    # mutation response identifier-only; product names and offer details may
    # be returned only through a fresh, candidate-bound CAL SHOW surface.
    return {"catalog_product_id": pid, "saved": True}


@app.get("/saved-products")
def get_saved_products(actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    rows = list(db.scalars(select(SavedProduct).where(SavedProduct.user_id == actor.user_id).order_by(SavedProduct.created_at.desc())).all())
    return {"items": [{"catalog_product_id": r.catalog_product_id, "saved_at": r.created_at} for r in rows], "total": len(rows)}


@app.delete("/saved-products/{catalog_product_id}", status_code=204)
def delete_saved_product(catalog_product_id: uuid.UUID, actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    db.query(SavedProduct).filter(SavedProduct.user_id == actor.user_id, SavedProduct.catalog_product_id == str(catalog_product_id)).delete(synchronize_session=False)
    db.commit()


@app.get("/cart")
def get_cart(
    request: Request,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    cart = ensure_cart(db, actor.user_id)
    rows = db.execute(
        select(CartItem, Variant, Listing, Merchant)
        .join(Variant, CartItem.variant_id == Variant.id)
        .join(Listing, Variant.listing_id == Listing.id)
        .join(Merchant, Listing.merchant_id == Merchant.id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.id)
    ).all()
    if rows:
        _authorize_cart_rows(request, db, actor.user_id, cart, rows, "cart_view")
    return cart_json(db, cart)


@app.post("/cart/items", status_code=201)
def add_cart_item(
    payload: CartItemIn,
    request: Request,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    joined = variant_triplet(db, payload.variant_id)
    if not joined:
        raise HTTPException(404, detail={"code": "VARIANT_NOT_FOUND"})
    variant, listing, merchant = joined
    if variant.state != "active" or listing.state != "active" or merchant.state != "approved":
        raise HTTPException(409, detail={"code": "OFFER_UNAVAILABLE"})
    cart = ensure_cart(db, actor.user_id)
    cart_version = cart.version
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant.id))
    quantity = payload.quantity + (item.quantity if item else 0)
    if quantity > MAX_QTY:
        raise HTTPException(422, detail={"code": "CART_QUANTITY_LIMIT", "maximum": MAX_QTY})
    if variant.on_hand - variant.reserved_qty < quantity:
        raise HTTPException(409, detail={"code": "INSUFFICIENT_AVAILABLE_STOCK", "available_stock": variant.on_hand - variant.reserved_qty})
    authorization = _purchase_authorization_item((item, variant, listing, merchant), action="cart_add", quantity=quantity)
    receipts = _request_cal_purchase_receipts(request, actor.user_id, [authorization])
    audit = _cal_audit_from_receipt(receipts[0], cart_id=cart.id, cart_version=cart_version)
    if audit.decision != "SHOW" or receipts[0].get("may_display") is not True:
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_ADD_DENIED"})

    locked_cart = db.scalar(
        select(Cart).where(Cart.id == cart.id).with_for_update().execution_options(populate_existing=True)
    )
    current_item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant.id)
        .with_for_update().execution_options(populate_existing=True)
    )
    current_offer = variant_triplet(db, variant.id, for_update=True)
    if locked_cart is None or current_offer is None:
        audit.reason_code = "OFFER_REMOVED_AFTER_CAL"
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_OFFER_CHANGED_REAUTHORIZE"})
    current_variant, current_listing, current_merchant = current_offer
    current_quantity = payload.quantity + (current_item.quantity if current_item else 0)
    current_auth = _purchase_authorization_item(
        (current_item, current_variant, current_listing, current_merchant),
        action="cart_add",
        quantity=current_quantity,
    )
    if (
        locked_cart.version != cart_version
        or current_quantity != quantity
        or current_auth["offer_snapshot_sha256"] != authorization["offer_snapshot_sha256"]
    ):
        audit.reason_code = "OFFER_CHANGED_AFTER_CAL"
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_OFFER_CHANGED_REAUTHORIZE"})
    if (
        current_variant.state != "active" or current_listing.state != "active"
        or current_merchant.state != "approved"
        or current_quantity > MAX_QTY
        or current_variant.on_hand - current_variant.reserved_qty < current_quantity
    ):
        audit.reason_code = "OFFER_OR_STOCK_UNAVAILABLE_AFTER_CAL"
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "OFFER_OR_STOCK_CHANGED_AFTER_CAL"})
    db.add(audit)
    if current_item:
        current_item.quantity = current_quantity
    else:
        db.add(CartItem(id=str(uuid.uuid4()), cart_id=locked_cart.id, variant_id=current_variant.id, quantity=current_quantity))
    locked_cart.version, locked_cart.updated_at = locked_cart.version + 1, now()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "CART_CONFLICT_RETRY"}) from exc
    item_count = db.scalar(
        select(func.coalesce(func.sum(CartItem.quantity), 0)).where(CartItem.cart_id == locked_cart.id)
    ) or 0
    return {"cart_id": locked_cart.id, "version": locked_cart.version, "item_count": item_count,
            "updated": True, "cart_refresh_required": True}


@app.patch("/cart/items/{variant_id}")
def update_cart_item(
    variant_id: uuid.UUID,
    payload: QuantityIn,
    request: Request,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
):
    cart = ensure_cart(db, actor.user_id)
    cart_version = cart.version
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == str(variant_id)))
    if not item:
        raise HTTPException(404, detail={"code": "CART_ITEM_NOT_FOUND"})
    joined = variant_triplet(db, item.variant_id)
    if not joined:
        raise HTTPException(409, detail={"code": "CART_OFFER_UNAVAILABLE"})
    variant, listing, merchant = joined
    if variant.state != "active" or listing.state != "active" or merchant.state != "approved" or variant.on_hand - variant.reserved_qty < payload.quantity:
        raise HTTPException(409, detail={"code": "INSUFFICIENT_AVAILABLE_STOCK"})
    authorization = _purchase_authorization_item((item, variant, listing, merchant), action="cart_update", quantity=payload.quantity)
    receipts = _request_cal_purchase_receipts(request, actor.user_id, [authorization])
    audit = _cal_audit_from_receipt(receipts[0], cart_id=cart.id, cart_version=cart_version)
    if audit.decision != "SHOW" or receipts[0].get("may_display") is not True:
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_UPDATE_DENIED"})

    locked_cart = db.scalar(
        select(Cart).where(Cart.id == cart.id).with_for_update().execution_options(populate_existing=True)
    )
    current_item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == str(variant_id))
        .with_for_update().execution_options(populate_existing=True)
    )
    current_offer = variant_triplet(db, str(variant_id), for_update=True)
    if locked_cart is None or current_item is None or current_offer is None:
        audit.reason_code = "CART_LINE_REMOVED_AFTER_CAL"
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_OFFER_CHANGED_REAUTHORIZE"})
    current_variant, current_listing, current_merchant = current_offer
    current_auth = _purchase_authorization_item(
        (current_item, current_variant, current_listing, current_merchant),
        action="cart_update",
        quantity=payload.quantity,
    )
    if locked_cart.version != cart_version or current_auth["offer_snapshot_sha256"] != authorization["offer_snapshot_sha256"]:
        audit.reason_code = "OFFER_CHANGED_AFTER_CAL"
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CART_OFFER_CHANGED_REAUTHORIZE"})
    if (
        current_variant.state != "active" or current_listing.state != "active"
        or current_merchant.state != "approved"
        or current_variant.on_hand - current_variant.reserved_qty < payload.quantity
    ):
        audit.reason_code = "OFFER_OR_STOCK_UNAVAILABLE_AFTER_CAL"
        db.add(audit)
        db.commit()
        raise HTTPException(409, detail={"code": "OFFER_OR_STOCK_CHANGED_AFTER_CAL"})
    db.add(audit)
    current_item.quantity, locked_cart.version, locked_cart.updated_at = payload.quantity, locked_cart.version + 1, now()
    db.commit()
    return {"cart_id": locked_cart.id, "version": locked_cart.version, "quantity": current_item.quantity,
            "updated": True, "cart_refresh_required": True}


@app.delete("/cart/items/{variant_id}")
def remove_cart_item(variant_id: uuid.UUID, actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    cart = ensure_cart(db, actor.user_id)
    db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.variant_id == str(variant_id)).delete(synchronize_session=False)
    cart.version, cart.updated_at = cart.version + 1, now()
    db.commit()
    return {"cart_id": cart.id, "version": cart.version, "removed_variant_id": str(variant_id), "cart_refresh_required": True}


def _verify_checkout_personalization_consent(subject_id: str, consent_id: str | None, consent_version: str | None) -> str | None:
    """Resolve an optional, active personalization consent to its canonical receipt.

    Checkout is still available without personalization consent. If the user
    supplies a consent bundle, invalid or unavailable verification fails closed
    rather than recording an unverified learning signal.
    """
    if consent_id is None:
        if consent_version is not None:
            raise HTTPException(422, detail={"code": "CONSENT_VERSION_WITHOUT_CONSENT_ID"})
        return None
    base = os.getenv("IDENTITY_SERVICE_URL", "").strip().rstrip("/")
    token = os.getenv("IDENTITY_SERVICE_TOKEN", "").strip()
    parsed = urlsplit(base)
    if not base or len(token.encode("utf-8")) < 32 or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(503, detail={"code": "PERSONALIZATION_CONSENT_VERIFIER_NOT_CONFIGURED"})
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname.lower() in {"localhost", "127.0.0.1", "::1"}):
        raise HTTPException(503, detail={"code": "PERSONALIZATION_CONSENT_VERIFIER_MUST_USE_HTTPS"})
    try:
        response = httpx.post(
            f"{base}/internal/v1/consents/verify",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json={
                "subject_id": subject_id,
                "consent_id": consent_id,
                "required_scopes": ["personalization"],
                "consent_version": consent_version,
                "resource_id": None,
            },
            timeout=5.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(503, detail={"code": "PERSONALIZATION_CONSENT_VERIFIER_UNAVAILABLE"}) from exc
    if response.status_code in {403, 404}:
        raise HTTPException(403, detail={"code": "ACTIVE_PERSONALIZATION_CONSENT_REQUIRED"})
    if response.status_code == 401:
        raise HTTPException(503, detail={"code": "PERSONALIZATION_CONSENT_VERIFIER_AUTH_FAILED"})
    if response.status_code != 200:
        raise HTTPException(503, detail={"code": "PERSONALIZATION_CONSENT_VERIFICATION_FAILED"})
    try:
        evidence = response.json()
    except ValueError as exc:
        raise HTTPException(502, detail={"code": "INVALID_PERSONALIZATION_CONSENT_RESPONSE"}) from exc
    receipt_ids = evidence.get("receipt_ids") if isinstance(evidence, dict) else None
    granted_scopes = evidence.get("granted_scopes") if isinstance(evidence, dict) else None
    if (
        not isinstance(evidence, dict)
        or evidence.get("verified") is not True
        or evidence.get("active") is not True
        or evidence.get("subject_id") != subject_id
        or evidence.get("consent_id") != consent_id
        or evidence.get("resource_id") is not None
        or (consent_version is not None and evidence.get("consent_version") != consent_version)
        or not isinstance(granted_scopes, list)
        or "personalization" not in granted_scopes
        or not isinstance(receipt_ids, list)
        or len(receipt_ids) != 1
    ):
        raise HTTPException(403, detail={"code": "ACTIVE_PERSONALIZATION_CONSENT_REQUIRED"})
    receipt = next((item for item in receipt_ids if isinstance(item, str) and item.strip()), None)
    if receipt is None or len(receipt) > 128:
        raise HTTPException(502, detail={"code": "INVALID_PERSONALIZATION_CONSENT_RECEIPT"})
    return receipt


def _resolve_market_checkout_line(
    db: Session, variant: Variant, listing: Listing, merchant: Merchant,
    payload: CheckoutRequest, gateway: StripeGateway,
) -> dict[str, Any]:
    market = _market_is_active(db, merchant.id, payload.destination_country_code or "")
    if market is None:
        raise HTTPException(409, detail={"code": "MERCHANT_NOT_ACTIVE_IN_DESTINATION_MARKET", "merchant_id": merchant.id})
    if payload.destination_country_code not in gateway.countries:
        raise HTTPException(409, detail={"code": "PAYMENT_PROVIDER_DESTINATION_NOT_SUPPORTED"})
    payment = _market_payment_capability(
        db, merchant.id, payload.destination_country_code or "",
        payload.display_currency or "", payload.payment_method,
    )
    if (
        payment is None
        or payment.provider.strip().lower() != gateway.provider
        or not payment.settlement_currencies
    ):
        raise HTTPException(409, detail={"code": "PAYMENT_PROVIDER_NOT_READY_FOR_CHECKOUT_CURRENCY"})
    fulfillment_rows = list(db.scalars(select(OfferFulfillmentQuote).where(
        OfferFulfillmentQuote.variant_id == variant.id,
        OfferFulfillmentQuote.destination_country_code == payload.destination_country_code,
        OfferFulfillmentQuote.destination_key == payload.destination_key,
        OfferFulfillmentQuote.fulfillment_mode == payload.fulfillment_mode,
    ).order_by(OfferFulfillmentQuote.observed_at.desc(), OfferFulfillmentQuote.id.desc()).limit(10)).all())
    fulfillment = next((q for q in fulfillment_rows if quote_is_current(q.observed_at, q.expires_at)), None)
    if fulfillment is None or fulfillment.status != "confirmed" or fulfillment.amount_minor is None:
        raise HTTPException(409, detail={"code": "FULFILLMENT_QUOTE_MISSING_STALE_OR_UNCONFIRMED", "variant_id": variant.id})
    tax_rows = list(db.scalars(select(OfferTaxQuote).where(
        OfferTaxQuote.variant_id == variant.id,
        OfferTaxQuote.destination_country_code == payload.destination_country_code,
        OfferTaxQuote.destination_key == payload.destination_key,
    ).order_by(OfferTaxQuote.observed_at.desc(), OfferTaxQuote.id.desc()).limit(10)).all())
    tax = next((q for q in tax_rows if quote_is_current(q.observed_at, q.expires_at)), None)
    if tax is None or tax.status != "confirmed" or not tax.authoritative or tax.amount_minor is None:
        raise HTTPException(409, detail={"code": "AUTHORITATIVE_TAX_QUOTE_MISSING_STALE_OR_UNCONFIRMED", "variant_id": variant.id})
    item_minor, item_fx = _convert_minor_amount(
        db, variant_id=variant.id, amount_minor=variant.price_minor,
        source_currency=variant.currency, target_currency=payload.display_currency or "",
    )
    fulfillment_minor, fulfillment_fx = _convert_minor_amount(
        db, variant_id=variant.id, amount_minor=fulfillment.amount_minor,
        source_currency=fulfillment.currency, target_currency=payload.display_currency or "",
    )
    tax_minor, tax_fx = _convert_minor_amount(
        db, variant_id=variant.id, amount_minor=tax.amount_minor,
        source_currency=tax.currency, target_currency=payload.display_currency or "",
    )
    if item_minor is None:
        raise HTTPException(409, detail={"code": "ITEM_PRICE_FX_QUOTE_MISSING_OR_STALE", "variant_id": variant.id})
    if fulfillment_minor is None:
        raise HTTPException(409, detail={"code": "FULFILLMENT_FX_QUOTE_MISSING_OR_STALE", "variant_id": variant.id})
    if tax_minor is None:
        raise HTTPException(409, detail={"code": "TAX_FX_QUOTE_MISSING_OR_STALE", "variant_id": variant.id})
    return {
        "market": market, "payment": payment, "fulfillment": fulfillment, "tax": tax,
        "item_display_minor": item_minor, "item_fx": item_fx,
        "fulfillment_display_minor": fulfillment_minor, "fulfillment_fx": fulfillment_fx,
        "tax_display_minor": tax_minor, "tax_fx": tax_fx,
        "payable_tax_minor": 0 if tax.basis == "inclusive" else tax_minor,
    }


@app.post("/checkout", status_code=201)
def checkout(
    request: Request,
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    payload: CheckoutRequest | None = Body(default=None),
):
    gateway = StripeGateway()
    if not gateway.ready:
        raise HTTPException(503, detail={"code": "PAYMENT_PROVIDER_NOT_CONFIGURED"})
    tal_receipt_id = _verify_checkout_personalization_consent(
        actor.user_id,
        payload.personalization_consent_id if payload else None,
        payload.personalization_consent_version if payload else None,
    )
    market_context = payload if payload is not None and payload.market_aware else None
    context_hash = None
    if market_context is not None:
        context_hash = hashlib.sha256(json.dumps({
            "destination_country_code": market_context.destination_country_code,
            "destination_key": market_context.destination_key,
            "fulfillment_mode": market_context.fulfillment_mode,
            "display_currency": market_context.display_currency,
            "payment_method": market_context.payment_method,
            "personalization_consent_id": market_context.personalization_consent_id,
            "personalization_consent_version": market_context.personalization_consent_version,
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    existing = db.scalar(select(CommerceOrder).where(
        CommerceOrder.buyer_user_id == actor.user_id,
        CommerceOrder.idempotency_key == idempotency_key,
    ))
    if existing:
        if existing.tal_consent_receipt_id != tal_receipt_id:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_PERSONALIZATION_CONSENT"})
        if existing.checkout_context_hash != context_hash:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_CHECKOUT_CONTEXT"})
        existing_items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == existing.id)).all())
        existing_authorizations = list(db.scalars(select(CALPurchaseAudit).where(
            CALPurchaseAudit.order_id == existing.id,
            CALPurchaseAudit.action == "checkout",
            CALPurchaseAudit.decision == "SHOW",
        )).all())
        authorized_lines = {
            (item.catalog_product_id, item.variant_id, item.merchant_id): item
            for item in existing_authorizations
        }
        expected_lines = {
            (item.catalog_product_id, item.variant_id, item.merchant_id): item
            for item in existing_items
        }
        authorization_matches_snapshot = (
            bool(existing_items)
            and authorized_lines.keys() == expected_lines.keys()
            and len(existing_authorizations) == len(existing_items)
            and all(
                authorized_lines[key].quantity == order_item.quantity
                and authorized_lines[key].unit_price_minor == order_item.unit_price_minor
                and authorized_lines[key].currency == existing.currency
                for key, order_item in expected_lines.items()
            )
        )
        if not authorization_matches_snapshot:
            raise HTTPException(409, detail={"code": "EXISTING_ORDER_CAL_AUTHORIZATION_MISSING"})
        from app.shopify import prepare_checkout_inventory_reservations
        prepare_checkout_inventory_reservations(
            db, existing, allow_create=existing.payment_session_id is None,
        )
        return persist_stripe_session(db, existing.id, actor.email, gateway)

    cart = ensure_cart(db, actor.user_id)
    cart_version_snapshot = cart.version
    rows = db.execute(select(CartItem, Variant, Listing, Merchant)
        .join(Variant, CartItem.variant_id == Variant.id).join(Listing, Variant.listing_id == Listing.id)
        .join(Merchant, Listing.merchant_id == Merchant.id).where(CartItem.cart_id == cart.id)
        .order_by(CartItem.id).execution_options(populate_existing=True)).all()
    if not rows:
        raise HTTPException(409, detail={"code": "EMPTY_CART"})
    if len(rows) > 100 or any(ci.quantity < 1 or ci.quantity > MAX_QTY for ci, *_ in rows):
        raise HTTPException(422, detail={"code": "INVALID_CART_ITEMS"})
    if any(v.state != "active" or l.state != "active" or m.state != "approved" for _, v, l, m in rows):
        raise HTTPException(409, detail={"code": "CART_CONTAINS_UNAVAILABLE_OFFERS"})

    market_costs: dict[str, dict[str, Any]] = {}
    quote_snapshot: dict[str, Any] | None = None
    if market_context is None:
        for _, variant, _, merchant in rows:
            active_market = db.scalar(select(MerchantOperatingMarket.id).where(
                MerchantOperatingMarket.merchant_id == merchant.id,
                MerchantOperatingMarket.state == "active",
            ))
            if active_market:
                raise HTTPException(409, detail={"code": "MARKET_CHECKOUT_CONTEXT_REQUIRED"})
        currencies = {v.currency for _, v, _, _ in rows}
        if len(currencies) != 1:
            raise HTTPException(422, detail={"code": "MIXED_CURRENCY_CART"})
        currency = next(iter(currencies))
        item_subtotal = sum(v.price_minor * ci.quantity for ci, v, _, _ in rows)
        fulfillment_total = 0
        tax_total = 0
        total = item_subtotal
    else:
        if market_context.destination_country_code not in gateway.countries:
            raise HTTPException(409, detail={"code": "PAYMENT_PROVIDER_DESTINATION_NOT_SUPPORTED"})
        currency = market_context.display_currency or ""
        for _, variant, listing, merchant in rows:
            market_costs[variant.id] = _resolve_market_checkout_line(
                db, variant, listing, merchant, market_context, gateway,
            )
        item_subtotal = sum(market_costs[v.id]["item_display_minor"] * ci.quantity for ci, v, _, _ in rows)
        fulfillment_total = 0
        counted_fulfillment_quotes: dict[tuple[str, str, str], tuple[int, str, int]] = {}
        for ci, variant, _, merchant in rows:
            fulfillment_quote = market_costs[variant.id]["fulfillment"]
            display_amount = market_costs[variant.id]["fulfillment_display_minor"]
            if fulfillment_quote.charge_basis == "per_unit":
                fulfillment_total += display_amount * ci.quantity
            else:
                quote_key = (merchant.id, fulfillment_quote.provider, fulfillment_quote.provider_quote_id)
                quote_value = (fulfillment_quote.amount_minor, fulfillment_quote.currency, display_amount)
                previous = counted_fulfillment_quotes.get(quote_key)
                if previous is not None and previous != quote_value:
                    raise HTTPException(409, detail={"code": "FULFILLMENT_QUOTE_INCONSISTENT_FOR_CART"})
                if previous is None:
                    fulfillment_total += display_amount
                    counted_fulfillment_quotes[quote_key] = quote_value
        tax_total = sum(market_costs[v.id]["payable_tax_minor"] * ci.quantity for ci, v, _, _ in rows)
        total = item_subtotal + fulfillment_total + tax_total
        quote_snapshot = {
            "destination_country_code": market_context.destination_country_code,
            "destination_key": market_context.destination_key,
            "fulfillment_mode": market_context.fulfillment_mode,
            "display_currency": currency,
            "payment_method": market_context.payment_method,
            "items": [{
                "variant_id": v.id,
                "source_price_minor": v.price_minor,
                "source_currency": v.currency,
                "item_fx": market_costs[v.id]["item_fx"],
                "fulfillment": {
                    "quote_id": market_costs[v.id]["fulfillment"].id,
                    "charge_basis": market_costs[v.id]["fulfillment"].charge_basis,
                    "provider": market_costs[v.id]["fulfillment"].provider,
                    "provider_quote_id": market_costs[v.id]["fulfillment"].provider_quote_id,
                    "amount_minor": market_costs[v.id]["fulfillment"].amount_minor,
                    "currency": market_costs[v.id]["fulfillment"].currency,
                    "observed_at": market_costs[v.id]["fulfillment"].observed_at.isoformat(),
                    "expires_at": market_costs[v.id]["fulfillment"].expires_at.isoformat(),
                },
                "fulfillment_fx": market_costs[v.id]["fulfillment_fx"],
                "tax": {
                    "quote_id": market_costs[v.id]["tax"].id,
                    "provider": market_costs[v.id]["tax"].provider,
                    "provider_quote_id": market_costs[v.id]["tax"].provider_quote_id,
                    "amount_minor": market_costs[v.id]["tax"].amount_minor,
                    "currency": market_costs[v.id]["tax"].currency,
                    "basis": market_costs[v.id]["tax"].basis,
                    "authoritative": market_costs[v.id]["tax"].authoritative,
                    "jurisdiction": market_costs[v.id]["tax"].jurisdiction,
                    "tax_category": market_costs[v.id]["tax"].tax_category,
                    "rule_version": market_costs[v.id]["tax"].rule_version,
                    "observed_at": market_costs[v.id]["tax"].observed_at.isoformat(),
                    "expires_at": market_costs[v.id]["tax"].expires_at.isoformat(),
                },
                "tax_fx": market_costs[v.id]["tax_fx"],
                "payment_capability": {
                    "provider": market_costs[v.id]["payment"].provider,
                    "provider_reference": market_costs[v.id]["payment"].provider_reference,
                    "observed_at": market_costs[v.id]["payment"].observed_at.isoformat(),
                    "expires_at": market_costs[v.id]["payment"].expires_at.isoformat(),
                },
            } for _, v, _, _ in rows],
        }
    if total <= 0:
        raise HTTPException(422, detail={"code": "INVALID_ORDER_TOTAL"})
    expiry = now() + timedelta(minutes=RESERVATION_MINUTES)
    if market_context is not None:
        quote_expiries = [expiry]
        for cost in market_costs.values():
            quote_expiries.extend([
                _aware_utc(cost["fulfillment"].expires_at),
                _aware_utc(cost["tax"].expires_at),
                _aware_utc(cost["payment"].expires_at),
            ])
            for fx_meta in (cost["item_fx"], cost["fulfillment_fx"], cost["tax_fx"]):
                if fx_meta and fx_meta.get("expires_at"):
                    quote_expiries.append(_aware_utc(datetime.fromisoformat(fx_meta["expires_at"].replace("Z", "+00:00"))))
        expiry = min(_aware_utc(value) for value in quote_expiries)
        if expiry <= now():
            raise HTTPException(409, detail={"code": "MARKET_QUOTE_EXPIRED_BEFORE_CHECKOUT"})
    purchase_authorization_inputs = [
        _purchase_authorization_item(
            (cart_item, variant, listing, merchant),
            action="checkout",
            quantity=cart_item.quantity,
            market_context=market_context,
            cost=market_costs.get(variant.id),
        )
        for cart_item, variant, listing, merchant in rows
    ]
    # Release the read transaction before the external CAL round trip. The
    # service re-locks and revalidates the exact offer snapshots afterwards.
    db.commit()
    purchase_receipts = _request_cal_purchase_receipts(request, actor.user_id, purchase_authorization_inputs)
    purchase_audits = [
        _cal_audit_from_receipt(
            receipt,
            cart_id=cart.id,
            cart_version=cart_version_snapshot,
        )
        for receipt in purchase_receipts
    ]
    if any(audit.decision != "SHOW" or receipt.get("may_display") is not True
           for audit, receipt in zip(purchase_audits, purchase_receipts)):
        db.add_all(purchase_audits)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CHECKOUT_AUTHORIZATION_DENIED"})

    locked_cart = db.scalar(
        select(Cart).where(Cart.id == cart.id).with_for_update().execution_options(populate_existing=True)
    )
    locked_rows = db.execute(
        select(CartItem, Variant, Listing, Merchant)
        .join(Variant, CartItem.variant_id == Variant.id)
        .join(Listing, Variant.listing_id == Listing.id)
        .join(Merchant, Listing.merchant_id == Merchant.id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if locked_cart is None or locked_cart.version != cart_version_snapshot or len(locked_rows) != len(rows):
        for audit in purchase_audits:
            audit.reason_code = "CART_CHANGED_AFTER_CAL"
        db.add_all(purchase_audits)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CHECKOUT_OFFER_CHANGED_REAUTHORIZE"})

    locked_market_costs: dict[str, dict[str, Any]] = {}
    try:
        if market_context is not None:
            for _, variant, listing, merchant in locked_rows:
                locked_market_costs[variant.id] = _resolve_market_checkout_line(
                    db, variant, listing, merchant, market_context, gateway,
                )
    except HTTPException:
        for audit in purchase_audits:
            audit.reason_code = "MARKET_QUOTE_CHANGED_AFTER_CAL"
        db.add_all(purchase_audits)
        db.commit()
        raise

    expected_hashes = {item["variant_id"]: item["offer_snapshot_sha256"] for item in purchase_authorization_inputs}
    current_hashes = {
        variant.id: _purchase_authorization_item(
            (cart_item, variant, listing, merchant),
            action="checkout",
            quantity=cart_item.quantity,
            market_context=market_context,
            cost=locked_market_costs.get(variant.id),
        )["offer_snapshot_sha256"]
        for cart_item, variant, listing, merchant in locked_rows
    }
    if (
        set(expected_hashes) != set(current_hashes)
        or any(expected_hashes[key] != current_hashes[key] for key in expected_hashes)
        or any(audit.expires_at <= now() for audit in purchase_audits)
    ):
        for audit in purchase_audits:
            audit.reason_code = "OFFER_OR_RECEIPT_CHANGED_AFTER_CAL"
        db.add_all(purchase_audits)
        db.commit()
        raise HTTPException(409, detail={"code": "CAL_CHECKOUT_OFFER_CHANGED_REAUTHORIZE"})

    rows = locked_rows
    market_costs = locked_market_costs

    order = CommerceOrder(
        id=str(uuid.uuid4()), order_number=f"CV-{now():%Y%m%d}-{uuid.uuid4().hex[:10].upper()}",
        buyer_user_id=actor.user_id, state="pending_payment", payment_state="pending", currency=currency,
        subtotal_minor=item_subtotal, fulfillment_total_minor=fulfillment_total,
        tax_total_minor=tax_total, total_minor=total,
        destination_country_code=market_context.destination_country_code if market_context else None,
        destination_key=market_context.destination_key if market_context else None,
        fulfillment_mode=market_context.fulfillment_mode if market_context else None,
        checkout_context_hash=context_hash, tal_consent_receipt_id=tal_receipt_id, market_quote_snapshot=quote_snapshot,
        commission_minor=0, idempotency_key=idempotency_key, expires_at=expiry,
    )
    charged_fulfillment_quotes: set[tuple[str, str, str]] = set()
    try:
        for ci, v, listing, merchant in rows:
            changed = db.execute(update(Variant).where(Variant.id == v.id, Variant.state == "active",
                Variant.on_hand - Variant.reserved_qty >= ci.quantity).values(
                reserved_qty=Variant.reserved_qty + ci.quantity, version=Variant.version + 1, updated_at=now(), observed_at=now()))
            if changed.rowcount != 1:
                raise HTTPException(409, detail={"code": "INSUFFICIENT_AVAILABLE_STOCK", "variant_id": v.id})
            cost = market_costs.get(v.id)
            unit_price = cost["item_display_minor"] if cost else v.price_minor
            line = unit_price * ci.quantity
            commission = line * merchant.commission_bps // 10000
            order.commission_minor += commission
            db.add(OrderItem(
                id=str(uuid.uuid4()), order_id=order.id, merchant_id=merchant.id,
                variant_id=v.id, catalog_product_id=listing.catalog_product_id, product_name=listing.product_name,
                sku=v.sku, options=v.options, quantity=ci.quantity, unit_price_minor=unit_price,
                line_total_minor=line,
                source_unit_price_minor=v.price_minor if cost else None,
                source_currency=v.currency if cost else None,
                fx_quote_id=(cost["item_fx"]["quote_id"] if cost and cost["item_fx"] else None),
                commission_bps=merchant.commission_bps, commission_minor=commission,
            ))
            if cost:
                fulfillment = cost["fulfillment"]
                fulfillment_key = (merchant.id, fulfillment.provider, fulfillment.provider_quote_id)
                if fulfillment.charge_basis == "per_unit":
                    fulfillment_source = fulfillment.amount_minor * ci.quantity
                    fulfillment_amount = cost["fulfillment_display_minor"] * ci.quantity
                    should_add_fulfillment_charge = True
                else:
                    fulfillment_source = fulfillment.amount_minor
                    fulfillment_amount = cost["fulfillment_display_minor"]
                    should_add_fulfillment_charge = fulfillment_key not in charged_fulfillment_quotes
                if fulfillment_amount > 0 and should_add_fulfillment_charge:
                    db.add(OrderCharge(
                        id=str(uuid.uuid4()), order_id=order.id, merchant_id=merchant.id, variant_id=v.id,
                        charge_type="fulfilment", charge_basis=fulfillment.charge_basis,
                        description=f"{market_context.fulfillment_mode.replace('_', ' ').title()} – {merchant.display_name}",
                        amount_minor=fulfillment_amount, currency=currency,
                        source_amount_minor=fulfillment_source, source_currency=fulfillment.currency,
                        fx_quote_id=(cost["fulfillment_fx"]["quote_id"] if cost["fulfillment_fx"] else None),
                        provider=fulfillment.provider, provider_quote_id=fulfillment.provider_quote_id,
                        observed_at=fulfillment.observed_at, expires_at=fulfillment.expires_at,
                    ))
                if fulfillment.charge_basis == "per_quote":
                    charged_fulfillment_quotes.add(fulfillment_key)
                tax = cost["tax"]
                tax_source = tax.amount_minor * ci.quantity
                tax_amount = cost["payable_tax_minor"] * ci.quantity
                if tax_amount > 0:
                    db.add(OrderCharge(
                        id=str(uuid.uuid4()), order_id=order.id, merchant_id=merchant.id, variant_id=v.id,
                        charge_type="tax", charge_basis="per_unit", description=f"Tax – {merchant.display_name}",
                        amount_minor=tax_amount, currency=currency,
                        source_amount_minor=tax_source, source_currency=tax.currency,
                        fx_quote_id=(cost["tax_fx"]["quote_id"] if cost["tax_fx"] else None),
                        provider=tax.provider, provider_quote_id=tax.provider_quote_id,
                        observed_at=tax.observed_at, expires_at=tax.expires_at,
                    ))
            db.add(StockReservation(id=str(uuid.uuid4()), order_id=order.id, variant_id=v.id, quantity=ci.quantity,
                state="reserved", expires_at=expiry))
            db.add(InventoryMovement(id=str(uuid.uuid4()), variant_id=v.id, actor_user_id="system:checkout",
                delta=0, reason=f"reserve:{order.order_number}:qty={ci.quantity}"))
        db.add(order)
        db.flush()
        for audit in purchase_audits:
            audit.order_id = order.id
            audit.cart_id = cart.id
            audit.cart_version = cart.version
        db.add_all(purchase_audits)
        if order.tal_consent_receipt_id:
            checkout_event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"cirvanna:checkout-started:{order.id}"))
            order_lines = list(db.scalars(
                select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
            ).all())
            db.add(CommerceOutboxEvent(
                event_id=checkout_event_id,
                aggregate_type="commerce_order",
                aggregate_id=order.id,
                event_type="commerce.checkout.started",
                schema_version=1,
                payload={
                    "event_id": checkout_event_id,
                    "event_type": "commerce.checkout.started",
                    "schema_version": 1,
                    "occurred_at": now().isoformat(),
                    "order_id": order.id,
                    "buyer_user_id": order.buyer_user_id,
                    "personalization_consent_receipt_id": order.tal_consent_receipt_id,
                    "currency": order.currency,
                    "total_minor": order.total_minor if order.total_minor is not None else order.subtotal_minor,
                    "fulfillment_mode": order.fulfillment_mode,
                    "payment_method_family": "card",
                    "items": [{
                        "order_item_id": item.id,
                        "catalog_product_id": item.catalog_product_id,
                        "merchant_id": item.merchant_id,
                        "variant_id": item.variant_id,
                        "quantity": item.quantity,
                        "unit_price_minor": item.unit_price_minor,
                        "currency": order.currency,
                    } for item in order_lines],
                },
            ))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(select(CommerceOrder).where(
            CommerceOrder.buyer_user_id == actor.user_id,
            CommerceOrder.idempotency_key == idempotency_key,
        ))
        if existing:
            if existing.tal_consent_receipt_id != tal_receipt_id:
                raise HTTPException(409, detail={"code": "IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_PERSONALIZATION_CONSENT"})
            if existing.checkout_context_hash != context_hash:
                raise HTTPException(409, detail={"code": "IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_CHECKOUT_CONTEXT"})
            from app.shopify import prepare_checkout_inventory_reservations
            prepare_checkout_inventory_reservations(
                db, existing, allow_create=existing.payment_session_id is None,
            )
            return persist_stripe_session(db, existing.id, actor.email, gateway)
        raise HTTPException(409, detail={"code": "ORDER_CONFLICT_RETRY_SAME_IDEMPOTENCY_KEY"}) from exc
    # Shopify-backed seller stock must be reserved remotely before Stripe can
    # create a payable session. Local Commerce reservations alone are insufficient.
    from app.shopify import prepare_checkout_inventory_reservations
    prepare_checkout_inventory_reservations(db, order)
    return persist_stripe_session(db, order.id, actor.email, gateway)


@app.get("/orders")
def get_orders(actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)],
    offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    stmt = select(CommerceOrder).where(CommerceOrder.buyer_user_id == actor.user_id)
    total = int(db.scalar(select(func.count()).select_from(CommerceOrder).where(CommerceOrder.buyer_user_id == actor.user_id)) or 0)
    rows = list(db.scalars(stmt.order_by(CommerceOrder.created_at.desc()).offset(offset).limit(limit)).all())
    return {"items": [order_json(db, x, True) for x in rows], "total": total, "offset": offset, "limit": limit}


@app.get("/orders/{order_id}")
def get_order(order_id: uuid.UUID, actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    order = db.get(CommerceOrder, str(order_id))
    if not order or order.buyer_user_id != actor.user_id:
        raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND"})
    return order_json(db, order, True)


@app.get("/merchant/orders")
def merchant_orders(actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)],
    offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    merchant = approved_merchant(db, actor)
    order_ids = select(OrderItem.order_id).where(OrderItem.merchant_id == merchant.id).distinct()
    orders = list(db.scalars(select(CommerceOrder).where(CommerceOrder.id.in_(order_ids))
        .order_by(CommerceOrder.created_at.desc()).offset(offset).limit(limit)).all())
    result = []
    for order in orders:
        snapshot = order_json(db, order)
        merchant_items = [item for item in snapshot["items"] if item["merchant_id"] == merchant.id]
        # Marketplace-wide totals disclose other sellers' economics; return seller-scoped totals only.
        snapshot["items"] = merchant_items
        snapshot["subtotal_minor"] = sum(item["line_total_minor"] for item in merchant_items)
        snapshot["commission_minor"] = sum(item["commission_minor"] for item in merchant_items)
        snapshot["merchant_scope"] = True
        snapshot["fulfillment_ready"] = order.fulfillment_state == "ready" and order.state == "paid" and order.refund_state == "none"
        result.append(snapshot)
    return {"items": result, "offset": offset, "limit": limit}


@app.post("/webhooks/stripe")
async def stripe_webhook(request: Request, db: Annotated[Session, Depends(get_db)],
    signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None):
    raw = await request.body()
    if not signature:
        raise HTTPException(400, detail={"code": "PAYMENT_SIGNATURE_REQUIRED"})
    verify_stripe_signature(raw, signature, os.getenv("STRIPE_WEBHOOK_SECRET", ""))
    try:
        event = json.loads(raw)
        event_id, event_type, obj = event["id"], event["type"], event["data"]["object"]
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(400, detail={"code": "INVALID_PAYMENT_EVENT"}) from exc
    if not isinstance(event_id, str) or not event_id or not isinstance(event_type, str):
        raise HTTPException(400, detail={"code": "INVALID_PAYMENT_EVENT"})
    if db.get(PaymentWebhookEvent, event_id) is not None:
        return {"received": True, "duplicate": True}
    if event_type in {"refund.created", "refund.updated"}:
        metadata = obj.get("metadata") or {}
        compensation_key = metadata.get("compensation_key")
        provider_refund_id = obj.get("id")
        payment_intent = obj.get("payment_intent")
        if isinstance(payment_intent, dict):
            payment_intent = payment_intent.get("id")
        if compensation_key:
            attempt = db.scalar(select(StripeRefundAttempt).where(
                StripeRefundAttempt.idempotency_key == str(compensation_key),
            ).with_for_update())
            if (attempt is None or payment_intent != attempt.payment_intent_id or not provider_refund_id
                or str(metadata.get("commerce_order_id", "")) != (attempt.order_id if attempt else "")):
                raise HTTPException(409, detail={"code": "REFUND_ATTEMPT_MISMATCH"})
            try:
                refund_amount = int(obj.get("amount", -1))
            except (TypeError, ValueError) as exc:
                raise HTTPException(400, detail={"code": "INVALID_REFUND_AMOUNT"}) from exc
            if refund_amount != attempt.amount_minor or str(obj.get("currency", "")).upper() != attempt.currency:
                raise HTTPException(400, detail={"code": "REFUND_ATTEMPT_AMOUNT_MISMATCH"})
            attempt.provider_refund_id = str(provider_refund_id)
            status = str(obj.get("status", "")).lower()
            if status == "succeeded":
                if attempt.state != "confirmed":
                    attempt.state = "confirmed"
                    attempt.confirmed_at = now()
                    attempt.last_error = None
                    order = db.get(CommerceOrder, attempt.order_id)
                    if order is None:
                        raise HTTPException(409, detail={"code": "REFUND_ORDER_NOT_FOUND"})
                    order.amount_refunded_minor = max(order.amount_refunded_minor, attempt.amount_minor)
                    order.refund_state = "refunded"
                    order.payment_state = "refunded"
                    order.fulfillment_state = "refunded"
                    order.updated_at = now()
                    refund_event_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                        f"cirvanna:order-refund:{order.id}:{attempt.amount_minor}"))
                    if db.get(CommerceOutboxEvent, refund_event_id) is None:
                        db.add(CommerceOutboxEvent(
                            event_id=refund_event_id, aggregate_type="stripe_event", aggregate_id=refund_event_id,
                            event_type="commerce.order.refund.updated", schema_version=1,
                            payload={
                                "event_id": refund_event_id, "provider_event_id": event_id,
                                "event_type": "commerce.order.refund.updated", "schema_version": 1,
                                "ownership_authority": "verified_stripe_refund_event",
                                "order_id": order.id, "buyer_user_id": order.buyer_user_id,
                                "payment_intent_id": attempt.payment_intent_id,
                                "refund_id": str(provider_refund_id), "currency": order.currency,
                                "order_total_minor": attempt.amount_minor,
                                "merchandise_subtotal_minor": order.subtotal_minor,
                                "amount_refunded_minor": attempt.amount_minor, "refund_state": "refunded",
                                "refunded_at": now().isoformat(), "physical_return_confirmed": False,
                                "ownership_effect": "financial_status_only",
                            },
                        ))
            elif status in {"failed", "canceled"} and attempt.state != "confirmed":
                attempt.state = "failed"
                attempt.last_error = (str(obj.get("failure_reason") or status))[:300]
                order = db.get(CommerceOrder, attempt.order_id)
                if order:
                    order.fulfillment_state = "manual_review"
                    order.updated_at = now()
                    alert_type = "commerce.payment.refund.manual_review"
                    alert_exists = db.scalar(select(CommerceOutboxEvent.event_id).where(
                        CommerceOutboxEvent.aggregate_type == "stripe_refund_attempt",
                        CommerceOutboxEvent.aggregate_id == attempt.id,
                        CommerceOutboxEvent.event_type == alert_type,
                    ))
                    if not alert_exists:
                        alert_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"cirvanna:{alert_type}:{attempt.id}"))
                        db.add(CommerceOutboxEvent(
                            event_id=alert_id, aggregate_type="stripe_refund_attempt", aggregate_id=attempt.id,
                            event_type=alert_type, schema_version=1,
                            payload={"event_id": alert_id, "event_type": alert_type, "schema_version": 1,
                                "order_id": order.id, "refund_attempt_id": attempt.id,
                                "reason_code": "STRIPE_REFUND_FAILED", "action_required": "operator_review",
                                "fulfillment_blocked": True},
                        ))
            elif attempt.state not in {"confirmed", "failed", "manual_review"}:
                attempt.state = "provider_pending"
            attempt.updated_at = now()
    if event_type == "charge.refunded":
        payment_intent = obj.get("payment_intent")
        if isinstance(payment_intent, dict):
            payment_intent = payment_intent.get("id")
        if not isinstance(payment_intent, str) or not payment_intent.strip():
            raise HTTPException(400, detail={"code": "REFUND_PAYMENT_INTENT_MISSING"})
        order = db.scalar(
            select(CommerceOrder).where(
                CommerceOrder.payment_intent_id == payment_intent.strip()
            ).with_for_update()
        )
        if order is None or order.state != "paid":
            raise HTTPException(409, detail={"code": "REFUND_ORDER_NOT_FOUND_OR_NOT_PAID"})
        try:
            charge_amount = int(obj.get("amount", -1))
            amount_refunded = int(obj.get("amount_refunded", -1))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, detail={"code": "INVALID_REFUND_AMOUNT"}) from exc
        charge_currency = str(obj.get("currency", "")).upper()
        expected_charge_minor = order.total_minor if order.total_minor is not None else order.subtotal_minor
        if (
            charge_amount != expected_charge_minor
            or charge_currency != order.currency
            or amount_refunded < 0
            or amount_refunded > expected_charge_minor
            or not obj.get("id")
        ):
            raise HTTPException(400, detail={"code": "REFUND_AMOUNT_OR_CURRENCY_MISMATCH"})
        # Stripe reports a cumulative charge-level refund amount. Only monotonic
        # increases update the order snapshot or emit a downstream event.
        if amount_refunded > order.amount_refunded_minor:
            refund_state = "refunded" if amount_refunded == charge_amount else "partial_refund"
            order.amount_refunded_minor = amount_refunded
            order.refund_state = refund_state
            order.payment_state = refund_state
            order.updated_at = now()
            refund_event_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                f"cirvanna:order-refund:{order.id}:{amount_refunded}"))
            if db.get(CommerceOutboxEvent, refund_event_id) is None:
                db.add(CommerceOutboxEvent(
                    event_id=refund_event_id,
                    aggregate_type="stripe_event",
                    aggregate_id=refund_event_id,
                    event_type="commerce.order.refund.updated",
                    schema_version=1,
                    payload={
                        "event_id": refund_event_id,
                        "provider_event_id": event_id,
                        "event_type": "commerce.order.refund.updated",
                        "schema_version": 1,
                        "ownership_authority": "verified_stripe_charge_refund",
                        "order_id": order.id,
                        "buyer_user_id": order.buyer_user_id,
                        "payment_intent_id": payment_intent,
                        "charge_id": str(obj["id"]),
                        "currency": order.currency,
                        "order_total_minor": expected_charge_minor,
                        "merchandise_subtotal_minor": order.subtotal_minor,
                        "amount_refunded_minor": amount_refunded,
                        "refund_state": refund_state,
                        "refunded_at": now().isoformat(),
                        "physical_return_confirmed": False,
                        "ownership_effect": "financial_status_only",
                    },
                ))
    handled = {"checkout.session.completed", "checkout.session.async_payment_succeeded",
        "checkout.session.expired", "checkout.session.async_payment_failed"}
    if event_type in handled:
        order_id = (obj.get("metadata") or {}).get("order_id")
        if not order_id:
            raise HTTPException(400, detail={"code": "ORDER_REFERENCE_MISSING"})
        order = db.scalar(select(CommerceOrder).where(CommerceOrder.id == str(order_id)).with_for_update())
        if not order or not order.payment_session_id or obj.get("id") != order.payment_session_id:
            raise HTTPException(409, detail={"code": "PAYMENT_SESSION_MISMATCH"})
        if event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
            if obj.get("payment_status") == "paid":
                payment_intent = obj.get("payment_intent")
                if isinstance(payment_intent, dict):
                    payment_intent = payment_intent.get("id")
                if not isinstance(payment_intent, str) or not payment_intent.strip():
                    raise HTTPException(400, detail={"code": "PAYMENT_INTENT_REQUIRED_FOR_REFUND_RECONCILIATION"})
                settle_paid(
                    db, order, int(obj.get("amount_total", -1)), str(obj.get("currency", "")),
                    payment_intent_id=payment_intent,
                )
        elif event_type == "checkout.session.expired" and order.state == "pending_payment":
            release_reservations(db, order, "expired")
            from app.shopify import release_shopify_checkout_reservations
            release_shopify_checkout_reservations(db, order)
        elif event_type == "checkout.session.async_payment_failed" and order.state == "pending_payment":
            release_reservations(db, order, "payment_failed")
            from app.shopify import release_shopify_checkout_reservations
            release_shopify_checkout_reservations(db, order)
    db.add(PaymentWebhookEvent(event_id=event_id, event_type=event_type))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"received": True, "duplicate": True}
    return {"received": True, "duplicate": False}


@app.post("/internal/expire-reservations")
def expire_reservations(db: Annotated[Session, Depends(get_db)],
    cron_token: Annotated[str | None, Header(alias="X-Commerce-Cron-Token")] = None):
    expected = os.getenv("COMMERCE_CRON_TOKEN", "")
    if not expected or not cron_token or not hmac.compare_digest(expected, cron_token):
        raise HTTPException(401, detail={"code": "CRON_AUTH_FAILED"})
    gateway = StripeGateway()
    if not gateway.ready:
        raise HTTPException(503, detail={"code": "PAYMENT_PROVIDER_NOT_CONFIGURED"})
    orders = list(db.scalars(select(CommerceOrder).where(CommerceOrder.state == "pending_payment",
        CommerceOrder.expires_at <= now(), CommerceOrder.payment_session_id.is_not(None)).limit(100)).all())
    expired = 0
    for found in orders:
        # Do not release stock on timeouts or unknown provider state. Stripe must
        # confirm the session actually expired before reservations can be released.
        if gateway.expire_session(found.payment_session_id or ""):
            order = db.scalar(select(CommerceOrder).where(CommerceOrder.id == found.id).with_for_update())
            if order and order.state == "pending_payment":
                release_reservations(db, order, "expired")
                db.commit()
                from app.shopify import release_shopify_checkout_reservations
                release_shopify_checkout_reservations(db, order)
                expired += 1
    return {"expired_reservations": expired, "examined_orders": len(orders)}


@app.get("/admin/inventory/audit")
def inventory_audit(actor: Annotated[Actor, Depends(require_actor)], db: Annotated[Session, Depends(get_db)]):
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    bad = list(db.scalars(select(Variant).where(
        (Variant.on_hand < 0) | (Variant.reserved_qty < 0) | (Variant.reserved_qty > Variant.on_hand))).all())
    return {"ok": not bad, "violations": [{"variant_id": v.id, "on_hand": v.on_hand,
        "reserved_qty": v.reserved_qty, "version": v.version} for v in bad]}




@app.post("/internal/outbox/claim", dependencies=[Depends(require_sync_token)], tags=["internal event delivery"])
def claim_outbox_events(payload: OutboxClaimIn) -> dict[str, object]:
    """Lease pending outbox events for the authenticated Sync worker."""
    current = now()
    try:
        with SessionLocal() as db, db.begin():
            events = list(db.scalars(select(CommerceOutboxEvent).where(
                CommerceOutboxEvent.delivered_at.is_(None),
                CommerceOutboxEvent.dead_letter_at.is_(None),
                CommerceOutboxEvent.next_attempt_at <= current,
                CommerceOutboxEvent.event_type.in_(SYNC_OUTBOX_EVENT_TYPES),
                (CommerceOutboxEvent.lease_until.is_(None) | (CommerceOutboxEvent.lease_until < current)),
            ).order_by(CommerceOutboxEvent.created_at, CommerceOutboxEvent.event_id)
              .with_for_update(skip_locked=True).limit(payload.limit)).all())
            for event in events:
                event.attempts += 1
                event.lease_owner = payload.worker_id.strip()
                event.lease_until = current + timedelta(seconds=90)
            db.flush()
            return {"worker_id": payload.worker_id.strip(), "events": [{
                "event_id": event.event_id, "event_type": event.event_type,
                "schema_version": event.schema_version, "payload": event.payload,
                "attempt": event.attempts, "lease_until": event.lease_until.isoformat(),
            } for event in events]}
    except Exception as exc:
        raise HTTPException(503, detail={"code": "COMMERCE_OUTBOX_CLAIM_FAILED"}) from exc


@app.post("/internal/outbox/{event_id}/ack", dependencies=[Depends(require_sync_token)], tags=["internal event delivery"])
def acknowledge_outbox_event(event_id: str, payload: OutboxLeaseIn) -> dict[str, object]:
    current = now()
    with SessionLocal() as db, db.begin():
        event = db.scalar(select(CommerceOutboxEvent).where(
            CommerceOutboxEvent.event_id == event_id).with_for_update())
        if event is None:
            raise HTTPException(404, detail={"code": "COMMERCE_OUTBOX_EVENT_NOT_FOUND"})
        if event.delivered_at is not None:
            return {"status": "already_delivered", "event_id": event_id}
        lease_until = event.lease_until
        if lease_until is not None and lease_until.tzinfo is None:
            lease_until = lease_until.replace(tzinfo=timezone.utc)
        if event.lease_owner != payload.worker_id.strip() or lease_until is None or lease_until < current:
            raise HTTPException(409, detail={"code": "COMMERCE_OUTBOX_LEASE_LOST"})
        event.delivered_at = current
        event.lease_owner = None
        event.lease_until = None
        event.last_error = None
        return {"status": "delivered", "event_id": event_id}


@app.post("/internal/outbox/{event_id}/fail", dependencies=[Depends(require_sync_token)], tags=["internal event delivery"])
def fail_outbox_event(event_id: str, payload: OutboxFailureIn) -> dict[str, object]:
    current = now()
    with SessionLocal() as db, db.begin():
        event = db.scalar(select(CommerceOutboxEvent).where(
            CommerceOutboxEvent.event_id == event_id).with_for_update())
        if event is None:
            raise HTTPException(404, detail={"code": "COMMERCE_OUTBOX_EVENT_NOT_FOUND"})
        if event.delivered_at is not None:
            return {"status": "already_delivered", "event_id": event_id}
        lease_until = event.lease_until
        if lease_until is not None and lease_until.tzinfo is None:
            lease_until = lease_until.replace(tzinfo=timezone.utc)
        if event.lease_owner != payload.worker_id.strip() or lease_until is None or lease_until < current:
            raise HTTPException(409, detail={"code": "COMMERCE_OUTBOX_LEASE_LOST"})
        event.last_error = payload.error_code.strip()[:500]
        event.lease_owner = None
        event.lease_until = None
        if event.attempts >= 8:
            event.dead_letter_at = current
            return {"status": "dead_lettered", "event_id": event_id, "attempts": event.attempts}
        delay = min(15 * (2 ** max(event.attempts - 1, 0)), 900)
        event.next_attempt_at = current + timedelta(seconds=delay)
        return {"status": "retry_scheduled", "event_id": event_id, "retry_after_seconds": delay}

MANUAL_REVIEW_EVENT_TYPES = {
    "commerce.shopify.compensation.manual_review",
    "commerce.payment.refund.manual_review",
}

SYNC_OUTBOX_EVENT_TYPES = {
    "commerce.checkout.started",
    "commerce.order.paid",
    "commerce.order.refund.updated",
    *MANUAL_REVIEW_EVENT_TYPES,
}


@app.get("/admin/operations/alerts", tags=["operations"])
def list_operations_alerts(
    actor: Annotated[Actor, Depends(require_actor)],
    limit: int = Query(50, ge=1, le=200),
    after_created_at: datetime | None = Query(None),
    after_event_id: str | None = Query(None, min_length=36, max_length=36),
) -> dict[str, object]:
    """Admin inbox with stable keyset pagination; webhook delivery is not human acknowledgment."""
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    if (after_created_at is None) != (after_event_id is None):
        raise HTTPException(422, detail={"code": "OPERATIONS_ALERT_CURSOR_INCOMPLETE"})
    if after_created_at is not None:
        if after_created_at.tzinfo is None:
            raise HTTPException(422, detail={"code": "OPERATIONS_ALERT_CURSOR_TIMEZONE_REQUIRED"})
        try:
            after_event_id = str(uuid.UUID(after_event_id or ""))
        except ValueError as exc:
            raise HTTPException(422, detail={"code": "OPERATIONS_ALERT_CURSOR_INVALID"}) from exc
        after_created_at = after_created_at.astimezone(timezone.utc)
    try:
        with SessionLocal() as db:
            pending_query = (
                select(CommerceOutboxEvent)
                .outerjoin(
                    CommerceManualReviewAcknowledgement,
                    CommerceManualReviewAcknowledgement.event_id == CommerceOutboxEvent.event_id,
                )
                .where(
                    CommerceOutboxEvent.event_type.in_(MANUAL_REVIEW_EVENT_TYPES),
                    CommerceManualReviewAcknowledgement.event_id.is_(None),
                )
            )
            total = int(db.scalar(
                select(func.count()).select_from(pending_query.subquery())
            ) or 0)
            page_query = pending_query
            if after_created_at is not None and after_event_id is not None:
                page_query = page_query.where(or_(
                    CommerceOutboxEvent.created_at > after_created_at,
                    and_(
                        CommerceOutboxEvent.created_at == after_created_at,
                        CommerceOutboxEvent.event_id > after_event_id,
                    ),
                ))
            rows = list(db.scalars(
                page_query
                .order_by(CommerceOutboxEvent.created_at, CommerceOutboxEvent.event_id)
                .limit(limit + 1)
            ).all())
            has_more = len(rows) > limit
            page_rows = rows[:limit]
            items = []
            for row in page_rows:
                payload = row.payload if isinstance(row.payload, dict) else {}
                delivery_state = (
                    "delivered" if row.delivered_at is not None
                    else "dead_lettered" if row.dead_letter_at is not None
                    else "pending"
                )
                items.append({
                    "event_id": row.event_id,
                    "event_type": row.event_type,
                    "created_at": row.created_at.isoformat(),
                    "delivery_state": delivery_state,
                    "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
                    "attempts": row.attempts,
                    "dead_lettered": row.dead_letter_at is not None,
                    "order_id": payload.get("order_id"),
                    "merchant_id": payload.get("merchant_id"),
                    "case_id": payload.get("case_id"),
                    "refund_attempt_id": payload.get("refund_attempt_id"),
                    "reason_code": payload.get("reason_code"),
                    "action_required": payload.get("action_required", "operator_review"),
                    "fulfillment_blocked": payload.get("fulfillment_blocked", True),
                })
            last = page_rows[-1] if page_rows else None
            next_cursor = (
                {"created_at": _aware_utc(last.created_at).isoformat(), "event_id": last.event_id}
                if has_more and last is not None else None
            )
            return {
                "items": items,
                "count": len(items),
                "total": total,
                "limit": limit,
                "has_more": has_more,
                "next_cursor": next_cursor,
                "requires_operator_action": total > 0,
            }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, detail={"code": "OPERATIONS_ALERTS_UNAVAILABLE"}) from exc

@app.post("/admin/operations/alerts/{event_id}/acknowledge", tags=["operations"])
def acknowledge_operations_alert(
    event_id: str,
    payload: ManualReviewAckIn,
    actor: Annotated[Actor, Depends(require_actor)],
) -> dict[str, object]:
    """Record that an admin has seen/escalated an alert; never resolves the underlying case."""
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    try:
        with SessionLocal() as db, db.begin():
            event = db.scalar(select(CommerceOutboxEvent).where(
                CommerceOutboxEvent.event_id == event_id,
                CommerceOutboxEvent.event_type.in_(MANUAL_REVIEW_EVENT_TYPES),
            ).with_for_update())
            if event is None:
                raise HTTPException(404, detail={"code": "OPERATIONS_ALERT_NOT_FOUND"})
            existing = db.get(CommerceManualReviewAcknowledgement, event_id)
            if existing is not None:
                return {
                    "status": "already_acknowledged",
                    "event_id": event_id,
                    "action": existing.action,
                    "acknowledged_at": existing.acknowledged_at.isoformat(),
                }
            acknowledgement = CommerceManualReviewAcknowledgement(
                event_id=event_id,
                operator_user_id=actor.user_id,
                action=payload.action,
                operator_note=payload.operator_note,
            )
            db.add(acknowledgement)
            db.flush()
            return {
                "status": "acknowledged",
                "event_id": event_id,
                "action": acknowledgement.action,
                "acknowledged_at": acknowledgement.acknowledged_at.isoformat(),
            }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, detail={"code": "OPERATIONS_ALERT_ACK_UNAVAILABLE"}) from exc


# Merchant governance audit and seller-scoped listing read models.
class MerchantDecisionAudit(Base):
    """Append-only record of each administrator-controlled merchant decision."""
    __tablename__ = "commerce_merchant_decision_audit"
    __table_args__ = (
        Index("ix_commerce_merchant_decision_audit_merchant_created", "merchant_id", "occurred_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("commerce_merchants.id", ondelete="RESTRICT"), nullable=False, index=True)
    actor_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_state: Mapped[str] = mapped_column(String(16), nullable=False)
    new_state: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_commission_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    commission_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    verification_reference: Mapped[str | None] = mapped_column(String(180))
    note: Mapped[str | None] = mapped_column(String(500))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@app.get("/merchant/listings")
def list_merchant_listings(
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
):
    """List only the authenticated merchant's own listings and variants."""
    merchant = approved_merchant(db, actor)
    statement = select(Listing).where(Listing.merchant_id == merchant.id)
    total = int(db.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    listings = list(db.scalars(
        statement.order_by(Listing.created_at.desc(), Listing.id).offset(offset).limit(limit)
    ).all())
    items = []
    for listing in listings:
        variants = list(db.scalars(
            select(Variant).where(Variant.listing_id == listing.id).order_by(Variant.sku)
        ).all())
        items.append({
            "listing_id": listing.id,
            "catalog_product_id": listing.catalog_product_id,
            "product_name": listing.product_name,
            "category": listing.category,
            "image_urls": [],
            "status": listing.state,
            "created_at": listing.created_at.isoformat() if listing.created_at else None,
            "variants": [{
                "variant_id": variant.id,
                "sku": variant.sku,
                "options": variant.options,
                "price_minor": variant.price_minor,
                "currency": variant.currency,
                "on_hand": variant.on_hand,
                "reserved_qty": variant.reserved_qty,
                "available_stock": variant.on_hand - variant.reserved_qty,
                "state": variant.state,
                "version": variant.version,
            } for variant in variants],
        })
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@app.get("/admin/merchant-decisions")
def list_admin_merchant_decisions(
    actor: Annotated[Actor, Depends(require_actor)],
    db: Annotated[Session, Depends(get_db)],
    merchant_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
):
    """Read append-only merchant decision history; administrators only."""
    if actor.role != "admin":
        raise HTTPException(403, detail={"code": "ADMIN_REQUIRED"})
    statement = select(MerchantDecisionAudit, Merchant).join(
        Merchant, Merchant.id == MerchantDecisionAudit.merchant_id
    )
    if merchant_id:
        statement = statement.where(MerchantDecisionAudit.merchant_id == str(merchant_id))
    count_statement = select(func.count()).select_from(MerchantDecisionAudit)
    if merchant_id:
        count_statement = count_statement.where(MerchantDecisionAudit.merchant_id == str(merchant_id))
    total = int(db.scalar(count_statement) or 0)
    rows = db.execute(
        statement.order_by(MerchantDecisionAudit.occurred_at.desc(), MerchantDecisionAudit.id.desc())
        .offset(offset).limit(limit)
    ).all()
    return {
        "items": [{
            "id": audit.id,
            "merchant_id": audit.merchant_id,
            "display_name": merchant.display_name,
            "actor_user_id": audit.actor_user_id,
            "decision": audit.decision,
            "previous_state": audit.previous_state,
            "new_state": audit.new_state,
            "previous_commission_bps": audit.previous_commission_bps,
            "commission_bps": audit.commission_bps,
            "verification_reference": audit.verification_reference,
            "note": audit.note,
            "occurred_at": audit.occurred_at.isoformat() if audit.occurred_at else None,
        } for audit, merchant in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
    }

# Shopify is an optional merchant-provider adapter; Catalog, Commerce and CAL remain authoritative.
from app.shopify import router as shopify_router
app.include_router(shopify_router)
