from app.extensions import db
from app.models import Wallet


def credit_ngn(user_id, amount):
    """
    Credits NGN to a user's wallet.

    Adds to ngn_balance (available to withdraw).
    Adds to total_earned (lifetime stat, never decreases).

    Called when a trade is marked completed by admin.
    Never call this directly from a route — always go through
    trade_service.complete_trade() which handles all the
    side effects (ranking, referral, phone bonus etc.)

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        wallet.ngn_balance = float(wallet.ngn_balance or 0) + float(amount)
        wallet.total_earned = float(wallet.total_earned or 0) + float(amount)
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def debit_ngn(user_id, amount):
    """
    Debits NGN from a user's available wallet balance.

    Used when a withdrawal is approved.
    Reduces ngn_balance. Does NOT change total_earned.
    Adds to total_withdrawn (lifetime stat).

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        available = float(wallet.ngn_balance or 0)
        if available < float(amount):
            return False, "Insufficient balance"

        wallet.ngn_balance = available - float(amount)
        wallet.total_withdrawn = float(wallet.total_withdrawn or 0) + float(amount)
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def lock_ngn(user_id, amount):
    """
    Moves NGN from available balance to locked balance.

    Used when a withdrawal is requested — funds are locked
    until the admin approves or rejects.
    Locked funds cannot be spent or withdrawn again.

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        available = float(wallet.ngn_balance or 0)
        if available < float(amount):
            return False, "Insufficient balance"

        wallet.ngn_balance = available - float(amount)
        wallet.locked_ngn_balance = float(wallet.locked_ngn_balance or 0) + float(amount)
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def debit_locked_ngn(user_id, amount):
    """
    Removes NGN from locked balance permanently (funds leave the platform).

    Used when a withdrawal is approved — the locked funds are consumed,
    not returned. Adds to total_withdrawn.

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        locked = float(wallet.locked_ngn_balance or 0)
        if locked < float(amount):
            return False, "Insufficient locked balance"

        wallet.locked_ngn_balance = locked - float(amount)
        wallet.total_withdrawn = float(wallet.total_withdrawn or 0) + float(amount)
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def unlock_ngn(user_id, amount):
    """
    Returns locked NGN back to available balance.

    Used when a withdrawal is rejected — the locked funds
    are released back to the user.

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        wallet.locked_ngn_balance = max(
            0,
            float(wallet.locked_ngn_balance or 0) - float(amount)
        )
        wallet.ngn_balance = float(wallet.ngn_balance or 0) + float(amount)
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def credit_bonus_ngn(user_id, amount):
    """
    Credits a signup bonus to the user's wallet in a locked state.

    Adds to ngn_balance (visible in balance) AND bonus_ngn_balance
    (tracks the locked portion).  The locked amount cannot be withdrawn
    until unlock_bonus_ngn() is called when bonus criteria are met.
    Also adds to total_earned as a lifetime stat.

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        wallet.ngn_balance     = float(wallet.ngn_balance or 0)     + float(amount)
        wallet.bonus_ngn_balance = float(wallet.bonus_ngn_balance or 0) + float(amount)
        wallet.total_earned    = float(wallet.total_earned or 0)     + float(amount)
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def unlock_bonus_ngn(user_id):
    """
    Unlocks the user's bonus balance so it can be withdrawn.

    Called when both bonus criteria are confirmed met:
      - phone verified
      - trade volume target reached

    Zeroes bonus_ngn_balance without touching ngn_balance —
    the funds are already in the visible balance; we just lift the lock.

    Returns (success, error_message)
    """
    try:
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, f"Wallet not found for user {user_id}"

        wallet.bonus_ngn_balance = 0.00
        db.session.commit()
        return True, None
    except Exception as e:
        db.session.rollback()
        return False, str(e)


def get_wallet(user_id):
    """
    Returns the wallet for a user or None if not found.
    """
    return Wallet.query.filter_by(user_id=user_id).first()