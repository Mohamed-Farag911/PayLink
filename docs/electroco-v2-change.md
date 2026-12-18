# ElectroCo API v2 Change Request

## Contract change

The Student Brief's change request says ElectroCo changes its API field names, expresses amounts in piasters instead of pounds, and requires every request to be signed. The rest of PayLink should not need provider-specific changes.

## Implementation

`ElectroCoV2Adapter` owns all v2-specific behavior:

1. Inquiry uses `meter_ref` and parses `bill_amount_piasters`.
2. Payment uses `payment_ref`, `meter_ref`, and `amount_piasters`.
3. EGP `Decimal` amounts are converted to integer piasters by `to_piasters()`; inquiry piasters convert back using `from_piasters()`.
4. Each outgoing JSON payload is canonicalized (sorted keys, compact separators) and signed with HMAC-SHA256 in `X-Request-Signature`.
5. The adapter maps provider outcomes into shared `PaymentResult` / `InquiryResult` values.

The mock ElectroCo v2 endpoint independently checks the HMAC signature and only accepts the v2 contract.

## Exact v2-specific files in this implementation

| File | Purpose |
|---|---|
| `app/integrations/electroco_v2.py` | v2 field names, piaster conversion, HMAC signing, response normalization |
| `app/domain/money.py` | shared piaster conversion helpers (currency-neutral utility used by the adapter) |
| `app/config.py` | ElectroCo base URL and signing key configuration |
| `compose.yaml` | injects mock ElectroCo URL and key into the API/worker containers |
| `mocks/main.py` | mock implementation and signature verification of ElectroCo v2 |
| `.env.example` | development values/documentation for the v2 endpoint and key |

## Unchanged integration contract

Payment Processing calls the existing adapter interface and receives normalized results. Wallet/Ledger, Fee Strategy, Fraud Checks, state machine, Notifications and Reconciliation do not parse ElectroCo fields or piasters. Their code is provider-agnostic.

Because Phase 1 delivered a skeleton rather than a working ElectroCo v1 adapter, this is an **isolation demonstration of the v2 contract**, not a Git diff against a previously implemented v1 integration. In the team's actual repository, record the `git diff --name-only <phase-1-tag>..HEAD` output and verify that only integration/configuration files changed for the v2 update.
