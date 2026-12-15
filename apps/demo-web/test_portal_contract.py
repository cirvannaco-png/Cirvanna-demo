"""Static security and contract checks for Cirvanna's Commerce-backed portals."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MERCHANT = (ROOT / "apps/demo-web/merchant-portal.html").read_text(encoding="utf-8")
FOUNDER = (ROOT / "apps/demo-web/founder-console.html").read_text(encoding="utf-8")
MARKETPLACE = (ROOT / "apps/demo-web/marketplace.html").read_text(encoding="utf-8")
WARDROBE = (ROOT / "apps/demo-web/wardrobe.html").read_text(encoding="utf-8")
APPEARANCE_WORKSPACE = (ROOT / "apps/demo-web/assets/appearance-workspace.js").read_text(encoding="utf-8")
BRAND_MERCHANT = (ROOT / "apps/demo-web/brand-portal.html").read_text(encoding="utf-8")
BRAND_MERCHANT_JS = (ROOT / "apps/demo-web/assets/brand-portal.js").read_text(encoding="utf-8")


class PortalContractTests(unittest.TestCase):
    def test_merchant_portal_uses_existing_commerce_contracts(self):
        for route in ("/me", "/merchants/me", "/merchants/applications",
                      "/merchant/listings", "/merchant/orders",
                      "/merchant/variants/"):
            self.assertIn(route, MERCHANT)
        self.assertIn("catalog_product_id", MERCHANT)
        self.assertIn("price_minor", MERCHANT)
        self.assertIn("quantity_delta", MERCHANT)
        self.assertIn("brand_home_country_code", MERCHANT)
        self.assertIn("legal_country_code", MERCHANT)
        self.assertIn("operating_markets", MERCHANT)
        self.assertIn('"/merchant/markets"', MERCHANT)
        self.assertIn("source_price_minor", MERCHANT)
        self.assertIn("source_currency", MERCHANT)
        self.assertIn('source_price_minor:$("sourcePriceMinor")', MERCHANT)
        self.assertIn('source_currency:$("sourceCurrency")', MERCHANT)
        self.assertIn('operating_markets:$("operatingMarkets")', MERCHANT)
        self.assertIn('api("/merchant/markets"', MERCHANT)
        self.assertIn("offer / transaction currency", MERCHANT.lower())

    def test_brand_portal_guides_merchants_to_search_catalog_without_uuid_entry(self):
        self.assertIn('id="catalogSearchForm"', BRAND_MERCHANT)
        self.assertIn('id="catalogSearch"', BRAND_MERCHANT)
        self.assertNotIn('id="catalogId"', BRAND_MERCHANT)
        self.assertIn("/merchant/catalog/products?q=", BRAND_MERCHANT_JS)
        self.assertIn("data-catalog-product", BRAND_MERCHANT_JS)
        self.assertIn("CAL SHOW", BRAND_MERCHANT_JS)
        self.assertNotIn("localStorage", BRAND_MERCHANT_JS)
        self.assertNotIn("sessionStorage", BRAND_MERCHANT_JS)

    def test_merchant_portal_never_persists_access_token(self):
        self.assertIn('type="password"', MERCHANT)
        self.assertIn('page memory', MERCHANT.lower())
        self.assertNotIn("localStorage", MERCHANT)
        self.assertNotIn("sessionStorage", MERCHANT)
        self.assertIn('u.protocol!=="https:"', MERCHANT)
        self.assertIn("provider-sourced FX quotes", MERCHANT)

    def test_marketplace_exposes_30km_default_and_user_adjustable_local_radius(self):
        for required in ('id="marketCountry"', 'id="destinationKey"', 'id="fulfillmentMode"',
                         'id="radiusKm"', '<option value="30" selected>30 km radius</option>',
                         '<option value="50">50 km radius</option>', 'radius_km',
                         'fulfillment_quote', 'display_price_minor'):
            self.assertIn(required, MARKETPLACE)
        self.assertIn('moneyMinor(p.display_price_minor,p.display_currency)', MARKETPLACE)
        self.assertIn('moneyMinor(fq.display_conversion_status==="localized"?fq.display_amount_minor:fq.amount_minor', MARKETPLACE)
        self.assertIn("destination_country_code:marketCountry", MARKETPLACE)
        self.assertIn("destination_key:destinationKey", MARKETPLACE)
        self.assertIn("fulfillment_mode:fulfillmentMode", MARKETPLACE)
        self.assertIn("display_currency:displayCurrency", MARKETPLACE)
        self.assertIn('data-action="compare"', MARKETPLACE)
        self.assertIn('/marketplace/compare', MARKETPLACE)
        self.assertIn("Like-for-like comparison", MARKETPLACE)
        self.assertIn("item.item_display_price_minor", MARKETPLACE)
        self.assertIn("item.fulfillment_charge_minor", MARKETPLACE)
        self.assertIn("item.tax&&item.tax.added_to_total_minor", MARKETPLACE)
        self.assertIn('body:JSON.stringify(checkoutPayload)', MARKETPLACE)

    def test_wardrobe_and_marketplace_mount_the_same_appearance_workspace(self):
        for page in (WARDROBE, MARKETPLACE):
            self.assertIn('id="appearanceWorkspaceRoot"', page)
            self.assertIn('/assets/appearance-workspace.js', page)
            self.assertIn('cirvanna:session-ready', page)
        self.assertIn('cirvanna:appearance-add-product', APPEARANCE_WORKSPACE)
        self.assertIn('cirvanna:appearance-add-wardrobe-look', APPEARANCE_WORKSPACE)
        # Consent scope names are enforced server-side; the browser shows distinct
        # plain-language choices and calls the BFF's consent endpoints.
        self.assertIn('I agree to store this appearance look and its edit history.', APPEARANCE_WORKSPACE)
        self.assertIn('I agree to retain this uploaded source photo in private storage for this look.', APPEARANCE_WORKSPACE)
        self.assertIn('I agree to process this source photo for the look instructions I submit.', APPEARANCE_WORKSPACE)
        self.assertIn('consents: "/api/appearance/consents"', APPEARANCE_WORKSPACE)
        self.assertIn('renew: "/api/appearance/consents/renew"', APPEARANCE_WORKSPACE)
        self.assertIn('Reset to original', APPEARANCE_WORKSPACE)
        self.assertIn('Delete look and private media', APPEARANCE_WORKSPACE)
        self.assertIn('Photorealistic preview unavailable', APPEARANCE_WORKSPACE)

    def test_marketplace_appearance_entry_is_restricted_to_live_catalog_items(self):
        self.assertIn('mode==="commerce"&&p.catalog_product_id', MARKETPLACE)
        self.assertIn('data-action="appearance"', MARKETPLACE)
        self.assertIn('decision.verdict!=="show"', MARKETPLACE)
        self.assertIn('decision.may_display!==true', MARKETPLACE)
        self.assertIn('offer.catalog_product_id!==product.product_id', MARKETPLACE)

    def test_founder_console_uses_server_side_admin_authorization(self):
        self.assertIn('actor.role!=="admin"', FOUNDER)
        self.assertIn('"/admin/merchants?state="', FOUNDER)
        self.assertIn('"/admin/merchants/"+encodeURIComponent(id)+"/decision"', FOUNDER)
        self.assertIn("verification_reference", FOUNDER)
        self.assertIn('"/ready"', FOUNDER)

    def test_founder_console_does_not_claim_unimplemented_controls(self):
        for forbidden in ("PAMASMMA online", "autonomyLevel", "circuitBreakers",
                          "MOCK_BRANDS", "MOCK_ALERTS", "MALI"):
            self.assertNotIn(forbidden, FOUNDER)


if __name__ == "__main__":
    unittest.main()
