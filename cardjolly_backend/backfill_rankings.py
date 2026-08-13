"""
backfill_rankings.py
--------------------
One-time script to backfill ranking data for all users who had completed
trades before the Phase 8 ranking hook was added to complete_trade().

What it does:
  1. For every user, sums up payout_amount of all their completed transactions.
  2. Sets total_traded_ngn and total_trades_count to match the real history.
  3. Recalculates the correct tier from those lifetime totals.
  4. Recalculates current_month_traded / current_month_period from
     qualifying trades in the current calendar month.
  5. Does NOT retroactively credit cashback (that would double-credit
     users who already received cashback on newer trades).

Run from inside cardjolly_backend/:

    python backfill_rankings.py

Safe to run multiple times — always recalculates from the transactions table.
"""

import os
import sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))

from app import create_app
from app.extensions import db
from app.models import Ranking, Transaction, PlatformSettings

config_name = os.getenv("FLASK_ENV", "development")
app = create_app(config_name)


def _calc_tier(total, thresholds):
    for tier_name in ["Platinum", "Diamond", "Gold", "Silver"]:
        if total >= thresholds[tier_name]:
            return tier_name
    return "Bronze"


def run_backfill():
    with app.app_context():
        settings = PlatformSettings.get_settings()

        thresholds = {
            "Silver":   float(settings.silver_upgrade_threshold),
            "Gold":     float(settings.gold_upgrade_threshold),
            "Diamond":  float(settings.diamond_upgrade_threshold),
            "Platinum": float(settings.platinum_upgrade_threshold),
        }

        min_qualifying = 0.0
        if hasattr(settings, "min_qualifying_trade_amount"):
            min_qualifying = float(settings.min_qualifying_trade_amount)

        current_period = datetime.utcnow().strftime("%Y-%m")

        # Load all completed transactions in one query
        completed_txns = Transaction.query.filter_by(status="completed").all()

        # Group by user_id in Python (works with any database)
        lifetime_payout = defaultdict(float)
        lifetime_count  = defaultdict(int)
        month_payout    = defaultdict(float)

        for tx in completed_txns:
            uid = tx.user_id
            amt = float(tx.payout_amount)

            lifetime_payout[uid] += amt
            lifetime_count[uid]  += 1

            # current month qualifying
            if tx.completed_at and \
               tx.completed_at.strftime("%Y-%m") == current_period and \
               amt >= min_qualifying:
                month_payout[uid] += amt

        if not lifetime_payout:
            print("No completed transactions found — nothing to backfill.")
            return

        updated = 0
        skipped = 0

        for user_id, total_payout in lifetime_payout.items():
            ranking = Ranking.query.filter_by(user_id=user_id).first()
            if not ranking:
                print(f"  SKIP  user {user_id} — no ranking row (user may not exist)")
                skipped += 1
                continue

            total_count = lifetime_count[user_id]
            correct_tier = _calc_tier(total_payout, thresholds)

            # Mark upgrade timestamp only when first moving off Bronze
            if correct_tier != "Bronze" and ranking.tier == "Bronze":
                ranking.tier_upgraded_at = datetime.utcnow()

            ranking.tier              = correct_tier
            ranking.total_traded_ngn  = total_payout
            ranking.total_trades_count = total_count
            ranking.updated_at        = datetime.utcnow()

            # Current-month tracking
            month_total = month_payout.get(user_id, 0.0)
            if month_total > 0:
                ranking.current_month_traded  = month_total
                ranking.current_month_period  = current_period
            elif ranking.current_month_period != current_period:
                ranking.current_month_traded  = 0.0
                ranking.current_month_period  = None

            updated += 1
            print(f"  OK    user {user_id} "
                  f"→ tier={correct_tier} "
                  f"total=₦{total_payout:,.2f} "
                  f"trades={total_count}")

        db.session.commit()
        print(f"\nDone. Updated {updated} ranking row(s), skipped {skipped}.")


if __name__ == "__main__":
    print("=== Backfilling ranking data from completed transactions ===\n")
    run_backfill()
