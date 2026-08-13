from flask import Blueprint
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models import Wallet, Ranking, User, AdminCryptoWallet, AdminCryptoWalletRate, PlatformSettings
from app.utils.responses import success_response, error_response, server_error_response

wallet_bp = Blueprint("wallet", __name__)


@wallet_bp.route("", methods=["GET"])
@jwt_required()
def get_wallet():
    """
    GET /api/v1/wallet

    Returns the authenticated user's wallet balance and ranking tier.

    Response includes:
      wallet  — ngn_balance, locked_ngn_balance, btc_balance,
                total_earned, total_withdrawn, updated_at
      ranking — tier, next_tier, total_traded_ngn, total_trades_count,
                current_month_traded, current_month_period
    """
    user_id = get_jwt_identity()

    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)
    if user.is_banned:
        return error_response("Your account has been suspended", 403)

    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if not wallet:
        return error_response("Wallet not found", 404)

    ranking = Ranking.query.filter_by(user_id=user_id).first()

    try:
        return success_response(
            "Wallet fetched",
            {
                "wallet": wallet.to_dict(),
                "ranking": ranking.to_dict() if ranking else None,
            }
        )
    except Exception as e:
        print(f"GET WALLET ERROR: {e}")
        return server_error_response()

@wallet_bp.route("/crypto-rates", methods=["GET"])
@jwt_required()
def get_crypto_rates():
    """
    GET /api/v1/wallet/crypto-rates

    Returns all active crypto wallets that have withdrawal enabled.
    Used by the withdraw page crypto tab to show options to the user.

    Returns the withdrawal rate (or buying rate as fallback),
    gas fee (or platform default as fallback), and min withdrawal USD.
    """
    try:
        settings = PlatformSettings.get_settings()
        platform_gas = float(settings.crypto_withdrawal_gas_fee_usd)
        platform_markup = float(settings.crypto_withdrawal_markup_percentage)
        platform_default_margin = float(settings.default_margin_percentage)

        wallets = AdminCryptoWallet.query.filter_by(
            is_active=True,
            withdrawal_enabled=True
        ).order_by(AdminCryptoWallet.name.asc()).all()

        result = []
        for wallet in wallets:
            # Get the buying rate for this wallet
            rate = wallet.rates.first()

            # Resolve withdrawal rate — use explicit withdrawal rate if set,
            # otherwise use buying rate with platform markup applied
            if wallet.withdrawal_rate_ngn_per_usd is not None:
                withdrawal_rate = float(wallet.withdrawal_rate_ngn_per_usd)
            elif rate:
                # Apply platform markup to buying rate as withdrawal rate
                buying_rate = rate.calculate_user_rate(platform_default_margin)
                withdrawal_rate = round(
                    buying_rate * (1 - platform_markup / 100), 2
                )
            else:
                continue  # Skip wallets with no rate configured

            # Resolve gas fee
            gas_fee = (
                float(wallet.withdrawal_gas_fee_usd)
                if wallet.withdrawal_gas_fee_usd is not None
                else platform_gas
            )

            result.append({
                "id": wallet.id,
                "name": wallet.name,
                "symbol": wallet.symbol,
                "network": wallet.network,
                "logo_url": wallet.logo_url,
                "wallet_address": wallet.wallet_address,
                "qr_code_url": wallet.qr_code_url,
                "withdrawal_rate_ngn_per_usd": withdrawal_rate,
                "gas_fee_usd": gas_fee,
                "min_withdrawal_usd": (
                    float(wallet.min_withdrawal_usd)
                    if wallet.min_withdrawal_usd is not None else None
                ),
            })

        return success_response(
            "Crypto withdrawal options fetched",
            {"rates": result, "total": len(result)}
        )
    except Exception as e:
        print(f"GET CRYPTO RATES ERROR: {e}")
        return server_error_response()