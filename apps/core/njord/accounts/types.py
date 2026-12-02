from dataclasses import dataclass
from typing import Literal

from njord.models import Account

Kind = Literal["asset", "liability"]


@dataclass(frozen=True)
class AccountTypeInfo:
    kind: Kind
    default_liquid: bool
    single_owner: bool = False


ACCOUNT_TYPES: dict[str, AccountTypeInfo] = {
    # assets
    "current": AccountTypeInfo("asset", True),
    "savings": AccountTypeInfo("asset", True),
    "cash_isa": AccountTypeInfo("asset", True, single_owner=True),
    "stocks_isa": AccountTypeInfo("asset", True, single_owner=True),
    "investment": AccountTypeInfo("asset", True),
    "pension": AccountTypeInfo("asset", False, single_owner=True),
    "property": AccountTypeInfo("asset", False),
    "other_asset": AccountTypeInfo("asset", False),
    # liabilities
    "credit_card": AccountTypeInfo("liability", True),
    "mortgage": AccountTypeInfo("liability", False),
    "loan": AccountTypeInfo("liability", False),
    "other_liability": AccountTypeInfo("liability", False),
}


def effective_liquid(account: Account) -> bool:
    if account.liquidity is not None:
        return account.liquidity == "liquid"
    return ACCOUNT_TYPES[account.type].default_liquid
