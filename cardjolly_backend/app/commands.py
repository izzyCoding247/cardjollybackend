import click
from flask import Blueprint
from datetime import datetime
from app.extensions import db
from app.models import (
    User,
    Transaction,
    Ranking,
    Referral,
    PlatformSettings,
)

commands_bp = Blueprint("commands", __name__)


@commands_bp.cli.command("backfill-rankings")
def backfill_rankings():
    """
    One-time backfill to populate Ranking rows from historical
    completed transactions.

    Run this after deploying Phase 8 to catch up all users
    whose trades were completed before ranking tracking was added.

    Usage:
        flask commands backfill-rankings

    Safe to run multiple times — always recalculates from scratch.
    """
    click.echo("")
    click.echo("=" * 56)
    click.echo("  CardJolly — Ranking Backfill")
    click.echo("=" * 56)
    click.echo("")

    settings = PlatformSettings.get_settings()

    # Build a map of upgrade thresholds
    # { "Silver": 1000000.0, "Gold": 10000000.0, ... }
    tier_thresholds = {
        "Silver":   float(settings.silver_upgrade_threshold),
        "Gold":     float(settings.gold_upgrade_threshold),
        "Diamond":  float(settings.diamond_upgrade_threshold),
        "Platinum": float(settings.platinum_upgrade_threshold),
    }
    tier_order = ["Platinum", "Diamond", "Gold", "Silver"]

    def get_correct_tier(total_ngn):
        """Returns the tier a user should be at based on lifetime total."""
        for tier_name in tier_order:
            if total_ngn >= tier_thresholds[tier_name]:
                return tier_name
        return "Bronze"

    # Fetch all completed transactions
    completed_txs = Transaction.query.filter_by(status="completed").all()

    if not completed_txs:
        click.echo("  No completed transactions found. Nothing to backfill.")
        click.echo("")
        return

    # Group by user_id
    user_data = {}
    for tx in completed_txs:
        if tx.user_id not in user_data:
            user_data[tx.user_id] = {
                "total_ngn": 0.0,
                "trade_count": 0,
            }
        user_data[tx.user_id]["total_ngn"] += float(tx.payout_amount)
        user_data[tx.user_id]["trade_count"] += 1

    total_users = len(user_data)
    total_trades = len(completed_txs)

    click.echo(
        f"  Found {total_trades} completed trade(s) across "
        f"{total_users} user(s)."
    )
    click.echo("")

    updated = 0
    tier_upgrades = 0
    skipped = 0
    errors = 0

    for user_id, data in user_data.items():
        try:
            user = User.query.get(user_id)
            if not user:
                click.echo(f"  ⚠  User {user_id} not found — skipping")
                skipped += 1
                continue

            ranking = Ranking.query.filter_by(user_id=user_id).first()
            if not ranking:
                click.echo(
                    f"  ⚠  No ranking row for {user.email} — skipping"
                )
                skipped += 1
                continue

            total_ngn = data["total_ngn"]
            trade_count = data["trade_count"]
            correct_tier = get_correct_tier(total_ngn)
            old_tier = ranking.tier

            # Update lifetime totals
            ranking.total_traded_ngn = total_ngn
            ranking.total_trades_count = trade_count
            ranking.updated_at = datetime.utcnow()

            # Apply tier upgrade if needed
            tier_changed = correct_tier != old_tier
            if tier_changed:
                ranking.previous_tier = old_tier
                ranking.tier = correct_tier
                ranking.tier_upgraded_at = datetime.utcnow()
                ranking.consecutive_months_missed = 0
                tier_upgrades += 1

            db.session.flush()
            updated += 1

            # Format output line
            ngn_formatted = f"₦{total_ngn:,.2f}"
            tier_note = (
                f"{old_tier} → {correct_tier} ⬆"
                if tier_changed
                else f"stays {old_tier}"
            )
            click.echo(
                f"  ✓  {user.email:<35} "
                f"{ngn_formatted:>16}  "
                f"{trade_count:>3} trade(s)  "
                f"{tier_note}"
            )

        except Exception as e:
            click.echo(f"  ✗  Error processing user {user_id}: {e}")
            errors += 1
            continue

    # Commit all changes at once
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        click.echo("")
        click.echo(f"  ✗  COMMIT FAILED: {e}")
        click.echo("  No changes were saved.")
        click.echo("")
        return

    # Summary
    click.echo("")
    click.echo("=" * 56)
    click.echo("  Backfill complete.")
    click.echo(f"  Users updated:    {updated}")
    click.echo(f"  Tier upgrades:    {tier_upgrades}")
    click.echo(f"  Skipped:          {skipped}")
    click.echo(f"  Errors:           {errors}")
    click.echo("=" * 56)
    click.echo("")

    if tier_upgrades > 0:
        click.echo(
            f"  NOTE: {tier_upgrades} user(s) had their tier upgraded."
        )
        click.echo(
            "  Consider sending them a tier upgrade notification manually"
        )
        click.echo(
            "  or re-running after adding notification logic if needed."
        )
        click.echo("")


@commands_bp.cli.command("backfill-referrals")
def backfill_referrals():
    """
    One-time backfill to pay missed referral rewards for trades
    that were completed before Phase 9 was deployed.

    For each referred user with completed qualifying trades:
      - If first trade bonus was never paid — pay it now
      - For every subsequent qualifying trade — pay the percentage

    Usage:
        flask commands backfill-referrals

    Safe to run multiple times — tracks qualifying_trades_count
    to avoid double-paying.
    """
    click.echo("")
    click.echo("=" * 60)
    click.echo("  CardJolly — Referral Backfill")
    click.echo("=" * 60)
    click.echo("")

    settings = PlatformSettings.get_settings()
    first_bonus = float(settings.referral_first_trade_bonus)
    subsequent_pct = float(settings.referral_subsequent_trade_percentage)
    min_qualifying = float(settings.min_qualifying_trade_amount)

    click.echo(f"  First trade bonus:        ₦{first_bonus:,.2f}")
    click.echo(f"  Subsequent trade bonus:   {subsequent_pct}% of payout")
    click.echo(f"  Minimum qualifying trade: ₦{min_qualifying:,.2f}")
    click.echo("")

    # Get all referral relationships
    referrals = Referral.query.all()

    if not referrals:
        click.echo("  No referral relationships found. Nothing to backfill.")
        click.echo("")
        return

    click.echo(f"  Found {len(referrals)} referral relationship(s) to check.")
    click.echo("")

    total_paid = 0.0
    total_referrers_credited = 0
    skipped = 0
    errors = 0

    for referral in referrals:
        try:
            referrer = User.query.get(referral.referrer_id)
            referred = User.query.get(referral.referred_id)

            if not referrer or not referred:
                skipped += 1
                continue

            # Get all qualifying completed trades by the referred user
            # that happened BEFORE this backfill
            all_completed = Transaction.query.filter_by(
                user_id=referral.referred_id,
                status="completed"
            ).order_by(Transaction.created_at.asc()).all()

            qualifying = [
                tx for tx in all_completed
                if float(tx.payout_amount) >= min_qualifying
            ]

            if not qualifying:
                click.echo(
                    f"  —  {referred.email:<35} "
                    f"no qualifying trades yet — skipped"
                )
                skipped += 1
                continue

            total_qualifying = len(qualifying)
            already_counted = referral.qualifying_trades_count

            # Trades we have NOT yet paid for
            unpaid_trades = qualifying[already_counted:]

            if not unpaid_trades:
                click.echo(
                    f"  —  {referred.email:<35} "
                    f"already up to date ({already_counted} trade(s) counted)"
                )
                skipped += 1
                continue

            # Calculate total reward for unpaid trades
            reward_total = 0.0
            for i, tx in enumerate(unpaid_trades):
                trade_index = already_counted + i
                if trade_index == 0:
                    # First qualifying trade ever — fixed bonus
                    reward_total += first_bonus
                else:
                    # Subsequent trade — percentage
                    reward_total += round(
                        float(tx.payout_amount) * (subsequent_pct / 100), 2
                    )

            if reward_total <= 0:
                skipped += 1
                continue

            # Credit reward to referrer
            from app.services.wallet_service import credit_ngn
            success, err = credit_ngn(referral.referrer_id, reward_total)

            if not success:
                click.echo(
                    f"  ✗  {referred.email:<35} "
                    f"wallet credit failed: {err}"
                )
                errors += 1
                continue

            # Update referral record
            referral.qualifying_trades_count = total_qualifying
            referral.has_traded = True
            referral.total_earned = (
                float(referral.total_earned) + reward_total
            )

            db.session.flush()

            total_paid += reward_total
            total_referrers_credited += 1

            click.echo(
                f"  ✓  {referred.email:<35} "
                f"{total_qualifying} trade(s)  "
                f"→  ₦{reward_total:>10,.2f} credited to "
                f"{referrer.email}"
            )

        except Exception as e:
            click.echo(f"  ✗  Error processing referral {referral.id}: {e}")
            errors += 1
            continue

    # Commit all changes
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        click.echo("")
        click.echo(f"  ✗  COMMIT FAILED: {e}")
        click.echo("  No changes were saved.")
        click.echo("")
        return

    click.echo("")
    click.echo("=" * 60)
    click.echo("  Backfill complete.")
    click.echo(f"  Referrers credited: {total_referrers_credited}")
    click.echo(f"  Total NGN paid out: ₦{total_paid:,.2f}")
    click.echo(f"  Skipped:            {skipped}")
    click.echo(f"  Errors:             {errors}")
    click.echo("=" * 60)
    click.echo("")


@commands_bp.cli.command("create-admin")
@click.option("--email", required=True, help="Admin email address")
@click.option("--password", required=True, help="Admin password")
@click.option("--role", default="admin", help="Role: admin or sub_admin")
def create_admin(email, password, role):
    """Create an admin account directly without email verification."""
    import uuid
    from werkzeug.security import generate_password_hash

    existing = User.query.filter_by(email=email).first()
    if existing:
        click.echo(f"  ✗  User with email {email} already exists.")
        return

    # user = User(
    #     id=str(uuid.uuid4()),
    #     email=email,
    #     password_hash=generate_password_hash(password),
    #     role=role,
    #     is_verified=True,
    #     first_name="Admin",
    #     last_name="User",
    #     created_at=datetime.utcnow(),
    #     updated_at=datetime.utcnow(),
    # )
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        username="admin",
        password_hash=generate_password_hash(password),
        role=role,
        is_email_verified=True,
        first_name="Admin",
        last_name="User",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.session.add(user)
    db.session.commit()
    click.echo(f"  ✓  {role} account created for {email}")