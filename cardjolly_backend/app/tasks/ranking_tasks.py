# Monthly ranking maintenance Celery tasks
#
# Runs on the 1st of every month via Celery Beat.
# For every non-Bronze user this task:
#   1. Checks how much they traded during the previous month
#   2. If >= bonus threshold  → pays the monthly NGN bonus
#   3. If >= maintenance threshold → keeps tier, resets missed streak
#   4. If < maintenance threshold → increments consecutive_months_missed
#      - 1 miss  → warning notification only (no tier drop)
#      - 2 misses → downgrade one tier, reset streak to 0
#   5. Resets current_month_traded for the new month
#
# SETUP: In celery_worker.py, add:
#   from app.tasks.ranking_tasks import CELERY_BEAT_SCHEDULE
#   celery.conf.beat_schedule = CELERY_BEAT_SCHEDULE

import uuid
from datetime import datetime, timedelta

from celery import shared_task
from celery.schedules import crontab

from app.extensions import db
from app.models import Ranking, Notification, User, PlatformSettings
from app.services.wallet_service import credit_ngn


# ── Beat schedule ──────────────────────────────────────────────────────────────
# Import this into celery_worker.py:  celery.conf.beat_schedule = CELERY_BEAT_SCHEDULE

CELERY_BEAT_SCHEDULE = {
    "monthly-ranking-maintenance": {
        "task": "app.tasks.ranking_tasks.run_monthly_ranking_maintenance",
        # Runs at 00:05 on the 1st of every month (UTC)
        "schedule": crontab(hour=0, minute=5, day_of_month=1),
    }
}


# ── Main task ──────────────────────────────────────────────────────────────────

@shared_task(name="app.tasks.ranking_tasks.run_monthly_ranking_maintenance")
def run_monthly_ranking_maintenance():
    """
    Monthly maintenance task.
    Processes every non-Bronze user and applies maintenance rules
    for the just-completed calendar month.

    Safe to run manually at any time — it always works on the
    previous calendar month regardless of when it runs.
    """
    now = datetime.utcnow()
    first_of_this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_month_end = first_of_this_month - timedelta(seconds=1)
    last_period = last_month_end.strftime("%Y-%m")

    print(f"[ranking_tasks] Running monthly maintenance for period: {last_period}")

    try:
        settings = PlatformSettings.get_settings()
        # Only process users above Bronze — Bronze has no maintenance requirement
        rankings = Ranking.query.filter(
            Ranking.tier.in_(["Silver", "Gold", "Diamond", "Platinum"])
        ).all()

        processed = 0
        for ranking in rankings:
            try:
                _process_one_user(ranking, last_period, settings)
                processed += 1
            except Exception as e:
                print(f"[ranking_tasks] ERROR processing user {ranking.user_id}: {e}")
                try:
                    db.session.rollback()
                except Exception:
                    pass

        print(f"[ranking_tasks] Monthly maintenance complete. Processed {processed} users.")

    except Exception as e:
        print(f"[ranking_tasks] FATAL ERROR in monthly maintenance: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass


def _process_one_user(ranking, last_period, settings):
    """
    Applies monthly maintenance rules for a single user.
    Called inside a loop — any exception is caught by the caller.
    """
    tier = ranking.tier
    user_id = ranking.user_id

    # How much did they trade last month?
    if ranking.current_month_period == last_period:
        month_traded = float(ranking.current_month_traded)
    else:
        # No record for last month — they didn't trade at all
        month_traded = 0.0

    maintenance_threshold = settings.get_maintenance_threshold(tier)
    bonus_threshold = settings.get_bonus_threshold(tier)
    monthly_bonus_amount = settings.get_monthly_bonus_amount(tier)

    # ── Step 1: Monthly bonus ──────────────────────────────────────────────────
    if month_traded >= bonus_threshold > 0 and monthly_bonus_amount > 0:
        success, _ = credit_ngn(user_id, monthly_bonus_amount)
        if success:
            ranking.total_monthly_bonuses_earned = (
                float(ranking.total_monthly_bonuses_earned) + monthly_bonus_amount
            )
            _create_notification(
                user_id,
                f"Monthly Bonus — ₦{monthly_bonus_amount:,.2f}",
                f"You hit the {tier} bonus threshold last month and earned "
                f"₦{monthly_bonus_amount:,.2f}. Keep it up!",
                notification_type="bonus",
                related_url="/ranking",
            )

    # ── Step 2: Maintenance check ──────────────────────────────────────────────
    if month_traded >= maintenance_threshold:
        # Met maintenance — reset missed streak
        ranking.consecutive_months_missed = 0
    else:
        ranking.consecutive_months_missed = ranking.consecutive_months_missed + 1

        if ranking.consecutive_months_missed >= 2:
            # Two consecutive misses → downgrade one tier
            _downgrade_tier(ranking, user_id)
            ranking.consecutive_months_missed = 0
        else:
            # First miss — warning only, no tier drop yet
            _create_notification(
                user_id,
                f"⚠️ Maintenance Warning — {tier} Tier",
                f"You didn't meet the {tier} maintenance requirement last month. "
                f"Miss it again next month and you'll drop to the tier below. "
                f"Keep trading to protect your rank!",
                notification_type="ranking",
                related_url="/ranking",
            )

    # ── Step 3: Reset monthly counter ─────────────────────────────────────────
    # Zero the counter so it starts fresh for the new month.
    # current_month_period is updated live by update_ranking() on the next trade.
    ranking.current_month_traded = 0.00
    ranking.updated_at = datetime.utcnow()

    db.session.flush()
    db.session.commit()


def _downgrade_tier(ranking, user_id):
    """Drops the user one tier and notifies them."""
    old_tier = ranking.tier
    new_tier = ranking.get_previous_tier()
    if not new_tier:
        return  # Already at Bronze — nothing to drop to

    ranking.previous_tier = old_tier
    ranking.tier = new_tier
    ranking.tier_upgraded_at = datetime.utcnow()

    db.session.flush()

    _create_notification(
        user_id,
        f"Tier Adjusted — {old_tier} → {new_tier}",
        f"You missed the {old_tier} maintenance requirement two months in a row. "
        f"Your tier has been adjusted to {new_tier}. "
        f"Keep trading to climb back up!",
        notification_type="ranking",
        related_url="/ranking",
    )

    try:
        user = User.query.get(user_id)
        if user:
            _send_tier_downgrade_email(user, old_tier, new_tier)
    except Exception as e:
        print(f"[ranking_tasks] DOWNGRADE EMAIL ERROR for {user_id}: {e}")


def _send_tier_downgrade_email(user, old_tier, new_tier):
    """Sends a tier downgrade notification email. Never raises."""
    try:
        from app.utils.email_helpers import _send
        _send(
            subject=f"Your tier has been adjusted to {new_tier}",
            recipients=user.email,
            template="tier_downgrade.html",
            first_name=user.first_name or user.username,
            old_tier=old_tier,
            new_tier=new_tier,
        )
    except Exception as e:
        print(f"[ranking_tasks] DOWNGRADE EMAIL SEND ERROR: {e}")


def _create_notification(user_id, title, message,
                         notification_type="ranking", related_url=None):
    """Creates an in-app notification. Never raises."""
    try:
        notif = Notification(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title=title,
            message=message,
            notification_type=notification_type,
            related_url=related_url,
        )
        db.session.add(notif)
        db.session.flush()
    except Exception as e:
        print(f"[ranking_tasks] NOTIFICATION ERROR: {e}")
