from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description="Create verified, funded local test accounts for k6.")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--base-url", default=os.getenv("PAYLINK_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--amount", default="30000.00")
    parser.add_argument("--output", default=".load-test-account-ids")
    args = parser.parse_args()
    if args.count < 100:
        parser.error("--count must be at least 100 for the 100 payments/second test")

    headers = {"X-Admin-Key": os.getenv("ADMIN_API_KEY", "local-admin-key-change-me")}
    suffix = str(int(time.time()))[-6:]
    account_ids: list[str] = []

    with httpx.Client(base_url=args.base_url, timeout=20) as client:
        ready = client.get("/ready")
        ready.raise_for_status()

        for index in range(args.count):
            phone = f"+2011{suffix}{index:04d}"
            created = client.post(
                "/api/v1/accounts",
                json={
                    "account_type": "CUSTOMER",
                    "full_name": f"PayLink Load User {index + 1}",
                    "phone_number": phone,
                    "email": f"load-{suffix}-{index}@paylink.local",
                },
            )
            created.raise_for_status()
            account_id = created.json()["id"]

            verified = client.patch(
                f"/api/v1/accounts/{account_id}/verification",
                headers=headers,
                params={"reason": "Load-test account provisioning"},
            )
            verified.raise_for_status()

            funded = client.post(
                f"/api/v1/wallets/{account_id}/topups",
                json={"amount": args.amount, "method": "SIMULATED_CARD"},
            )
            funded.raise_for_status()
            account_ids.append(account_id)
            if (index + 1) % 25 == 0:
                print(f"Provisioned {index + 1}/{args.count} accounts")

    output = Path(args.output)
    output.write_text(",".join(account_ids), encoding="utf-8")
    print(f"Wrote {len(account_ids)} account IDs to {output.resolve()}")
    print("Pass this file content as PAYLINK_ACCOUNT_IDS to scripts/load-test.js.")


if __name__ == "__main__":
    main()
